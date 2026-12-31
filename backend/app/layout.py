"""Recover document structure (headings, lists, tables) as Markdown with Docling.

The Markdown is for reading only. Search always uses the plain text from extract.py, so a layout result can
never change what a search finds.
"""

import io
import logging
import multiprocessing
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from . import idle
from .config import get_settings
from .extract import docx_too_big

log = logging.getLogger(__name__)

MAX_PAGES = 300
LAYOUT_SUFFIXES = (".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")

_converter = None
_lock = threading.Lock()
# Docling runs in a process of its own: its models stay in memory as long as the process lives, even once nothing
# refers to them, so the process is ended after IDLE_SECONDS with no work to give the memory back.
_pool: ProcessPoolExecutor | None = None


def layout_available() -> bool:
    return get_settings().layout == "docling"


def supports(filename: str, mime: str) -> bool:
    return layout_available() and (filename.lower().endswith(LAYOUT_SUFFIXES) or mime == "application/pdf")


def _get_converter():
    global _converter
    if _converter is None:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
        from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

        langs = get_settings().ocr_languages.split("+")
        # PDFs reaching here already have a text layer (born-digital or added by OCRmyPDF), so Docling only
        # needs its layout and table models. Images have no text yet and go through Tesseract.
        # On the CPU: on an Apple GPU PyTorch holds 3 GB for these models for good, to read pages about a third
        # faster in work that runs in the background anyway.
        cpu = AcceleratorOptions(device=AcceleratorDevice.CPU)
        pdf_opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True, accelerator_options=cpu)
        image_opts = PdfPipelineOptions(do_ocr=True, do_table_structure=True, ocr_options=TesseractCliOcrOptions(lang=langs),
                                        accelerator_options=cpu)
        _converter = DocumentConverter(
            # Docling goes by what a file holds, not its name; its many other readers are more than is wanted here.
            allowed_formats=[InputFormat.PDF, InputFormat.IMAGE, InputFormat.DOCX],
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_opts),
                InputFormat.IMAGE: ImageFormatOption(pipeline_options=image_opts),
            }
        )
    return _converter


# Generous, so a slow machine laying out MAX_PAGES pages still finishes.
TIMEOUT_SECONDS = 1200


def to_markdown(data: bytes, filename: str) -> str:
    global _pool
    if docx_too_big(data):
        return ""
    with _lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        try:
            return _pool.submit(_convert, data, filename).result(timeout=TIMEOUT_SECONDS)
        except BrokenProcessPool:
            # Such as the process running out of memory on a huge document; the next one starts afresh.
            _pool = None
            raise
        except TimeoutError:
            # A document that hangs the converter would otherwise hold up every layout after it.
            for process in list((_pool._processes or {}).values()):
                process.terminate()
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None
            raise RuntimeError(f"laying out {filename} took over {TIMEOUT_SECONDS // 60} minutes")
        finally:
            idle.used("layout", _free, _lock)


def _free() -> bool:
    global _pool
    pool, _pool = _pool, None
    if pool:
        pool.shutdown(wait=False, cancel_futures=True)
    return pool is not None


def _convert(data: bytes, filename: str) -> str:
    from docling.datamodel.base_models import DocumentStream

    result = _get_converter().convert(
        DocumentStream(name=filename, stream=io.BytesIO(data)), max_num_pages=MAX_PAGES, raises_on_error=True
    )
    return result.document.export_to_markdown().strip()
