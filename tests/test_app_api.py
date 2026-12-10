"""App backend: library, jobs and review actions (demo OCR, no model needed)."""
import time
from pathlib import Path

import pytest

SAMPLE = Path(__file__).parent / "sample_book" / "text"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PUNARNAVA_DEMO_OCR", str(SAMPLE))
    from punarnava.app.api import Api
    return Api()


def test_common_words_option_is_on_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    from punarnava import corpus
    from punarnava.app.api import Api
    a = Api()
    assert (a._common() is not None) == corpus.COMMON.exists()
    a.set_pref("trust_common_words", False)
    assert a._common() is None


def _pdf(tmp_path) -> Path:
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for i in range(3):
        doc.new_page().insert_text((72, 72), f"page {i + 1}")
    p = tmp_path / "scan.pdf"
    doc.save(str(p))
    return p


def _run(api, book, kind, **opts):
    api.start_job(book, kind, opts)
    while api.job_status()["running"]:
        time.sleep(0.05)
    st = api.job_status()
    assert not st["error"], st["error"]
    return st


def _ready_book(api, tmp_path):
    pytest.importorskip("cv2")
    b = api.add_book(str(_pdf(tmp_path)), "పరీక్ష", "")["id"]
    _run(api, b, "ocr", dpi=80)
    for kind in ("autofix", "flag"):
        _run(api, b, kind)
    return b


def test_full_flow_fixes_text_and_learns(api, tmp_path):
    b = _ready_book(api, tmp_path)
    flags = api.review_list(b)
    high = [f for f in flags if f["priority"] == "high"]
    assert {f["word"] for f in high} == {"ిపిల్లలు", "లేరుl", "ముసలమ్మా"}

    for f in high:
        api.review_decide(b, f["id"], "fix", f["suggestions"][0])
    text = "".join(p.read_text(encoding="utf-8") for p in (api._book(b) / "clean").glob("p*.md"))
    assert "ిపిల్లలు" not in text and "లేరుl" not in text and "ముసలమ్మా" not in text
    assert "పిల్లలు కూడా" in text and "లేరు." in text

    assert api.book(b)["high_open"] == 0
    from punarnava.lexicon import Lexicon
    assert Lexicon().corrections["ముసలమ్మా"] == "ముసలమ్మ"


def test_approve_resolves_every_flag_of_that_word(api, tmp_path):
    api.set_pref("trust_common_words", False)   # needs every unknown word flagged
    b = _ready_book(api, tmp_path)
    flags = api.review_list(b)
    dup = [f for f in flags if f["word"] == "ఆగలేదు"]
    assert len(dup) == 2
    api.review_decide(b, dup[0]["id"], "approve")
    assert not [f for f in api.review_list(b) if f["word"] == "ఆగలేదు"]


def test_fix_whole_book(api, tmp_path):
    api.set_pref("trust_common_words", False)   # needs every unknown word flagged
    b = _ready_book(api, tmp_path)
    f = [f for f in api.review_list(b) if f["word"] == "ఆగలేదు"][0]
    api.review_decide(b, f["id"], "fix", "ఆగిపోలేదు", True)
    text = "".join(p.read_text(encoding="utf-8") for p in (api._book(b) / "clean").glob("p*.md"))
    assert text.count("ఆగిపోలేదు") == 2 and "ఆగలేదు" not in text


def test_review_item_has_scan_crop(api, tmp_path):
    b = _ready_book(api, tmp_path)
    f = api.review_list(b)[0]
    item = api.review_item(b, f["id"])
    assert item["crop"].startswith("data:image/png;base64,")
    assert f["word"] in item["paragraph"]


def test_reclean_needs_confirmation(api, tmp_path):
    b = _ready_book(api, tmp_path)
    api.start_job(b, "autofix", {})
    while api.job_status()["running"]:
        time.sleep(0.05)
    assert "Already cleaned" in api.job_status()["error"]


def test_server_rejects_missing_token(api):
    import json
    import threading
    import urllib.error
    import urllib.request
    from punarnava.app.main import make_server
    srv = make_server(api, "secret")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    req = urllib.request.Request(base + "/api/list_books", data=b"[]", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403
    req.add_header("X-Token", "secret")
    assert json.loads(urllib.request.urlopen(req).read())["result"] == []
    srv.shutdown()
