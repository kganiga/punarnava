"""Backend for the reworked UI: title/author guesses, word boxes, review extras, prefs."""
from pathlib import Path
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


def test_stop_now_ends_reading_at_once(api, tmp_path, monkeypatch):
    import time
    from test_app_api import _pdf
    monkeypatch.setenv("PUNARNAVA_DEMO_DELAY", "30")       # each page would take 30 s
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    api.start_job(b, "ocr", {"dpi": 80})
    t = time.time()
    while api.job.proc is None and time.time() - t < 60:
        time.sleep(0.2)
    time.sleep(3)
    assert api.stop_now() is True
    t = time.time()
    while api.job.running and time.time() - t < 20:
        time.sleep(0.2)
    assert not api.job.running and time.time() - t < 20      # well before the page could finish
    assert not api.job.error and "Stopped now" in api.job.message
    assert not list((api._book(b) / "json").glob("p*.json"))  # the cut-off page is not marked done


def test_delete_book_moves_it_to_trash(api, tmp_path):
    from test_app_api import _pdf
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    moved = api.delete_book(b)["moved_to"]
    assert all(x["id"] != b for x in api.list_books())
    assert (Path(moved) / "book.json").exists()


def test_replace_word_from_suggestion(api, tmp_path):
    from test_app_api import _pdf
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    t = api._book(b) / "text"
    t.mkdir(exist_ok=True)
    (t / "p0001.md").write_text("మొదటి పేరా\n\nరాజు వచ్చాడు. రాజు నవ్వాడు.\n", encoding="utf-8")
    r = api.replace_word(b, 1, 1, 14, "రాజు", "రాణి")
    assert r["start"] == 14
    assert (t / "p0001.md").read_text(encoding="utf-8") == "మొదటి పేరా\n\nరాజు వచ్చాడు. రాణి నవ్వాడు.\n"


