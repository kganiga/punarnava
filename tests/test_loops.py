"""OCR repetition loops: caught, trimmed, and real repetition left alone."""
from punarnava import loops

PROSE = ("ఒళ్లు నొప్పులు తగ్గలేదు రవికి. నొప్పుల్ని భరించేంతగా కండరాలు ఇంకా గట్టిపడలేదని అర్థమైంది. "
         "మంటికొండ మీద మరో రెండు దినాలు విడిది చేశారు. ")

LONG = (PROSE + "రెండవరోజు మధ్యాహ్నం నీళ్ల తావున వంట చేస్తుంటే కొండ కింద నుంచి ఏదో చప్పుడు వినిపించింది. "
        "అందరూ ఆ వైపే చూస్తున్నారు, ఎవరికీ ఏమీ అర్థం కాలేదు. గురప్ప లేచి కర్ర పట్టుకొని ముందుకు నడిచాడు. "
        "గొర్రెలు బెదిరి ఒకదానిమీద ఒకటి పడుతూ పరుగెత్తాయి. కుక్క మొరుగుతూ వాటి వెనకే వెళ్లింది. "
        "కాసేపటికి అంతా సద్దుమణిగింది. రాత్రి చలిమంట దగ్గర కూర్చుని ఆ సంగతే మాట్లాడుకున్నారు. "
        "తెల్లవారగానే మంద కదిలింది, సెల దాటి పడమటి లోయలోకి దిగింది.")


def test_loops_from_a_real_book_are_found_and_cut_after_the_real_text():
    cases = [
        (PROSE + "కాళ్ల సందునించి గొర్రెను తప్పించాడు. " + "... " * 2000, "."),
        (PROSE + "మంచెలు, ఆదరించుట, " + "నాటకమునకు, " * 400, "నాటకమునకు,"),
        (PROSE + "\"జ్పో... " + "ప్పో... " * 600, "ప్పో..."),
        (PROSE + "ఫోన్లో. " + "5. " * 600, "5."),
        ("\" " * 1000, "\""),
    ]
    for text, unit in cases:
        assert loops.is_loop(text)
        cut = loops.trim(text)
        assert not loops.is_loop(cut)
        assert len(cut) < len(PROSE) + 60
        assert unit.strip(",. ") in cut[-15:]
    assert loops.trim(cases[1][0]).startswith(PROSE.strip())


def test_real_repetition_is_not_a_loop():
    refrain = "\n".join(["ఏమి సేతురా లింగా ఏమి సేతురా", "గంగ ఉదకము తెచ్చి నీకు లింగపూజలు సేతమంటే"] * 6)
    texts = [
        LONG,                                                  # long ordinary prose
        refrain,                                               # a refrain with lines between
        "హ హ హ హ హ హ! అని నవ్వాడు. " + PROSE,                    # laughter
        "అదుగో... ఆ... అదే... " + PROSE,                          # ellipses
        "విషయసూచిక\nమొదటి భాగం " + "." * 120 + " 5\nరెండవ భాగం " + ". " * 60 + " 17",  # TOC leaders
        "| పేరు | ఊరు |\n" + "| --- | --- |\n" + "| రవి | నెల్లూరు |\n" * 30,  # a table
        "రామ రామ రామ రామ రామ " + PROSE,                            # a short chant
        "",
    ]
    for t in texts:
        assert not loops.is_loop(t), t[:60]
        assert loops.trim(t) == t


def test_page_loops_lists_the_blocks_that_loop():
    page = {"blocks": [{"order": 0, "text": PROSE}, {"order": 1, "text": PROSE + "శ. " * 500}]}
    assert loops.page_loops(page) == [1]


def test_auto_clean_cuts_the_loop_and_review_shows_the_place(tmp_path):
    from punarnava import autofix, flagging
    from punarnava.lexicon import Lexicon
    raw = [LONG, PROSE + "\n\nకాళ్ల సందునించి గొర్రెను తప్పించాడు. " + "... " * 2000 + "\n\n" + PROSE]
    pages, log = autofix.autofix_book(raw)
    text = "\n\n".join(pages[1])
    assert "... ..." not in text and "తప్పించాడు" in text
    cuts = [e for e in log.entries if e["action"] == "ocr_loop"]
    assert len(cuts) == 1 and cuts[0]["page"] == 2 and cuts[0]["removed"] > 7000
    flags = flagging.flag_book(pages, Lexicon(tmp_path), cut=cuts)
    loop = [f for f in flags if f.reason == "ocr_loop"]
    assert len(loop) == 1 and loop[0].page == 2 and loop[0].priority == "high"


def test_a_loop_left_in_old_cleaned_text_is_one_flag_not_a_flood(tmp_path):
    from punarnava import flagging
    from punarnava.lexicon import Lexicon
    pages = [[PROSE, PROSE + "మంచెలు, ఆదరించుట, " + "నాటకమునకు, " * 400]]
    flags = [f for f in flagging.flag_book(pages, Lexicon(tmp_path)) if f.para == 1]
    assert [f.reason for f in flags] == ["ocr_loop"]


