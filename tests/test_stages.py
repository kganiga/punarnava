"""Tests for the pipeline stages added in Dec 2026: deskew, figures, flag-only dictionary,
glossary and the export formats (no OCR model needed)."""
import json
import zipfile
from pathlib import Path

import pytest

from punarnava import autofix, figures, flagging, glossary, ocr, preprocess, publish, telugu
from punarnava.lexicon import Lexicon

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
REAL = Path(__file__).parent / "real_page"


def _real_gray():
    from punarnava.imageio import imread
    return cv2.cvtColor(imread(REAL / "scan.jpg"), cv2.COLOR_BGR2GRAY)


# ---------- deskew ----------

@pytest.mark.parametrize("tilt", [2.0, -3.0, 5.0])
def test_deskew_recovers_tilt(tilt):
    g = _real_gray()
    base = preprocess.skew_angle(g)                  # the scan itself is ~0.25 degrees off
    found = preprocess.skew_angle(preprocess.rotate(g, tilt))
    assert abs((found - base) + tilt) < 0.2


def test_deskew_leaves_blank_page_alone():
    blank = np.full((800, 600), 255, np.uint8)
    img, angle = preprocess.deskew(blank)
    assert angle == 0.0 and img is blank


# ---------- figures ----------

def _page_with_figure():
    img = np.full((1000, 800, 3), 255, np.uint8)
    cv2.rectangle(img, (420, 500), (760, 900), (40, 80, 160), -1)        # the "picture"
    page = {"blocks": [
        {"order": 0, "label": "Paragraph", "type": "Text", "bbox_xyxy": [50, 50, 750, 450], "text": "మొదటి పేరా."},
        {"order": 1, "label": "Diagram", "type": "Figure", "bbox_xyxy": [420, 500, 760, 900], "text": ""},
        {"order": 2, "label": "Paragraph", "type": "Text", "bbox_xyxy": [50, 500, 400, 900], "text": "రెండో పేరా."},
        {"order": 3, "label": "Image", "type": "Figure", "bbox_xyxy": [0, 0, 10, 10], "text": ""},   # speck
    ]}
    return img, page


def test_figures_are_cropped_in_colour_and_kept_in_place(tmp_path):
    img, page = _page_with_figure()
    figs = figures.extract(page, img, tmp_path, "p0003")
    assert [f["file"] for f in figs] == ["figures/p0003_1.png"]
    from punarnava.imageio import imread
    crop = imread(tmp_path / "figures" / "p0003_1.png")
    assert crop.shape[:2] == (400 + 2 * figures.PAD, 340 + 2 * figures.PAD)
    assert tuple(crop[200, 170]) == (40, 80, 160)                       # colour kept
    md = ocr.blocks_to_markdown(page)
    assert md == "మొదటి పేరా.\n\n![](figures/p0003_1.png)\n\nరెండో పేరా.\n"   # no OCR text from it


def test_ocr_pdf_extracts_figures(tmp_path, monkeypatch):
    fitz = pytest.importorskip("fitz")
    img, page = _page_with_figure()
    pdf = tmp_path / "b.pdf"
    doc = fitz.open()
    doc.new_page(width=800 * 72 / 150, height=1000 * 72 / 150)
    doc.save(str(pdf))

    class Stub:
        def parse(self, path):
            return json.loads(json.dumps(page))
    monkeypatch.setattr(ocr, "load_model", lambda: Stub())
    ocr.ocr_pdf(pdf, tmp_path / "book", dpi=150, clean=False)
    book = tmp_path / "book"
    assert (book / "figures" / "p0001_1.png").exists()
    assert "![](figures/p0001_1.png)" in (book / "text" / "p0001.md").read_text(encoding="utf-8")
    saved = json.loads((book / "json" / "p0001.json").read_text(encoding="utf-8"))
    assert saved["figures"][0]["file"] == "figures/p0001_1.png"
    assert json.loads((book / "timing.json").read_text())[0]["figures"] == 1


def test_autofix_keeps_figure_lines_and_never_joins_them():
    pages, log = autofix.autofix_book(["మొదటి పేరా కొనసాగుతుంది\n\n![](figures/p0001_1.png)",
                                       "తరువాతి పేజీ."])
    assert pages[0] == ["మొదటి పేరా కొనసాగుతుంది", "![](figures/p0001_1.png)"]
    assert pages[1] == ["తరువాతి పేజీ."]
    assert not any(e["action"] == "removed_stamp" for e in log.entries)


# ---------- dictionary: flag only, never change ----------

OLD_TEXT = "ఆతఁడు ఱంపము తెచ్చెను. వానికి నీఁటిలో ఱాయి దొరికెను. కొండఱు వచ్చిరి."


