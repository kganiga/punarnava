"""Typed PDFs: use the PDF's own text when it is real Telugu, rebuild it from the font when the
PDF's letter table is broken, and fall back to OCR otherwise (punarnava/textlayer.py)."""
import json
from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")
pytest.importorskip("uharfbuzz")
pytest.importorskip("fontTools")

from punarnava import ocr, textlayer  # noqa: E402

FONTS = Path(__file__).resolve().parent.parent / "fonts"
CSS = ("@font-face{font-family:M;src:url(Mandali-Regular.ttf);} *{font-family:M;}"
       " p{font-size:11pt;margin:0 0 8pt 0} h1{font-size:20pt}")
PARA1 = ("ఆయన అసలు పేరు దివ్యకాంత్. కాని అవసరాన్ని బట్టి చాలా మారు పేర్లు ఉపయోగిస్తాడు. "
         "మనుషుల మనసులను అర్థం చేసుకోగలడు. డబ్బుని ఎలా పెట్టాలో, ఎలా ఖర్చు చేయాలో తెలుసు.")
PARA2 = ("నేను ఎవరు అని అతను అడిగాడు. ఆమె చెప్పింది. అతను ఇంటికి వెళ్ళాడు. ఆ రోజు చాలా పని ఉంది. "
         "కానిస్టేబుల్ స్టేషన్ దగ్గర ఉన్నాడు. ఫిక్స్డ్ డిపాజిట్ చేసి వచ్చాడు.")


def _typeset(path: Path, pages: int = 1):
    """A typed page as a typesetter makes it: shaped Telugu (conjuncts, vowel-sign glyphs).
    PyMuPDF's HTML box writes no letters for shaped glyphs, i.e. a *broken* text layer,
    which is exactly the case the font repair is for."""
    doc = fitz.open()
    arch = fitz.Archive(str(FONTS))
    for _ in range(pages):
        p = doc.new_page()
        p.insert_htmlbox(fitz.Rect(60, 40, 540, 60), "<p style='font-size:9pt'>యమదూత</p>", css=CSS, archive=arch)
        p.insert_htmlbox(fitz.Rect(60, 90, 540, 780), f"<h1>మొదటి భాగం</h1><p>{PARA1}</p><p>{PARA2}</p>",
                         css=CSS, archive=arch)
        p.insert_htmlbox(fitz.Rect(280, 800, 320, 820), "<p style='font-size:9pt'>17</p>", css=CSS, archive=arch)
    doc.save(str(path))


def test_check_tells_real_telugu_from_garbage():
    assert textlayer.check(PARA1 + " " + PARA2).ok
    # what a broken font table gives (same look-alike letters as the Yamadoota PDF)
    garbage = "ధేనఽ ఎవ్యతు తొయు బాభ ఩డెతేధాియు చెతృ఺పడె క఺తు ఆమన అతతు ఔ౅డా " * 3
    v = textlayer.check(garbage)
    assert not v.ok and v.bad_chars


def test_broken_text_layer_is_rebuilt_from_the_font(tmp_path):
    pdf = tmp_path / "typed.pdf"
    _typeset(pdf)
    doc = fitz.open(str(pdf))
    assert "దివ్యకాంత్" not in doc[0].get_text()          # the PDF's own text is broken
    pt = textlayer.read_page(doc, 0)
    assert pt.kind == "repaired", pt.note
    page = textlayer.to_page(pt, doc[0].rect, 1000, 1414, textlayer.body_size(doc))
    md = ocr.blocks_to_markdown(page)
    assert md.startswith("# మొదటి భాగం\n\n")
    assert "యమదూత" not in md and "17" not in md            # running header, page number
    body = md.split("\n\n", 1)[1].replace("\n", " ")
    assert PARA1 in body and PARA2 in body                  # exact, letter for letter
    assert md.count("\n\n") == 2                            # heading, para 1 | para 2


def test_scan_and_hidden_ocr_layer_go_to_ocr(tmp_path):
    import numpy as np
    import cv2
    ok, png = cv2.imencode(".png", np.full((800, 600, 3), 255, np.uint8))
    doc = fitz.open()
    p = doc.new_page()
    p.insert_image(p.rect, stream=png.tobytes())
    q = doc.new_page()
    q.insert_image(q.rect, stream=png.tobytes())
    q.insert_text((72, 72), "hidden ocr text " * 5, render_mode=3)
    assert textlayer.read_page(doc, 0).kind == "none"
    assert textlayer.read_page(doc, 1).kind == "scan"


def test_typed_pdf_skips_ocr(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    pdf = tmp_path / "typed.pdf"
    _typeset(pdf, pages=2)

    def no_model():
        raise AssertionError("OCR model loaded for a typed PDF")
    monkeypatch.setattr(ocr, "load_model", no_model)
    book = tmp_path / "book"
    ocr.ocr_pdf(pdf, book, dpi=50)
    for n in (1, 2):
        page = json.loads((book / "json" / f"p{n:04d}.json").read_text(encoding="utf-8"))
        assert page["source"] == "text-layer (font repaired)"
        assert (book / "images" / f"p{n:04d}.png").exists()
        assert PARA2 in (book / "text" / f"p{n:04d}.md").read_text(encoding="utf-8").replace("\n", " ")
    timing = json.loads((book / "timing.json").read_text())
    assert all(t["source"] for t in timing)


def test_text_layer_can_be_turned_off(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    from test_ocr import StubParser
    pdf = tmp_path / "typed.pdf"
    _typeset(pdf)
    monkeypatch.setattr(ocr, "load_model", lambda: StubParser())
    StubParser.calls = 0
    ocr.ocr_pdf(pdf, tmp_path / "book", dpi=50, text_layer=False)
    assert StubParser.calls == 1
