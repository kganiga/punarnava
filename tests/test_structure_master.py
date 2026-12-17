"""Book parts (cover, front matter, story, chapters), the DocBook master and Publish final copy."""
import json

from punarnava import docbook, finalcopy, publish, structure

COVER = "![](figures/p0001_page.png)"
BLURB = "పల్లె పరిసరాలలో బతుకు వనరులు లభ్యం కానప్పుడు కొండల మీద ఆధారపడటం సహజం."
PAGES = [
    [COVER],
    [BLURB],                                                     # untitled front matter
    ["## కొండపొలం", "పల్లెలో సంక్రాంతి సందడి మొదలైంది.[^3-1]", "[^3-1]: ఒక అడుగుజాడ."],
    ["ముసలాయన నవ్వాడు.", "ఏమి సేతురా లింగా\nఏమి సేతురా"],
    ["# 2", "రెండో అధ్యాయం మొదలు.", "![](figures/p0005_1.png)"],
    ["## ముగింపు", "కథ ముగిసింది."],
    ["# రచయిత గురించి", "రచయిత నెల్లూరు జిల్లాలో పుట్టారు."],
]


def test_guess_finds_cover_front_matter_story_chapters_and_end_matter():
    g = structure.guess(PAGES)
    assert g["cover"] == 1 and g["front"] == [2] and g["body_start"] == 3 and g["back_start"] == 7
    assert [c["title"] for c in g["chapters"]] == ["కొండపొలం", "2", "ముగింపు"]
    assert g["sure"]["body_start"] and not g["sure"]["front"]          # the untitled blurb is a guess


def test_named_front_matter_and_your_choice_win():
    pages = [["# ముందుమాట", "ఈ నవల గురించి."], ["కథ ఇక్కడ మొదలవుతుంది."], ["ఇంకా కథ."]]
    g = structure.guess(pages)
    assert g["front"] == [1] and g["body_start"] == 2
    r = structure.resolve(pages, {"body_start": 3, "chapter_pages": [3]})
    assert r["front"] == [1, 2] and r["body_start"] == 3 and r["confirmed"] is False


def test_pdf_gets_roman_front_matter_a_contents_and_chapters_in_it():
    st = structure.resolve(PAGES, None)
    md = publish.assemble_with_pages(structure.mark(PAGES, st), "కొండపొలం")
    tex = publish.to_latex(md)
    assert tex.index(r"\tableofcontents") < tex.index(r"\mainmatter") < tex.index("సంక్రాంతి")
    assert tex.index(BLURB[:10]) < tex.index(r"\mainmatter")                 # blurb in front matter
    assert r"\addcontentsline{toc}{chapter}{కొండపొలం}" in tex and r"\backmatter" in tex
    assert "<!--" not in publish.to_text(md)


def test_master_is_valid_docbook_and_gives_back_the_same_pages(tmp_path):
    st = structure.resolve(PAGES, None)
    path = docbook.write(tmp_path / "book.xml", PAGES, st, "కొండపొలం", "సన్నపురెడ్డి", COVER[4:-1])
    xml = path.read_text(encoding="utf-8")
    for tag in ("<preface>", "<chapter>", "<appendix>", "<footnote", "<literallayout", "<?page 3?>"):
        assert tag in xml
    assert docbook.validate(docbook.build(PAGES, st, "కొండపొలం")) == []
    back = docbook.read(path)
    assert back["pages"] == PAGES and back["title"] == "కొండపొలం" and back["author"] == "సన్నపురెడ్డి"
    assert back["structure"]["body_start"] == 3 and back["structure"]["back_start"] == 7


def test_final_copy_keeps_master_pictures_and_work_data_and_reopens(tmp_path):
    import fitz
    d = tmp_path / "book"
    (d / "clean").mkdir(parents=True)
    (d / "json").mkdir()
    (d / "images").mkdir()
    (d / "figures").mkdir()
    doc = fitz.open()
    for _ in PAGES:
        doc.new_page(width=200, height=300).insert_text((20, 40), "page")
    doc.save(str(d / "source.pdf"))
    for n, paras in enumerate(PAGES, 1):
        (d / "clean" / f"p{n:04d}.md").write_text("\n\n".join(paras) + "\n", encoding="utf-8")
        (d / "json" / f"p{n:04d}.json").write_text("{}", encoding="utf-8")
        (d / "images" / f"p{n:04d}.png").write_bytes(b"x" * 1000)
    (d / "figures" / "p0001_page.png").write_bytes(b"png")
    (d / "review.json").write_text('{"p3-1-0": "ok"}', encoding="utf-8")
    (d / "book.epub").write_bytes(b"e" * 500)
    (d / "my notes.txt").write_text("mine", encoding="utf-8")
    meta = {"title": "కొండపొలం"}
    (d / "book.json").write_text(json.dumps(meta), encoding="utf-8")
    assert "images" in finalcopy.plan(d)["remove"]
    finalcopy.finalize(d, PAGES, meta)
    names = {p.name for p in d.iterdir()}
    assert names == {"source.pdf", "book.xml", "figures", "book.json", "work.zip", "my notes.txt"}
    assert finalcopy.pages_from_master(d) == PAGES
    assert finalcopy.reopen(d) == len(PAGES)
    assert (d / "review.json").read_text(encoding="utf-8") == '{"p3-1-0": "ok"}'
    assert len(list((d / "images").glob("*.png"))) == len(PAGES) and not (d / "work.zip").exists()
    assert "final" not in json.loads((d / "book.json").read_text(encoding="utf-8"))