def test_old_letters_survive_cleanup_and_flagging(tmp_path):
    pages, _ = autofix.autofix_book([OLD_TEXT])
    assert pages == [[OLD_TEXT]]                       # ఱ and ఁ untouched
    before = json.dumps(pages, ensure_ascii=False)
    flags = flagging.flag_book(pages, Lexicon(tmp_path))
    assert json.dumps(pages, ensure_ascii=False) == before      # flagging never edits
    assert flags, "unknown old words are flagged for review"
    for f in flags:                                    # every flag points at the text as it is
        assert pages[0][f.para][f.start:f.end] == f.word


def test_nfc_keeps_old_letters():
    assert telugu.normalize("ఱఁ") == "ఱఁ"


# ---------- glossary ----------

def test_glossary_picks_old_words_with_pages():
    old = {telugu.key("రాజ్యము"): ("C.P. Brown (1903)", "A kingdom, realm."),
           telugu.key("ఇల్లు"): ("C.P. Brown (1903)", "A house."),
           telugu.key("అల"): ("C.P. Brown (1903)", "A wave.")}
    modern = {telugu.key("ఇల్లు")}
    pages = [["ఆ రాజ్యమునకు రాజు.", "![](figures/p0001_1.png)"], ["ఇల్లు చిన్నది."], ["రాజ్యము పెద్దది. అల"]]
    entries = glossary.build(pages, old, modern)
    assert [e.headword for e in entries] == ["రాజ్యము"]           # modern ఇల్లు and short అల out
    assert entries[0].pages == [1, 3] and entries[0].places == [(1, 0), (3, 0)]
    md = glossary.to_markdown(entries)
    assert md.startswith("# పాత తెలుగు పదకోశం") and "పుట 1, 3" in md


# ---------- exports ----------

def _book(tmp_path):
    book = tmp_path / "book"
    (book / "figures").mkdir(parents=True)
    from punarnava.imageio import imwrite
    imwrite(book / "figures" / "p0002_1.png", np.full((60, 80, 3), 120, np.uint8))
    pages = [["# మొదటి అధ్యాయం", "ఆ రాజ్యమునకు రాజు వచ్చెను. 50% & #1"],
             ["పద్యం ఒకటి\nపద్యం రెండు", "![](figures/p0002_1.png)", "చివరి పేరా."]]
    return book, pages


def test_all_formats_are_written(tmp_path, monkeypatch):
    book, pages = _book(tmp_path)
    old = {telugu.key("రాజ్యము"): ("C.P. Brown (1903)", "A kingdom.")}
    monkeypatch.setattr(glossary, "load_sources", lambda dic=None: (old, set()))
    r = publish.publish_all(book, pages, "పుస్తకం", "రచయిత",
                            formats=("md", "txt", "docx", "epub", "pdf"))
    assert r["glossary_words"] == 1 and r["pdf_engine"] in ("Typst", "LuaLaTeX")
    assert r["missing_glyphs"] == []
    txt = (book / "book.txt").read_text(encoding="utf-8")
    assert "[చిత్రం: figures/p0002_1.png]" in txt and "పాత తెలుగు పదకోశం" in txt and "<!--" not in txt
    with zipfile.ZipFile(book / "book.docx") as z:
        assert any(n.startswith("word/media/") for n in z.namelist())     # figure embedded
        assert "Mandali" in z.read("word/styles.xml").decode("utf-8")
        assert "రాజ్యమునకు" in z.read("word/document.xml").decode("utf-8")
    with zipfile.ZipFile(book / "book.epub") as z:
        assert any(n.endswith(".png") for n in z.namelist())
    fitz = pytest.importorskip("fitz")
    with fitz.open(str(book / "book.pdf")) as d:
        assert round(d[0].rect.width / 72, 1) == 6.0 and round(d[0].rect.height / 72, 1) == 9.0
        assert any(p.get_images() for p in d)
        text = "".join(p.get_text() for p in d)
    assert "పదకోశం" in text


def test_latex_source(tmp_path):
    book, pages = _book(tmp_path)
    e = glossary.Entry("రాజ్యమునకు", "రాజ్యము", "A kingdom_x.", "C.P. Brown (1903)", [1], [(1, 1)])
    md = publish.assemble_with_pages(pages, "పుస్తకం", "", glossary.to_markdown([e]))
    tex = publish.to_latex(md, "6x9", [e])
    assert "paperwidth=6in,paperheight=9in" in tex and "Renderer=HarfBuzz" in tex
    assert r"\label{gw-1-1}ఆ రాజ్యమునకు" in tex                    # occurrence labelled
    assert r"50\% \& \#1" in tex and r"A kingdom\_x." in tex
    assert r"\includegraphics" in tex and "figures/p0002_1.png" in tex
    assert "\\begin{verse}\nపద్యం ఒకటి \\\\\nపద్యం రెండు\n\\end{verse}" in tex
    assert tex.count("పాత తెలుగు పదకోశం") == 1 and "<!--" not in tex
    printed = publish.to_latex(md, "6x9", [e], {"gw-1-1": "7"})
    assert "--- పుట 7" in printed


def test_missing_glyphs_reports_uncovered_characters():
    assert publish.missing_glyphs("తెలుగు ఱ ఁ abc") == {}
    assert "\u0c5d" in publish.missing_glyphs("\u0c5d")      # rare letter (NAKAARA POLLU, 2021)


