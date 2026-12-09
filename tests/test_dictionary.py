"""Dictionary engine and rich-UI backend endpoints."""
import time
from pathlib import Path

import pytest

from punarnava import flagging, telugu
from punarnava.imageio import imread
from punarnava.dictionary import Dictionary, spellcheck
from punarnava.lexicon import Lexicon

REAL = Path(__file__).parent / "real_page"


@pytest.fixture
def dic(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    base = tmp_path / "base"
    base.mkdir()
    (base / "te_IN.txt").write_text("డగ్లస్\nస్వేచ్ఛ\nహంతకుడి\nసముద్రపు\nపాత్ర\nటామ్\n", encoding="utf-8")
    (base / "te_subs.txt").write_text("స్వేచ్చ\n", encoding="utf-8")
    d = Dictionary(base_dirs=(base,))
    d.build_index()
    return d


def test_nearest_ranks_by_letters_changed(dic):
    assert dic.nearest("డగ్గస్")[0] == "డగ్లస్"
    assert dic.nearest("స్వేచ్చ")[0] == "స్వేచ్ఛ"


def test_suggest_keeps_the_ending(dic):
    assert "హంతకుడికి" in dic.suggest("హంత్తకుడికి")


def test_status_and_breakdown(dic):
    assert dic.status("సముద్రపు") == "known"
    assert dic.status("పాత్రల") == "inflected"
    assert dic.lookup("పాత్రల")["stem"] == {"stem": "పాత్ర", "ending": "ల"}
    assert dic.status("నము") == "unknown"


def test_weak_spelling_flag(dic):
    flags = flagging.flag_book([["స్వేచ్చ దొరికింది."]], dic.lex, dic)
    f = [f for f in flags if f.word == "స్వేచ్చ"][0]
    assert f.reason == "weak_spelling" and f.suggestions[0] == "స్వేచ్ఛ"


def test_meanings_file_is_loaded(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "h"))
    (tmp_path / "h" / "dictionaries").mkdir(parents=True)
    (tmp_path / "h" / "dictionaries" / "brown.tsv").write_text("పాత్ర\ta vessel; a character in a play\n", encoding="utf-8")
    d = Dictionary(base_dirs=())
    assert d.lookup("పాత్ర")["meanings"][0]["text"].startswith("a vessel")


def test_approved_words_join_the_index(dic):
    assert dic.status("జిమ్‌ల") != "known"
    dic.add_approved(["జిమ్‌ల"])
    assert dic.status("జిమ్ల") == "known"            # joiner-insensitive


def test_spellcheck_offsets(dic):
    text = "టామ్ సముద్రపు నము"
    toks = spellcheck(text, dic)
    assert [(t["word"], t["status"]) for t in toks] == [("టామ్", "known"), ("సముద్రపు", "known"), ("నము", "unknown")]
    assert all(text[t["start"]:t["end"]] == t["word"] for t in toks)


# ---- app endpoints on the real page ----

@pytest.fixture
def app(tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    fitz = pytest.importorskip("fitz")
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    demo = tmp_path / "demo"
    demo.mkdir()
    (demo / "p0001.md").write_text((REAL / "tesseract.txt").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PUNARNAVA_DEMO_OCR", str(demo))
    monkeypatch.setenv("PUNARNAVA_DEMO_DELAY", "0")
    doc = fitz.open()
    r = fitz.open(str(REAL / "scan.jpg"))[0].rect
    doc.new_page(width=r.width, height=r.height).insert_image(r, filename=str(REAL / "scan.jpg"))
    doc.save(str(tmp_path / "real.pdf"))
    from punarnava.app.api import Api
    api = Api()
    b = api.add_book(str(tmp_path / "real.pdf"), "టెస్ట్")["id"]
    return api, b


def _run(api, b, kind, **o):
    api.start_job(b, kind, o)
    while api.job_status()["running"]:
        time.sleep(0.05)
    assert not api.job_status()["error"], api.job_status()["error"]


def test_native_image_extraction(app):
    api, b = app
    _run(api, b, "ocr", no_clean=True)
    import cv2
    h, w = imread(api._book(b) / "images" / "p0001.png").shape[:2]
    assert (w, h) == (2256, 2504)       # the scan's own pixels, not a 9000px render


def test_live_stats_compare_lookup(app):
    api, b = app
    _run(api, b, "ocr", no_clean=True)
    L = api.live(b, 0, 0)
    assert L["done"] == [1] and L["latest_text"] and L["latest_image"].startswith("data:image/jpeg")
    assert api.live(b, 1, 0).get("latest_text") is None          # not resent once seen
    _run(api, b, "autofix")
    _run(api, b, "flag")
    s = api.stats(b)
    assert s["words"] > 200 and s["by_reason"]
    C = api.compare(b, 1)
    assert C["image"] and C["paragraphs"] and C["flags"]
    assert api.lookup("డగ్గస్", b)["word"] == "డగ్గస్"


def test_review_item_includes_dictionary(app):
    api, b = app
    _run(api, b, "ocr", no_clean=True)
    _run(api, b, "autofix")
    _run(api, b, "flag")
    f = api.review_list(b)[0]
    it = api.review_item(b, f["id"])
    assert it["lookup"]["word"] == f["word"] and it["tokens"]
