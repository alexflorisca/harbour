"""Images that can't be OCR'd must not stop a note from being read."""

from app import extract as ex

SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"><text x="0" y="10">Hello <tspan>&amp; world</tspan></text></svg>'
ICON = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24v24H0z"/></svg>'


def test_an_svg_gives_its_text_whatever_its_mime():
    assert ex.extract(SVG, "logo.svg", "image/svg+xml").text == "Hello & world"
    # Saved by an export under a .jpg name: still read as an SVG, never handed to Pillow.
    assert ex.extract(SVG, "a9f1ea9f.jpg", "image/jpeg").text == "Hello & world"
    assert ex.extract(ICON, "icon.jpg", "image/jpeg").text == ""


def test_an_image_pillow_cant_open_gives_no_text(monkeypatch):
    monkeypatch.setattr(ex, "ocr_available", lambda: True)
    assert ex.extract(b"\x00\x01not an image at all", "broken.jpg", "image/jpeg").text == ""
