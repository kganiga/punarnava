"""OCR stage tests with a stub in place of the real model (weights not needed)."""
import json
from pathlib import Path

import pytest

from punarnava import ocr

# Shape follows IndicOCR's documented parse output: blocks with order/label/type/bbox_xyxy/conf/text
FAKE_PAGE = {
    "image": "page.png", "width": 2480, "height": 3508,
    "blocks": [
        {"order": 2, "label": "Paragraph", "type": "Text", "bbox_xyxy": [100, 600, 2300, 1400],
         "conf": 0.97, "text": "రెండో పేరా ఇక్కడ."},
        {"order": 0, "label": "Header", "type": "PageHeader", "bbox_xyxy": [100, 50, 2300, 150],
         "conf": 0.91, "text": ""},
        {"order": 1, "label": "Chapter-title", "type": "Title", "bbox_xyxy": [600, 200, 1800, 400],
         "conf": 0.95, "text": "ఊరి చివర ఇల్లు"},
        {"order": 3, "label": "Page-number", "type": "PageNumber", "bbox_xyxy": [1200, 3400, 1300, 3480],
         "conf": 0.9, "text": "17"},
        {"order": 4, "label": "Image", "type": "Image", "bbox_xyxy": [0, 0, 10, 10],
         "conf": 0.5, "text": ""},
    ],
}


def test_blocks_to_markdown_orders_and_filters():
    md = ocr.blocks_to_markdown(FAKE_PAGE)
    assert md == "# ఊరి చివర ఇల్లు\n\nరెండో పేరా ఇక్కడ.\n"


class StubParser:
    calls = 0

    def parse(self, path):
        StubParser.calls += 1
        assert Path(path).exists()
        return FAKE_PAGE


def _make_pdf(path: Path, pages: int):
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 72), f"page {i + 1}")
    doc.save(str(path))


def test_ocr_pdf_writes_outputs_and_resumes(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    pdf = tmp_path / "b.pdf"
    _make_pdf(pdf, 3)
    monkeypatch.setattr(ocr, "load_model", lambda: StubParser())
    book = tmp_path / "book"

    StubParser.calls = 0
    ocr.ocr_pdf(pdf, book, pages="1-2", dpi=50)
    assert StubParser.calls == 2
    for d, ext in (("images", "png"), ("json", "json"), ("text", "md")):
        assert (book / d / f"p0001.{ext}").exists()
    assert json.loads((book / "json" / "p0001.json").read_text(encoding="utf-8"))["blocks"]

    StubParser.calls = 0
    ocr.ocr_pdf(pdf, book, dpi=50)        # all pages: 1-2 already done
    assert StubParser.calls == 1
    assert len(json.loads((book / "timing.json").read_text())) == 3
