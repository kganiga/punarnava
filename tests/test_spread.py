"""Two-page spreads: detection, gutter finding, splitting, and page numbering in the OCR stage."""
import json
from pathlib import Path

import numpy as np
import pytest

from punarnava import ocr, spread

cv2 = pytest.importorskip("cv2")
fitz = pytest.importorskip("fitz")


def _fake_spread(w=1300, h=1100, fold=610, shadow=True, text_into_fold=False):
    """Two 'pages' of fake text lines; optional dark fold shadow at x=fold."""
    img = np.full((h, w), 225, np.uint8)
    if shadow:
        for dx in range(-25, 26):                       # smooth gutter shadow, darkest at the fold
            img[:, fold + dx] = np.clip(225 - (60 - 2.2 * abs(dx)), 0, 255)
    for y in range(120, h - 120, 40):
        img[y:y + 14, 80:fold - 30] = 40                # left page lines
        x0 = fold + 3 if text_into_fold else fold + 40
        img[y:y + 14, x0:w - 80] = 40                   # right page lines
    return img


def test_shape_decides_spread(monkeypatch):
    monkeypatch.delenv("PUNARNAVA_SPREADS", raising=False)
    assert spread.is_spread(1320, 1126)
    assert not spread.is_spread(730, 1178)
    monkeypatch.setenv("PUNARNAVA_SPREADS", "off")
    assert not spread.is_spread(1320, 1126)


@pytest.mark.parametrize("fold", [560, 610, 700])
def test_gutter_found_at_shadow(fold):
    assert abs(spread.find_gutter(_fake_spread(fold=fold)) - fold) <= 6


def test_shadow_wins_when_text_reaches_the_fold():
    # The emptiest column would be inside the right page; the fold's shadow is the real cut.
    assert abs(spread.find_gutter(_fake_spread(fold=600, text_into_fold=True)) - 600) <= 6


def test_flat_scan_falls_back_to_empty_column():
    x = spread.find_gutter(_fake_spread(fold=640, shadow=False))
    assert 610 <= x <= 680


def test_split_gives_two_portrait_halves():
    left, right = spread.split(_fake_spread())
    assert left.shape[1] + right.shape[1] == 1300
    assert left.shape[0] / left.shape[1] > 1.5 and right.shape[0] / right.shape[1] > 1.5


class Stub:
    def __init__(self):
        self.seen = []

    def parse(self, path):
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
        self.seen.append(img.shape)
        return {"width": img.shape[1], "height": img.shape[0],
                "blocks": [{"order": 0, "label": "Paragraph", "type": "Text",
                            "bbox_xyxy": [0, 0, 10, 10], "conf": 1, "text": Path(path).stem}]}


def _pdf(path: Path, sizes):
    doc = fitz.open()
    for w, h in sizes:
        img = _fake_spread(w=w, h=h, fold=w // 2) if w > h else np.full((h, w), 230, np.uint8)
        page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)
        page.insert_image(page.rect, stream=cv2.imencode(".png", img)[1].tobytes())
    doc.save(str(path))


def test_ocr_splits_spreads_and_numbers_pages(tmp_path, monkeypatch):
    monkeypatch.delenv("PUNARNAVA_SPREADS", raising=False)
    pdf = tmp_path / "b.pdf"
    _pdf(pdf, [(700, 1100), (1300, 1100), (1300, 1100)])     # cover + 2 spreads
    stub = Stub()
    monkeypatch.setattr(ocr, "load_model", lambda: stub)
    book = tmp_path / "book"
    ocr.ocr_pdf(pdf, book, dpi=150)
    assert json.loads((book / "pages.json").read_text()) == [[0, ""], [1, "L"], [1, "R"], [2, "L"], [2, "R"]]
    assert sorted(p.name for p in (book / "text").glob("*.md")) == [f"p000{i}.md" for i in range(1, 6)]
    assert all(h > w for h, w in stub.seen[1:])               # halves are portrait pages
    timing = json.loads((book / "timing.json").read_text())
    assert [(t["page"], t["scan"], t["part"]) for t in timing][1:3] == [(2, 2, "L"), (3, 2, "R")]

    stub.seen.clear()                                         # resume: nothing left to do
    ocr.ocr_pdf(pdf, book, dpi=150)
    assert stub.seen == []


def test_pages_option_selects_pdf_pages(tmp_path, monkeypatch):
    monkeypatch.delenv("PUNARNAVA_SPREADS", raising=False)
    pdf = tmp_path / "b.pdf"
    _pdf(pdf, [(700, 1100), (1300, 1100), (1300, 1100)])
    stub = Stub()
    monkeypatch.setattr(ocr, "load_model", lambda: stub)
    ocr.ocr_pdf(pdf, tmp_path / "book", pages="3", dpi=150)
    assert sorted(p.name for p in (tmp_path / "book" / "text").glob("*.md")) == ["p0004.md", "p0005.md"]


def test_book_ocrd_before_spreads_keeps_numbering(tmp_path, monkeypatch):
    monkeypatch.delenv("PUNARNAVA_SPREADS", raising=False)
    pdf = tmp_path / "b.pdf"
    _pdf(pdf, [(1300, 1100), (1300, 1100)])
    book = tmp_path / "book"
    (book / "json").mkdir(parents=True)
    (book / "json" / "p0001.json").write_text("{}")
    assert ocr.page_plan(pdf, book) == [(0, ""), (1, "")]
