"""Backend for the reworked UI: title/author guesses, word boxes, review extras, prefs."""
import json

import numpy as np
import pytest

from punarnava import bookmeta, wordbox

from test_app_api import _ready_book, api  # noqa: F401  (fixture)


@pytest.mark.parametrize("name,title,author", [
    ("కాళికాలయం -మధుబాబు.pdf", "కాళికాలయం", "మధుబాబు"),
    ("వేయిపడగలు - విశ్వనాథ సత్యనారాయణ (1).pdf", "వేయిపడగలు", "విశ్వనాథ సత్యనారాయణ"),
    ("మైదానం_చలం_compressed.pdf", "మైదానం", "చలం"),
    ("Barrister Parvateesam by Mokkapati.pdf", "Barrister Parvateesam", "Mokkapati"),
    ("నరహంతకుని స్వగతం.pdf", "నరహంతకుని స్వగతం", None),
])
def test_title_author_from_filename(name, title, author):
    g = bookmeta.from_filename(name)
    assert g.get("title") == title and g.get("author") == author


def test_filename_noise_only_gives_nothing():
    assert bookmeta.from_filename("scan_0001.pdf") == {}


def test_pdf_metadata_first_and_junk_ignored(tmp_path):
    fitz = pytest.importorskip("fitz")
    p = tmp_path / "x - y.pdf"
    doc = fitz.open(); doc.new_page()
    doc.set_metadata({"title": "కన్యాశుల్కం", "author": "Microsoft Word - doc1"})
    doc.save(str(p))
    g = bookmeta.suggest(p)
    assert (g["title"], g["title_from"]) == ("కన్యాశుల్కం", "pdf")
    assert (g["author"], g["author_from"]) == ("y", "filename")      # junk PDF author skipped
    assert {o["from"] for o in g["options"]} == {"pdf", "filename"}


def test_title_page_guess(tmp_path):
    (tmp_path / "json").mkdir()
    blocks = [{"label": "Title", "bbox_xyxy": [100, 100, 500, 220], "text": "కాళికాలయం"},
              {"label": "Paragraph", "bbox_xyxy": [150, 260, 450, 300], "text": "మధుబాబు"},
              {"label": "Paragraph", "bbox_xyxy": [50, 600, 550, 900], "text": "ఒక పెద్ద పేరా\nరెండో వరుస"}]
    (tmp_path / "json" / "p0001.json").write_text(json.dumps({"blocks": blocks}), encoding="utf-8")
    assert bookmeta.from_title_page(tmp_path) == {"title": "కాళికాలయం", "author": "మధుబాబు", "page": 1}


def _page_with_words(lines):
    """White page with one black bar per word; returns image, block, and each word's true box."""
    img = np.full((400, 600, 3), 255, np.uint8)
    truth, y = {}, 50
    for line in lines:
        x = 40
        for w, width in line:
            img[y:y + 24, x:x + width] = 0
            truth[w] = (x, y, x + width, y + 24)
            x += width + 18
        y += 50
    text = "\n".join(" ".join(w for w, _ in line) for line in lines)
    return img, {"label": "Paragraph", "bbox_xyxy": [30, 40, 580, y], "text": text}, truth


def test_word_box_on_synthetic_page():
    img, block, truth = _page_with_words([[("alpha", 90), ("beta", 60), ("gamma", 110)],
                                          [("delta", 70), ("eps", 40)],
                                          [("zeta", 80), ("eta", 50), ("theta", 100), ("iota", 45)]])
    for word, (x0, y0, x1, y1) in truth.items():
        r = wordbox.locate(img, [block], word, block["text"].replace("\n", " "), -1)
        bx0, by0, bx1, by1 = r["box"]
        assert r["exact"], word
        assert abs(bx0 - x0) <= 2 and abs(bx1 - x1) <= 2 and abs(by0 - y0) <= 2 and abs(by1 - y1) <= 2, word


def test_repeated_word_uses_same_occurrence():
    img, block, truth = _page_with_words([[("ab", 60), ("cd", 60)], [("ab", 90), ("ef", 50)]])
    para = "ab cd ab ef"
    first = wordbox.locate(img, [block], "ab", para, 0)["box"]
    second = wordbox.locate(img, [block], "ab", para, 6)["box"]
    assert first[1] < 80 < second[1]


def test_review_extras(api, tmp_path):  # noqa: F811
    b = _ready_book(api, tmp_path)
    flags = api.review_list(b)
    item = api.review_item(b, flags[0]["id"])
    assert item["count"] >= 1 and "scan" in item
    if item["scan"]:
        assert len(item["scan"]["rect"]) == 4 and item["scan"]["crop"].startswith("data:image/png")
        again = api.word_box(b, item["page"], item["para"], item["start"], item["word"], item["scan"]["rect"])
        assert again is None or again["crop"] is None              # same crop: image not resent
    # ignore all + undo a list of ids
    word = next(f["word"] for f in flags)
    r = api.review_decide(b, flags[0]["id"], "skip", "", True)
    assert set(r["ids"]) == {f["id"] for f in flags if f["word"] == word}
    api.review_undo(b, r["ids"])
    assert len(api.review_list(b)) == len(flags)


def test_compare_maps_paragraphs_to_blocks(api, tmp_path):  # noqa: F811
    b = _ready_book(api, tmp_path)
    C = api.compare(b, 1)
    assert C["number"] == 1 and len(C["para_blocks"]) == len(C["paragraphs"])
    assert any(C["para_blocks"]) and C["size"][0]
    assert api.compare(b, 2, True)["number"] == 2


def test_prefs_round_trip(api):  # noqa: F811
    assert api.prefs() == {}
    api.set_pref("motion", False)
    assert api.prefs() == {"motion": False}