def test_reread_one_page_keeps_the_rest(api, tmp_path):
    import time
    from test_app_api import _ready_book
    b = _ready_book(api, tmp_path)
    d = api._book(b)
    flags = json.loads((d / "flags.json").read_text(encoding="utf-8"))["flags"]
    other = [f for f in flags if f["page"] != 2]
    if other:                                   # a review decision elsewhere must survive
        api.review_decide(b, other[0]["id"], "skip")
    before = {n: (d / "clean" / f"p{n:04d}.md").read_text(encoding="utf-8") for n in (1, 3)}
    r = api.reread(b, [2])
    assert r["pages"] == [2] and (Path(r["backup"]) / "json" / "p0002.json").exists()
    t = time.time()
    while api.job.running and time.time() - t < 120:
        time.sleep(0.1)
    assert not api.job.error, api.job.error
    assert (d / "json" / "p0002.json").exists() and (d / "clean" / "p0002.md").exists()
    assert not (d / "reread.json").exists()
    assert {n: (d / "clean" / f"p{n:04d}.md").read_text(encoding="utf-8") for n in (1, 3)} == before
    after = json.loads((d / "flags.json").read_text(encoding="utf-8"))["flags"]
    assert [f["id"] for f in after if f["page"] != 2] == [f["id"] for f in other]
    if other:
        assert other[0]["id"] in json.loads((d / "review.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        api.reread(b, [99])


def test_plan_pages_and_printed_numbering(api, tmp_path):
    from test_app_api import _ready_book
    b = _ready_book(api, tmp_path)
    P = api.plan_pages(b, "1, 2-3, 99, x")
    assert P["pages"] == [1, 2, 3] and P["bad"] == ["99", "x"] and P["already"] == [1, 2, 3]
    assert api.set_numbering(b, 1)["page_offset"] == 1          # book page 2 is printed page 1
    assert api.plan_pages(b, "1-2", printed=True)["pages"] == [2, 3]
    assert api.set_numbering(b, None)["page_offset"] is None
    assert api.detect_numbering(b)["offset"] is None            # test pages print no numbers


def test_queue_reads_cleans_and_flags_books_in_order(api, tmp_path):  # noqa: F811
    import time
    from test_app_api import _pdf
    a = api.add_book(str(_pdf(tmp_path)), "ఒకటి", "")["id"]
    b = api.add_book(str(_pdf(tmp_path)), "రెండు", "")["id"]
    api.queue_add(a, "1-2")
    api.queue_add(b)
    api.queue_move(b, -1)                                   # b first now
    assert [it["book"] for it in api.queue_list()["items"]] == [b, a]
    api.queue_start()
    t = time.time()
    while api.queue_list()["running"] and time.time() - t < 120:
        time.sleep(0.1)
    q = api.queue_list()
    assert [it["state"] for it in q["items"]] == ["done", "done"], q["items"]
    assert api.book(b)["ocr_done"] == 3 and api.book(a)["ocr_done"] == 2      # page choice kept
    assert api.book(a)["flagged"] and api.book(b)["flagged"]
    rep = {r["book"]: r for r in q["report"]["books"]}
    assert rep[b]["state"] == "done" and rep[a]["pages_read"] == 2
    api.queue_remove(a)
    assert [it["book"] for it in api.queue_list()["items"]] == [b]


def test_review_while_reading(api, tmp_path):  # noqa: F811
    from test_app_api import _pdf, _run
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    _run(api, b, "ocr", dpi=80, pages="1-2")
    s = api.book(b)
    assert s["cleaned"] and s["flagged"]                    # words to review without any extra step
    flags = api.review_list(b)
    assert flags and {f["page"] for f in flags} <= {1, 2}
    f = flags[0]
    api.review_decide(b, f["id"], "approve")
    d = api._book(b)
    reviewed_text = (d / "clean" / f"p{f['page']:04d}.md").read_text(encoding="utf-8")
    _run(api, b, "ocr", dpi=80)                             # the rest of the book
    assert api.book(b)["ocr_done"] == 3
    assert (d / "clean" / "p0003.md").exists()
    assert (d / "clean" / f"p{f['page']:04d}.md").read_text(encoding="utf-8") == reviewed_text
    assert f["id"] in json.loads((d / "review.json").read_text(encoding="utf-8"))   # decision kept
    # once a decision exists, a full Clean needs the explicit overwrite again
    api.start_job(b, "autofix", {})
    while api.job_status()["running"]:
        pass
    assert "Already cleaned" in api.job_status()["error"]


def test_review_while_reading_can_be_turned_off(api, tmp_path):  # noqa: F811
    from test_app_api import _pdf, _run
    api.set_pref("review_while_reading", False)
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    _run(api, b, "ocr", dpi=80, pages="1")
    assert not api.book(b)["cleaned"]


def test_queue_left_running_by_a_closed_app_shows_as_stopped(api):  # noqa: F811
    from punarnava.app.api import library_root
    import json as _j
    (library_root() / "x").mkdir()
    (library_root() / "x" / "book.json").write_text("{}", encoding="utf-8")
    (library_root().parent / "queue.json").write_text(_j.dumps(
        {"running": True, "items": [{"book": "x", "pages": "", "state": "reading"}]}), encoding="utf-8")
    q = api.queue_list()
    assert q["running"] is False and q["items"][0]["state"] == "stopped"


def test_status_strip_and_page_glossary(api, tmp_path):
    """Per-page akshara counts for the status strip; old words of one page with their meaning."""
    from punarnava import telugu
    from punarnava.dictionary import meanings_root
    b = _ready_book(api, tmp_path)
    d = api._book(b)
    files = sorted((d / "clean").glob("p*.md"))
    aks = api.stats(b)["page_aksharas"]
    assert len(aks) == len(files)
    assert aks[0] == sum(len(telugu.graphemes(w)) for w in telugu.words(files[0].read_text(encoding="utf-8")))
    assert api.live(b)["page_aksharas"] == aks
    word = max(telugu.words(files[0].read_text(encoding="utf-8")), key=lambda w: len(telugu.graphemes(w)))
    (meanings_root() / "brown.tsv").write_text(f"{word}\tA test meaning.\n", encoding="utf-8")
    g = api.page_glossary(b, 1)
    assert [e["meaning"] for e in g if e["headword"] == telugu.key(word)] == ["A test meaning."]
    assert api.page_glossary(b, 99) == []


def test_replace_everywhere_typed_word(api, tmp_path):
    b = _ready_book(api, tmp_path)
    d = api._book(b)
    text = lambda: "".join(p.read_text(encoding="utf-8") for p in sorted((d / "clean").glob("p*.md")))
    n = text().count("ఆగలేదు")
    assert n >= 2
    assert api.replace_everywhere(b, "ఆగలేదు", "ఆగిపోలేదు")["count"] == n
    assert "ఆగలేదు" not in text() and text().count("ఆగిపోలేదు") == n
    with pytest.raises(ValueError):
        api.replace_everywhere(b, "ఆగిపోలేదు", "  ")


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows taskbar only")
def test_window_gets_own_taskbar_identity():
    """Store Python's package icon would otherwise show on the taskbar: the window carries its own."""
    import ctypes
    from punarnava.app.main import ICON, set_window_identity
    user32 = ctypes.windll.user32
    user32.CreateWindowExW.restype = ctypes.c_void_p
    hwnd = user32.CreateWindowExW(0, "STATIC", "punarnava-test", 0, 0, 0, 10, 10, None, None, None, None)
    assert hwnd
    try:
        set_window_identity([hwnd], "Punarnava.Test", ICON, "Punarnava")
    finally:
        user32.DestroyWindow(ctypes.c_void_p(hwnd))
