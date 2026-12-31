"""Opening pictures that came from somewhere else: uploads, email attachments, Drive files, web pages."""

import io
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

# Pillow goes by a file's content, whatever its name or type says, and knows dozens of old formats that no photo or
# scan uses. They are where its bugs are, and one (EPS) runs Ghostscript on the file.
FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "HEIF", "AVIF", "TIFF", "BMP", "DIB", "ICO", "JPEG2000", "PPM")


def open_picture(data: bytes) -> "Image.Image":
    """The picture, not yet decoded. Raises PIL's UnidentifiedImageError (an OSError) for anything else, and for one
    whose size says it would fill the memory."""
    from PIL import Image, UnidentifiedImageError
    from pillow_heif import register_heif_opener

    register_heif_opener()
    try:
        return Image.open(io.BytesIO(data), formats=FORMATS)
    except Image.DecompressionBombError as e:
        raise UnidentifiedImageError(str(e)) from e
