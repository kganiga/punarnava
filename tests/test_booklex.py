"""Book-level lexicon: line-break rejoins and letter-confusion fixes from the book's own words."""
from collections import Counter

from punarnava import autofix, booklex, flagging
from punarnava.lexicon import Lexicon

DICT = {"జరుగు", "అందు", "వాలి", "గారు", "మూడు", "కొంచెం", "దూరం", "నా", "చేతి", "ఒక", "కథ"}


def known(w):
    from punarnava import telugu
    return w in DICT or any(st in DICT for st in telugu.stems(w))


def ev(raw, common=(), seen=()):
    return booklex.Evidence(booklex.BookWords.from_raw(raw), known, lambda w: w in DICT,
                            lambda w: w in common, lambda w: w in seen)


def test_fragment_is_rejoined_when_the_book_uses_the_whole_word():
    e = ev(["ఒక ఈశ్వరమ్మ ఇంటి ఈశ్వరమ్మ కథ", "ఆ ఈశ్వ\nరమ్మకు అది"])
    assert booklex.should_join("ఈశ్వ", "రమ్మకు", e)        # book word ఈశ్వరమ్మ + కు


def test_two_real_words_stay_apart():
    e = ev(["ఒక కథ"])
    assert not booklex.should_join("నా", "చేతిలోని", e)    # నా is a word; చేతి+లోని is known
    assert not booklex.should_join("కొంచెం", "దూరంలో", e)


def test_word_then_unlisted_needs_more_than_wikipedia():
    e = ev([""], seen={"మూడురోజుల్లోనే"})
    assert not booklex.should_join("మూడు", "రోజుల్లోనే", e)
    e = ev([""], common={"జరుగుతుంది"})
    assert booklex.should_join("జరుగు", "తుంది", e)


def test_no_word_starts_with_a_doubled_letter():
    assert booklex.should_join("వస్తు", "న్నాను", ev([""]))


def test_both_words_join_only_when_the_book_writes_them_together():
    assert not booklex.should_join("వాలి", "గారు", ev([""]))
    assert booklex.should_join("వాలి", "గారు", ev(["మా వాలిగారు అన్నారు వాలిగారు ఇంకా"]))
    # written apart inside a line somewhere: always two words
    assert not booklex.should_join("వాలి", "గారు", ev(["మా వాలిగారు అన్నారు వాలిగారు", "ఆ వాలి గారు ఇంకా"]))


def test_autofix_uses_book_evidence_for_line_breaks():
    raw = ["మా ఈశ్వరమ్మ ఇల్లు. ఆ ఈశ్వరమ్మ కథ.\n\nఆ ఈశ్వ\nరమ్మకు అది నచ్చలేదు."]
    pages, log = autofix.autofix_book(raw, known)
    assert "ఈశ్వరమ్మకు" in pages[0][1]
    assert any("book evidence" in e["text"] for e in log.entries)
    off, _ = autofix.autofix_book(raw, known, book_fix=False)
    assert "ఈశ్వ రమ్మకు" in off[0][1]


def _book(n_right=6):
    paras = ["వాలిగారు వచ్చారు. " * n_right + "మా ఇల్లు. కామేశ్వరి వచ్చింది. " * 5,
             "అప్పుడు వారిగారు నవ్వారు.", "అప్పుడు కామేశ్వలి వెళ్ళింది."]
    return [paras]


def test_single_misread_is_only_suggested_without_a_recurring_confusion():
    d = booklex.decide([["వాలిగారు వచ్చారు. " * 6, "అప్పుడు వారిగారు నవ్వారు."]], known)
    assert d["వారిగారు"].fix == "వాలిగారు" and not d["వారిగారు"].auto


def test_recurring_confusion_is_fixed_and_logged():
    pages, changes, dec = booklex.fix_book(_book(), known)
    # ర/ల mixed up in two different word pairs of this book -> a confirmed confusion
    assert dec["వారిగారు"].auto and dec["కామేశ్వలి"].auto
    assert any(c["old"] == "వారిగారు" and c["new"] == "వాలిగారు" for c in changes)
    assert "వాలిగారు నవ్వారు" in pages[0][1]


def test_past_corrections_confirm_a_confusion():
    pages = [["వాలిగారు వచ్చారు. " * 6, "అప్పుడు వారిగారు నవ్వారు."]]
    d = booklex.decide(pages, known, corrections={"పరుగు": "పలుగు"})
    assert d["వారిగారు"].auto


def test_protected_letters_are_never_changed():
    pages = [["వెళ్లాడు ఆమె. " * 8, "అతను వెళ్ళాడు ఇంటికి.", "తఱచు తఱచు తఱచు తఱచు", "తరచు"]]
    d = booklex.decide(pages, known, corrections={"కళ": "కల", "పఱ": "పర"})
    assert "వెళ్ళాడు" not in d and "తరచు" not in d


def test_dictionary_words_are_never_candidates():
    pages = [["చేతిలో పని. " * 6, "చేనిలో పని."]]
    assert "చేనిలో" not in booklex.decide(pages, lambda w: w == "చేనిలో")


def test_auto_fixed_word_is_flagged_with_the_ocr_reading(tmp_path):
    pages = [["వాలిగారు వచ్చారు.", "అప్పుడు వాలిగారు నవ్వారు."]]
    fixed = [{"page": 1, "para": 1, "start": 7, "old": "వారిగారు", "new": "వాలిగారు", "action": "book_fix"}]
    flags = flagging.flag_book(pages, Lexicon(root=tmp_path), fixed=fixed)
    f = [f for f in flags if f.reason == "auto_fixed"]
    assert len(f) == 1 and f[0].suggestions == ["వారిగారు"] and f[0].priority == "high"


def test_a_word_wikipedia_knows_is_never_fixed_automatically():
    pages = [["చేతిలో పని. " * 6, "రాసాల చేనిలో మట్టి."]]
    d = booklex.decide(pages, known, corrections={"చేన": "చేత"}, seen=lambda w: w == "చేనిలో")
    assert d["చేనిలో"].fix == "చేతిలో" and not d["చేనిలో"].auto


def test_quality_report_ranks_pages_and_counts_auto_clean(tmp_path):
    import json
    from punarnava import report
    (tmp_path / "flags.json").write_text(json.dumps({"flags": [
        {"id": "a", "page": 2, "priority": "high", "reason": "near_frequent"},
        {"id": "b", "page": 1, "priority": "low", "reason": "unknown_rare"}]}), encoding="utf-8")
    (tmp_path / "autofix_log.json").write_text(json.dumps([
        {"page": 1, "action": "joined_broken_word", "text": "ఈశ్వ రమ్మకు -> ఈశ్వరమ్మకు (book evidence)"},
        {"page": 2, "action": "book_fix", "text": "x", "old": "వారిగారు", "new": "వాలిగారు"}]), encoding="utf-8")
    r = report.write(tmp_path, [["ఒక రెండు మూడు నాలుగు"], ["ఒక రెండు"]], "పుస్తకం")
    assert r["proofread_first"] == [2, 1]
    assert r["autoclean"]["line_break_joins"] == 1
    assert r["letter_fixes"][0]["new"] == "వాలిగారు"
    assert "వారిగారు → వాలిగారు" in (tmp_path / "quality.html").read_text(encoding="utf-8")
