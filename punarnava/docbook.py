"""The book's master copy: one DocBook 5.1 XML file (book.xml), checked against the official
DocBook schema (punarnava/schemas/docbook.rng, OASIS). Every other format (PDF, EPUB, Word,
Markdown, text) is made again from it, so a finished book only needs the original PDF, this file
and its pictures. Pandoc also reads DocBook, and InDesign imports it as XML.

Layout:
  <book xml:lang="te"> <info> title, author, cover </info>
    <preface>   front matter (ముందుమాట, అంకితం, an untitled blurb...)
    <chapter>   the story; each chapter heading starts one (a story without headings is one chapter)
    <appendix>  end matter
Inside: <para>, <literallayout> for verse (line breaks kept), <bridgehead> for lesser headings,
<mediaobject> for pictures (role="page" for a page kept as a picture), <footnote> where its mark
was, and <?page N?> before each book page's text, so page numbers survive the round trip.
read() gives back the same paragraphs per page and the parts, which is what the exporters use.
"""
from pathlib import Path

import regex
from lxml import etree

from . import footnotes, structure
from .figures import figure_path, is_figure_line

NS = "http://docbook.org/ns/docbook"
XML = "http://www.w3.org/XML/1998/namespace"
SCHEMA = Path(__file__).resolve().parent / "schemas" / "docbook.rng"
D = "{%s}" % NS


def _el(parent, tag, text=None, **attrs):
    e = etree.SubElement(parent, D + tag, attrs)
    if text is not None:
        e.text = text
    return e


def _image(parent, path: str, role: str = ""):
    m = _el(parent, "mediaobject", **({"role": role} if role else {}))
    io = _el(m, "imageobject")
    _el(io, "imagedata", fileref=path)


def _para_with_notes(parent, text: str, notes: dict):
    """A paragraph whose [^id] marks become <footnote> elements."""
    p = _el(parent, "para")
    last = None
    pos = 0
    for m in footnotes.REF.finditer(text):
        chunk = text[pos:m.start()]
        if last is None:
            p.text = (p.text or "") + chunk
        else:
            last.tail = (last.tail or "") + chunk
        fn = _el(p, "footnote", **{"{%s}id" % XML: "fn-" + m.group(1)})
        _el(fn, "para", notes.get(m.group(1), ""))
        last = fn
        pos = m.end()
    rest = text[pos:]
    if last is None:
        p.text = (p.text or "") + rest
    else:
        last.tail = (last.tail or "") + rest
    return p


def build(pages: list[list[str]], st: dict, title: str, author: str = "", cover: str = "") -> etree._Element:
    """DocBook tree from paragraphs per page (index = page - 1) and the parts (structure.resolve)."""
    root = etree.Element(D + "book", nsmap={None: NS}, version="5.1")
    root.set("{%s}lang" % XML, "te")
    info = _el(root, "info")
    _el(info, "title", title or "")
    if author:
        a = _el(info, "author")
        _el(a, "personname", author)
    if cover:
        c = _el(info, "cover")
        _image(c, cover, "cover")
    body = st.get("body_start") or 1
    back = st.get("back_start")
    starts = {(c["page"], c["para"]) for c in st.get("chapters", []) if not c.get("added")}
    added = {c["page"] for c in st.get("chapters", []) if c.get("added")}
    notes = {}
    for paras in pages:
        for p in paras:
            if (d := footnotes.DEF.match(p.strip())):
                notes[d.group(1)] = d.group(2).strip()
    div = None

    def open_div(tag, head=""):
        nonlocal div
        div = _el(root, tag)
        _el(div, "title", head)
        return div

    for n, paras in enumerate(pages, 1):
        if n == st.get("cover") and cover:
            continue
        kind = "appendix" if back and n >= back else "chapter" if n >= body else "preface"
        if div is None or kind != etree.QName(div).localname:
            open_div(kind)
        elif kind == "chapter" and n in added:
            open_div("chapter")
        page_mark = etree.ProcessingInstruction("page", str(n))
        div.append(page_mark)
        for i, p in enumerate(paras):
            t = p.strip()
            if not t or footnotes.DEF.match(t) or t.startswith("<!--"):
                continue
            h = structure.HEADING.match(t)
            if h:
                head = h.group(2).strip()
                level = len(h.group(1))
                new_div = (kind == "chapter" and (n, i) in starts) or (kind != "chapter" and level <= 2)
                if new_div:
                    # the first heading of a division just names it, if nothing came before it
                    if all(isinstance(x, etree._ProcessingInstruction) or x.tag == D + "title" for x in div) \
                            and not div.find(D + "title").text:
                        div.find(D + "title").text = head
                        div.find(D + "title").set("role", "h%d" % level)
                    else:
                        open_div(etree.QName(div).localname, head).find(D + "title").set("role", "h%d" % level)
                        div.append(etree.ProcessingInstruction("page", str(n)))
                else:
                    _el(div, "bridgehead", head, renderas="sect%d" % min(5, max(1, level - 1)))
                continue
            if structure.PICTURE.match(t):
                _image(div, figure_path(t), "page")
            elif is_figure_line(t):
                _image(div, figure_path(t))
            elif "\n" in t and not t.startswith("|"):
                _el(div, "literallayout", t, **{"class": "normal"})
            elif t.startswith("|"):
                _el(div, "literallayout", t, **{"class": "monospaced", "role": "table"})
            else:
                _para_with_notes(div, t, notes)
    return root


