"""Print-ready formatting: line joins, run-together words, punctuation, headings, cover, scripts."""
from punarnava import autofix, flagging, publish
from punarnava.lexicon import Lexicon

KNOWN = {"నందుకున్న", "అమెరికన్", "వచ్చాడు", "రాముడు", "ఇంటికి"}


def known(w):
    return w in KNOWN


def test_line_break_before_vowel_sign_is_joined():
    pages, log = autofix.autofix_book(["రాముడు ఇంటికి వచ్చ\nాడు అని చెప్పాడు."])   # line 2 starts with ా
    assert pages[0] == ["రాముడు ఇంటికి వచ్చాడు అని చెప్పాడు."]
    assert any(e["action"] == "joined_broken_word" for e in log.entries)


def test_two_real_words_on_two_lines_stay_two_words():
    pages, _ = autofix.autofix_book(["రాముడు\nఇంటికి\nవచ్చాడు."], known, seen=lambda w: True)
    assert pages[0] == ["రాముడు ఇంటికి వచ్చాడు."]


def test_broken_word_joined_when_the_joined_form_is_known():
    seen = {"అనుభవిస్తున్నారు"}.__contains__
    pages, _ = autofix.autofix_book(["వారు అనుభవి\nస్తున్నారట ఇక్కడ."], known, seen)
    assert pages[0] == ["వారు అనుభవి స్తున్నారట ఇక్కడ."]          # joined form unknown: left alone
    pages, _ = autofix.autofix_book(["వారు అనుభవి\nస్తున్నారు ఇక్కడ."], known, seen)
    assert pages[0] == ["వారు అనుభవిస్తున్నారు ఇక్కడ."]


def test_run_together_words_split_only_when_both_halves_are_known():
    pages, _ = autofix.autofix_book(["వాటాల నందుకున్నఅమెరికన్ స్వార్థపరులు"], known)
    assert pages[0] == ["వాటాల నందుకున్న అమెరికన్ స్వార్థపరులు"]
    pages, _ = autofix.autofix_book(["వాటాల నందుకున్నఅమెరికన్ స్వార్థపరులు"])   # no word list: untouched
    assert pages[0] == ["వాటాల నందుకున్నఅమెరికన్ స్వార్థపరులు"]


def test_punctuation_spacing():
    assert autofix.tidy_punctuation("ఎంతసేపీ ఏడుపు ! నేనేం చెయ్యాలి ?") == "ఎంతసేపీ ఏడుపు! నేనేం చెయ్యాలి?"
    assert autofix.tidy_punctuation("“ రబ్బరు తెస్తారా ”") == "“రబ్బరు తెస్తారా”"
    assert autofix.tidy_punctuation("ఇ.డి.మోరెల్ అన్నాడు...") == "ఇ.డి.మోరెల్ అన్నాడు..."


def test_heading_is_never_joined_with_the_next_page():
    pages, _ = autofix.autofix_book(["## కాళికాలయం", "మొదటి భాగం కథ మొదలు"])
    assert pages[0] == ["## కాళికాలయం"] and pages[1] == ["మొదటి భాగం కథ మొదలు"]


def test_multi_line_title_block_stays_a_heading():
    from punarnava.ocr import blocks_to_markdown
    md = blocks_to_markdown({"blocks": [{"label": "Section-title", "order": 1, "text": "కాళికాలయం\n(మొదటి భాగం)"}]})
    assert md.startswith("## కాళికాలయం (మొదటి భాగం)")


def test_unpaired_quote_goes_to_review():
    fl = flagging.flag_book([["అతను ఇలా అన్నాడు” అని.", "“సరే” అన్నాడు."]], Lexicon())
    q = [f for f in fl if f.reason == "unpaired_quote"]
    assert len(q) == 1 and q[0].para == 0 and q[0].word == "”" and q[0].priority == "low"


def test_other_script_words_left_out_of_exports():
    pages, dropped = publish.drop_other_scripts([["## ಮತ್ತೆಪ್ಪಾ కాళికాలయం", "## ಮತ್ತೆ"]])
    assert pages == [["## కాళికాలయం"]] and dropped == ["ಮತ್ತೆಪ್ಪಾ", "ಮತ್ತೆ"]


def test_first_picture_page_becomes_the_cover():
    cover, pages = publish.cover_page([["![](figures/p0001_page.png)"], ["కథ"]])
    assert cover == "figures/p0001_page.png" and pages == [[], ["కథ"]]
    md = publish.assemble(pages, "కాళికాలయం", "మధుబాబు", cover=cover)
    assert 'cover-image: "figures/p0001_page.png"' in md
    tex = publish.to_latex(md)
    assert "titlepage" in tex and "p0001_page.png" in tex and "WordSpace" in tex and "emergencystretch" in tex
    cover, _ = publish.cover_page([["కథ"], ["![](figures/p0002_page.png)"]])
    assert cover == ""                      # a picture page later in the book is not the cover


def test_common_words_are_not_listed_as_unknown_but_still_checked(tmp_path):
    pages = [["కలకలం రేగింది. కలకలం రేగింది. కలకలం రేగింది. జనవరిలో ఒక కొత్తపదం వచ్చింది."]]
    lex = Lexicon(tmp_path)          # not the words this PC approved
    before = {f.word: f.reason for f in flagging.flag_book(pages, lex)}
    after = {f.word: f.reason for f in flagging.flag_book(pages, lex, common=lambda w: True)}
    assert all(r != "unknown_rare" for r in after.values())
    assert {w for w, r in before.items() if r != "unknown_rare"} <= set(after)    # stronger checks stay


def test_common_word_next_to_a_frequent_word_is_low_priority(tmp_path):
    pages = [["వెళ్లాడు. వెళ్లాడు. వెళ్లాడు. వాళ్లు వెళ్లారు."]]
    lex = Lexicon(tmp_path)          # not the words this PC approved
    assert {f.word: f.reason for f in flagging.flag_book(pages, lex)}["వెళ్లారు"] == "near_frequent"
    f = {f.word: f for f in flagging.flag_book(pages, lex, common=lambda w: w == "వెళ్లారు")}["వెళ్లారు"]
    assert f.reason == "near_common" and f.priority == "low" and f.suggestions