class _Req:
    def __init__(self, n):
        self.prompt, self.image, self.n = "p", None, n


class _Backend:
    def transcribe(self, requests):
        return [PROSE if r.n == 0 else PROSE + "శ. " * 500 for r in requests]


class _OCR:
    def __init__(self):
        self.backend = _Backend()


def test_guard_reads_a_looping_block_again_and_keeps_a_clean_second_reading():
    from punarnava.indicocr import _LoopGuard
    ocr, asked = _OCR(), []

    def retry(r):
        asked.append(r.n)
        return PROSE + "శబ్దం వినిపించింది."
    with _LoopGuard(ocr, retry):
        out = ocr.backend.transcribe([_Req(0), _Req(1)])
    assert asked == [1] and out[1].endswith("వినిపించింది.") and not loops.is_loop(out[1])
    assert "transcribe" not in ocr.backend.__dict__          # the backend is as it was


def test_guard_marks_a_block_that_still_loops():
    from punarnava.indicocr import _LoopGuard
    ocr = _OCR()
    with _LoopGuard(ocr, lambda r: PROSE + "5. " * 300) as g:
        out = ocr.backend.transcribe([_Req(0), _Req(1)])
    record = {"blocks": [{"order": i, "text": t} for i, t in enumerate(out)]}
    g.mark(record)
    assert "loop" not in record["blocks"][0] and record["blocks"][1]["loop"] == {"retried": True}


def test_second_reading_uses_a_tighter_crop_without_the_slivers_of_other_lines():
    from PIL import Image
    from punarnava.indicocr import _again, _tighter
    img = Image.new("RGB", (400, 100))
    assert _tighter(img).size == (400, 70)
    assert _tighter(Image.new("RGB", (400, 30))).size == (400, 30)      # too thin to cut
    req = _Req(1)
    req.image = img
    assert _again(req).image.size == (400, 70) and _again(req).prompt == "p"


def test_guard_retries_a_reading_the_backend_knows_got_stuck():
    from punarnava.indicocr import _LoopGuard
    ocr, stuck = _OCR(), {PROSE}
    with _LoopGuard(ocr, lambda r: PROSE + "చదివాడు.", stuck) as g:
        out = ocr.backend.transcribe([_Req(0)])
    assert out == [PROSE + "చదివాడు."] and g.log[0][1]["fixed"]


def test_a_counting_run_is_a_loop_and_is_cut_before_the_numbers():
    # కొండపొలం page 54: the decoder counted from 28 to past 287 after a place name
    head = "రాత్రి వెళ్లారు.\n“ఎమోంట్ మర్దనటోనేటు, బ్రెజిల్,"
    text = head + " " + ", ".join(str(n) for n in range(28, 290))
    assert loops.is_loop(text)
    assert loops.trim(text) == head
    # Telugu digits and a step other than one count too
    telugu = str.maketrans("0123456789", "౦౧౨౩౪౫౬౭౮౯")
    assert loops.is_loop("వరుస: " + ", ".join(str(n).translate(telugu) for n in range(28, 60)))
    assert loops.is_loop("వరుస: " + ", ".join(str(n) for n in range(10, 200, 5)))


def test_a_few_numbers_in_prose_are_not_a_counting_loop():
    for text in ["అధ్యాయాలు 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14 చదవండి. " * 2,  # 14 in a row
                 "1990, 1994, 1997, 2001, 2003, 2008, 2010, 2011, 2015, 2019, 2020, 2021, 2022, 2023, 2024, 2025",
                 "పేజీలు 12, 45, 78, 101, 133, 160, 190, 215, 240, 266, 290, 310, 333, 350, 371, 390",
                 "| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |"]:
        assert not loops.is_loop(text), text


def test_second_reading_keeps_every_whole_line_of_a_tall_paragraph():
    # page 54 of a real book: a flat 15% off a four-line paragraph cut its first line away
    from PIL import Image, ImageDraw
    from punarnava.indicocr import _tighter
    img = Image.new("L", (900, 254), 255)
    d = ImageDraw.Draw(img)
    for y in (17, 75, 131, 190):                       # the paragraph's own lines
        d.rectangle((20, y, 880, y + 38), fill=0)
    d.rectangle((20, 0, 880, 3), fill=0)               # the line above's descenders
    d.rectangle((20, 241, 880, 254), fill=0)           # the top of the next paragraph's line
    t = _tighter(img)
    assert 200 <= t.size[1] < 254
    rows = [y for y in range(t.size[1]) if min(t.crop((0, y, 900, y + 1)).getdata()) == 0]
    assert len(rows) == 4 * 39                         # all four lines, nothing of the others
