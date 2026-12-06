"""Regression tests on a real scanned page (tests/real_page)."""
from pathlib import Path

from punarnava import autofix, flagging, score, telugu
from punarnava.lexicon import Lexicon

HERE = Path(__file__).parent / "real_page"
TRUTH = (HERE / "truth.md").read_text(encoding="utf-8")
TESS = (HERE / "tesseract.txt").read_text(encoding="utf-8")


def _paras(text):
    return [[p.strip() for p in text.split("\n\n") if p.strip()]]


def test_score_identity_is_zero():
    s = score.score(TRUTH, TRUTH)
    assert s["aer"] == 0 and s["wer"] == 0


def test_tesseract_baseline_score():
    pages, _ = autofix.autofix_book([TESS])
    s = score.score("\n\n".join(pages[0]), TRUTH)
    assert 0.02 < s["aer"] < 0.06          # measured 3.9% on this page
    assert s["word_errors"] <= 16


def test_correct_text_has_no_high_flags(tmp_path):
    flags = flagging.flag_book(_paras(TRUTH.replace("# ", "")), Lexicon(tmp_path))
    assert [f.word for f in flags if f.priority == "high"] == []


def test_inflections_are_not_typos(tmp_path):
    flags = flagging.flag_book(_paras(TRUTH), Lexicon(tmp_path))
    words = {f.word for f in flags}
    for w in ("టామ్‌పై", "హక్‌కి", "హక్‌తోనూ"):
        assert w not in words


def test_tesseract_debris_is_high_priority(tmp_path):
    pages, _ = autofix.autofix_book([TESS])
    flags = flagging.flag_book(pages, Lexicon(tmp_path))
    high = {telugu.key(f.word) for f in flags if f.priority == "high"}
    assert "నము[దపు" in high
    assert any("౧౧౧౧" in w for w in high)


def test_junk_detector():
    assert telugu.is_junk_token("నము[దపు")
    assert telugu.is_junk_token("౧౧౧౧౧")
    assert not telugu.is_junk_token("సముద్రపు")
    assert not telugu.is_junk_token("పోవాలి’")
