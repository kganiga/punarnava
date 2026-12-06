"""Run: python -m pytest -q   (base word lists not required)"""
from pathlib import Path

from punarnava import autofix, flagging, publish, telugu
from punarnava.lexicon import Lexicon

SAMPLE = Path(__file__).parent / "sample_book" / "text"


def raw_pages():
    return [f.read_text(encoding="utf-8") for f in sorted(SAMPLE.glob("p*.md"))]


# ---------- telugu helpers ----------

def test_bad_start_detected():
    assert telugu.starts_with_mark("ిపిల్లలు")
    assert not telugu.starts_with_mark("పిల్లలు")


def test_mixed_script():
    assert telugu.is_mixed_script("లేరుl")
    assert not telugu.is_mixed_script("లేరు")


def test_grapheme_distance_counts_aksharas():
    assert telugu.grapheme_distance("ముసలమ్మ", "ముసలమ్మా") == 1
    assert telugu.grapheme_distance("ముసలమ్మ", "ముసలమ్మ") == 0


def test_normalize_keeps_zwnj():
    assert "‌" in telugu.normalize("క‌ష")


# ---------- autofix ----------

def test_autofix_removes_noise_and_logs_it():
    pages, log = autofix.autofix_book(raw_pages())
    actions = [e["action"] for e in log.entries]
    assert actions.count("removed_stamp") == 1
    assert actions.count("removed_running_header") == 2
    assert actions.count("removed_page_number") == 2
    text = "\n".join(p for paras in pages for p in paras)
    assert "511815" not in text and "పాత కథలు 2" not in text


def test_autofix_joins_paragraph_across_pages():
    pages, _ = autofix.autofix_book(raw_pages())
    assert any("నిశ్శబ్దం అలుముకునేది" in p for p in pages[0])


def test_autofix_keeps_verse_lines():
    pages, _ = autofix.autofix_book(raw_pages())
    verse = [p for p in pages[1] if p.startswith("ఉ.")][0]
    assert verse.count("\n") == 2


def test_autofix_never_touches_story_words():
    raw = " ".join(raw_pages())
    pages, _ = autofix.autofix_book(raw_pages())
    for w in telugu.words(" ".join(p for paras in pages for p in paras)):
        assert w in raw


# ---------- flagging ----------

def test_flags_find_planted_errors(tmp_path):
    pages, _ = autofix.autofix_book(raw_pages())
    flags = flagging.flag_book(pages, Lexicon(tmp_path))
    high = {f.word: f for f in flags if f.priority == "high"}
    assert high["ిపిల్లలు"].reason == "bad_start"
    assert high["ిపిల్లలు"].suggestions == ["పిల్లలు"]
    assert high["లేరుl"].reason == "mixed_script"
    assert high["ముసలమ్మా"].suggestions == ["ముసలమ్మ"]


def test_learned_correction_is_flagged_next_time(tmp_path):
    lex = Lexicon(tmp_path)
    lex.add_correction("ముసలమ్మా", "ముసలమ్మ")
    flags = flagging.flag_book([["ముసలమ్మా వచ్చింది."]], Lexicon(tmp_path))
    assert flags[0].reason == "known_error" and flags[0].suggestions == ["ముసలమ్మ"]


def test_approved_words_stop_being_flagged(tmp_path):
    pages = [["మురిసిరి పిల్లలు."]]
    lex = Lexicon(tmp_path)
    assert any(f.word == "మురిసిరి" for f in flagging.flag_book(pages, lex))
    lex.approve(["మురిసిరి"])
    assert not any(f.word == "మురిసిరి" for f in flagging.flag_book(pages, Lexicon(tmp_path)))


# ---------- publish ----------

def test_typst_escapes_markup():
    src = publish.to_typst('---\ntitle: "T"\n---\n\nవాడు #1 *అని* [x]\n')
    assert r"\#1 \*అని\* \[x\]" in src


def test_assemble_marks_verse():
    md = publish.assemble([["పద్యం ఒకటి\nరెండు"]], "T")
    assert "::: verse" in md


def test_trailing_newline_is_not_verse():
    md = publish.assemble([["మొదటి పేరా.", "చివరి పేరా.\n"]], "T")
    assert "::: verse" not in md


def test_every_paragraph_reaches_the_pdf_source():
    pages, _ = autofix.autofix_book(raw_pages())
    src = publish.to_typst(publish.assemble(pages, "T"))
    for paras in pages:
        for p in paras:
            assert telugu.words(p)[0] in src
    assert ":::" not in src
