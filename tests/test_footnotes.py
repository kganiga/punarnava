"""Footnotes: detected on the page, linked to their mark, exported as native notes."""
import zipfile

from punarnava import autofix, footnotes, publish


def test_marked_note_is_linked_to_its_word():
    body, notes = footnotes.extract(["రాముడు అడవికి వెళ్ళాడు* అని చెప్పారు.", "మరొక పేరా.",
                                     "* ఇది వాల్మీకి రామాయణం నుండి."], 7)
    assert body == ["రాముడు అడవికి వెళ్ళాడు[^7-1] అని చెప్పారు.", "మరొక పేరా."]
    assert notes == ["[^7-1]: ఇది వాల్మీకి రామాయణం నుండి."]


def test_number_marks_match_across_scripts_and_never_a_year():
    body, notes = footnotes.extract(["1967లో ఆయన అన్నాడు¹ కాదు.", "౧. పాత పత్రిక."], 3)
    assert body == ["1967లో ఆయన అన్నాడు[^3-1] కాదు."] and notes == ["[^3-1]: పాత పత్రిక."]


def test_numbered_list_without_a_body_mark_stays_text():
    paras = ["ఈ పుస్తకంలో మూడు భాగాలు.", "1. మొదటి భాగం", "2. రెండో భాగం"]
    assert footnotes.extract(paras, 1) == (paras, [])


def test_layout_labelled_note_without_mark_goes_to_page_end():
    body, notes = footnotes.extract(["మొదటి పేరా.", "రెండో పేరా.", "[^]: ఈ మాట పాతది."], 2)
    assert body == ["మొదటి పేరా.", "రెండో పేరా.[^2-1]"] and notes == ["[^2-1]: ఈ మాట పాతది."]


def test_autofix_keeps_notes_out_of_the_cross_page_join():
    raw = ["ఆయన ఇంటికి వచ్చాడు* అప్పుడు అందరూ\n\n* ఇది కల్పితం.",
           "భోజనం చేశారు."]
    pages, log = autofix.autofix_book(raw)
    assert pages[0][0].endswith("అప్పుడు అందరూ భోజనం చేశారు.")
    assert "[^1-1]" in pages[0][0] and pages[0][-1] == "[^1-1]: ఇది కల్పితం."
    assert any(e["action"] == "footnote" for e in log.entries)


def _md():
    pages = [["ఆయన వచ్చాడు[^1-1] ఇంటికి.", "[^1-1]: ఇది కల్పితం."], ["రెండో పుట."]]
    return publish.assemble_with_pages(pages, "పుస్తకం", "రచయిత")


def test_exports_make_native_footnotes(tmp_path):
    md = _md()
    tex = publish.to_latex(md)
    assert r"వచ్చాడు\footnote{ఇది కల్పితం.} ఇంటికి." in tex and "[^" not in tex
    typ = publish.to_typst(md)
    assert "వచ్చాడు#footnote[ఇది కల్పితం.] ఇంటికి." in typ and "[^" not in typ
    txt = publish.to_text(md)
    assert "వచ్చాడు[1] ఇంటికి." in txt and "[1] ఇది కల్పితం." in txt
    p = tmp_path / "book.md"
    p.write_text(md, encoding="utf-8")
    docx = publish.to_docx(p, tmp_path / "book.docx")
    with zipfile.ZipFile(docx) as z:
        assert "ఇది కల్పితం." in z.read("word/footnotes.xml").decode("utf-8")
        assert "ఇది కల్పితం." not in z.read("word/document.xml").decode("utf-8")


def test_typst_pdf_compiles_with_a_footnote(tmp_path):
    import pytest
    typst = pytest.importorskip("typst")
    src = tmp_path / "b.typ"
    src.write_text(publish.to_typst(_md()), encoding="utf-8")
    out = tmp_path / "b.pdf"
    typst.compile(str(src), output=str(out), font_paths=[str(publish.FONTS)], root=str(tmp_path))
    import fitz
    text = "".join(pg.get_text() for pg in fitz.open(out))
    assert "కల్పితం" in text