def validate(root) -> list[str]:
    """Problems against the DocBook 5.1 schema; empty when valid."""
    rng = etree.RelaxNG(etree.parse(str(SCHEMA)))
    if rng.validate(root):
        return []
    return [f"line {e.line}: {e.message}" for e in rng.error_log]


def write(path: Path, pages, st, title, author="", cover="") -> Path:
    root = build(pages, st, title, author, cover)
    bad = validate(root)
    if bad:
        raise ValueError("book.xml is not valid DocBook: " + "; ".join(bad[:3]))
    tmp = path.with_suffix(".tmp")
    etree.ElementTree(root).write(str(tmp), encoding="utf-8", xml_declaration=True, pretty_print=True)
    tmp.replace(path)
    return path


def _text_with_notes(p, defs: list) -> str:
    out = [p.text or ""]
    for c in p:
        if c.tag == D + "footnote":
            fid = (c.get("{%s}id" % XML) or "fn-0-0")[3:]
            out.append(f"[^{fid}]")
            defs.append(f"[^{fid}]: " + "".join(c.itertext()).strip())
        else:
            out.append("".join(c.itertext()))
        out.append(c.tail or "")
    return "".join(out)


def read(path: Path) -> dict:
    """{"title", "author", "cover", "pages": paragraphs per page, "structure": {...}} from book.xml."""
    root = etree.parse(str(path)).getroot()
    info = root.find(D + "info")
    title = "".join(info.find(D + "title").itertext()) if info is not None and info.find(D + "title") is not None else ""
    pn = root.find(f"{D}info/{D}author/{D}personname")
    author = "".join(pn.itertext()) if pn is not None else ""
    cimg = root.find(f"{D}info/{D}cover//{D}imagedata")
    cover = cimg.get("fileref") if cimg is not None else ""
    pages: dict[int, list[str]] = {}
    defs: dict[int, list[str]] = {}
    body_start = back_start = None
    chapter_pages, cover_page = [], None
    page = 0
    for div in root:
        if not isinstance(div.tag, str) or div.tag == D + "info":
            continue
        kind = etree.QName(div).localname
        head = div.find(D + "title")
        head_text = "".join(head.itertext()) if head is not None else ""
        level = int((head.get("role") or "h1")[1:]) if head is not None and (head.get("role") or "").startswith("h") else 1
        first = True
        for c in div:
            if isinstance(c, etree._ProcessingInstruction) and c.target == "page":
                page = int(c.text)
                pages.setdefault(page, [])
                if first:
                    if kind == "chapter" and body_start is None:
                        body_start = page
                    if kind == "appendix" and back_start is None:
                        back_start = page
                    if head_text:
                        pages[page].append("#" * level + " " + head_text)
                    elif kind == "chapter" and page != body_start:
                        chapter_pages.append(page)
                    first = False
                continue
            if not isinstance(c.tag, str) or c.tag == D + "title":
                continue
            tag = etree.QName(c).localname
            if tag == "para":
                pages[page].append(_text_with_notes(c, defs.setdefault(page, [])))
            elif tag == "literallayout":
                pages[page].append(c.text or "")
            elif tag == "bridgehead":
                lv = int((c.get("renderas") or "sect1")[4:]) + 1
                pages[page].append("#" * lv + " " + (c.text or ""))
            elif tag == "mediaobject":
                img = c.find(f".//{D}imagedata")
                pages[page].append(f"![]({img.get('fileref')})")
    if cover:
        cover_page = 1 if 1 not in pages else None
    last = max(pages) if pages else 0
    out = [pages.get(n, []) + defs.get(n, []) for n in range(1, last + 1)]
    if cover and cover_page:
        out[0] = [f"![]({cover})"]
    return {"title": title, "author": author, "cover": cover, "pages": out,
            "structure": {"body_start": body_start, "back_start": back_start or 0,
                          "chapter_pages": chapter_pages, "confirmed": True}}