def test_body_asterisks_stay_literal(tmp_path):
    md = publish.assemble([["వాడు *అని* **x** అన్నాడు"]], "T", "", "# పాత తెలుగు పదకోశం\n\n**పదం**: అర్థం")
    assert "వాడు *అని* **x** అన్నాడు" in publish.to_text(md)
    assert r"\*అని\*" in publish.to_typst(md) and "#strong[పదం]" in publish.to_typst(md)
    assert "వాడు *అని* **x**" in publish.to_latex(md)


def test_other_indic_script_is_flagged_high(tmp_path):
    flags = flagging.flag_book([["## ಮತ್ತೆಪ್ಪಾಚಾರ್‍ಯ", "తెలుగు పేరా ఇది."]], Lexicon(tmp_path))
    other = [f for f in flags if f.reason == "other_script"]
    assert other and other[0].priority == "high" and other[0].para == 0


# ---------- raju_peda fixes: imprint lines, copyright mark, text under figures ----------

def test_figure_crop_never_removes_text_under_it(tmp_path):
    """A figure box that overlaps text (cover art next to the publisher's name)
    must not drop that text: the crop is added, the OCR text stays."""
    img = np.full((1000, 800, 3), 255, np.uint8)
    page = {"height": 1000, "blocks": [
        {"order": 0, "label": "Diagram", "type": "Figure", "bbox_xyxy": [0, 0, 800, 800], "text": ""},
        {"order": 1, "label": "Contact-info", "type": "Text", "bbox_xyxy": [100, 700, 700, 780],
         "text": "నవరత్న బుక్ హౌస్"},
        {"order": 2, "label": "Paragraph", "type": "Text", "bbox_xyxy": [100, 820, 700, 950],
         "text": "విజయవాడ-520002"},
    ]}
    figures.extract(page, img, tmp_path, "p0001")
    md = ocr.blocks_to_markdown(page)
    assert "![](figures/p0001_1.png)" in md
    assert "నవరత్న బుక్ హౌస్" in md and "విజయవాడ-520002" in md


def test_imprint_folio_kept_running_header_dropped():
    """IndicDocLayout labels imprint lines (edition, copyright) as Folio, like
    running headers. Keep the mid-page / multi-line ones, drop top/bottom lines."""
    page = {"height": 4200, "blocks": [
        {"order": 0, "label": "Folio", "type": "PageNumber", "bbox_xyxy": [900, 250, 2000, 330],
         "text": "రాజు పేద"},                                             # header, top
        {"order": 1, "label": "Folio", "type": "PageNumber", "bbox_xyxy": [400, 911, 1600, 1202],
         "text": "ప్రథమ ముద్రణ :\nనవంబర్ 2000"},                       # imprint
        {"order": 2, "label": "Paragraph", "type": "Text", "bbox_xyxy": [400, 1400, 2500, 1600],
         "text": "© ప్రచురణ హక్కులు"},
        {"order": 3, "label": "Folio", "type": "PageNumber", "bbox_xyxy": [400, 2000, 1600, 2080],
         "text": "వెల: రు.8/-"},                                          # single line, mid-page
        {"order": 4, "label": "Page-number", "type": "PageNumber", "bbox_xyxy": [1200, 4000, 1300, 4080],
         "text": "4"},
        {"order": 5, "label": "Folio", "type": "PageNumber", "bbox_xyxy": [900, 3700, 2000, 3780],
         "text": "టామ్సాయర్ ప్రపంచయాత్ర"},                              # footer line
    ]}
    md = ocr.blocks_to_markdown(page)
    assert "ప్రథమ ముద్రణ :\nనవంబర్ 2000" in md
    assert "© ప్రచురణ హక్కులు" in md and "వెల: రు.8/-" in md
    assert "రాజు పేద" not in md and "టామ్సాయర్" not in md and "\n4\n" not in "\n" + md


def test_recognizer_decoder_keeps_copyright_mark():
    """The recognizer's vocab is SentencePiece-style (▁ + <0xNN> byte fallback) but
    transformers gives it a byte-level decoder, so © came out as '�'."""
    tokenizers = pytest.importorskip("tokenizers")
    from tokenizers import Tokenizer, decoders, models
    from punarnava.indicocr import _fix_decoder
    vocab = {"<unk>": 0, "▁©": 1, "<0xC2>": 2, "<0xA9>": 3, "▁ప్రచురణ": 4}
    tok = Tokenizer(models.WordLevel(vocab, unk_token="<unk>"))
    tok.decoder = decoders.ByteLevel()

    class Fake:
        backend_tokenizer = tok
    f = Fake()
    _fix_decoder(f)
    assert tok.decode([1, 4]).strip() == "© ప్రచురణ"
    assert tok.decode([2, 3, 4]).strip() == "© ప్రచురణ"
    _fix_decoder(f)                                        # idempotent
