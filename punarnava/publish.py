"""Stage 8: book text -> print PDF, EPUB, DOCX, Markdown and plain text.

Input is book.md: '# Heading' lines, blank-line-separated paragraphs, verse paragraphs keep
their internal line breaks, pictures are lines  ![](figures/p0010_1.png)  (figures.py).

Print PDF: LuaLaTeX (HarfBuzz shaping, bundled Mandali font, 6x9 in by default) when a TeX
install is found (data/TinyTeX from install.ps1, or lualatex on PATH); otherwise Typst, which
the app always has. EPUB and DOCX: pandoc (bundled by pypandoc_binary).
The glossary appendix (glossary.py) is added to every format.
"""
import re
import shutil
import subprocess
from pathlib import Path

import regex

from . import footnotes
from .figures import figure_path, is_figure_line

PKG = Path(__file__).resolve().parent.parent
FONTS = PKG / "fonts"
FONT_FILE = FONTS / "Mandali-Regular.ttf"
FONT_NAME = "Mandali"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # no console flash on Windows

# (width, height) for both engines; 6x9 in is the usual trade-paperback print size.
PAGE_SIZES = {"6x9": ("6in", "9in"), "a5": ("148mm", "210mm"), "a4": ("210mm", "297mm")}
DEFAULT_PAGE = "6x9"

EPUB_CSS = f"""@font-face {{ font-family: "{FONT_NAME}"; src: url("../fonts/{FONT_FILE.name}"); }}
body {{ font-family: "{FONT_NAME}", serif; line-height: 1.7; }}
p {{ text-indent: 1.5em; margin: 0 0 0.4em 0; text-align: justify; }}
.verse p {{ text-indent: 0; margin: 0.8em 2em; text-align: left; }}
h1, h2 {{ text-align: center; }}
figure, img {{ display: block; margin: 1em auto; max-width: 100%; text-align: center; }}
"""
GLOSSARY_TITLE = "పాత తెలుగు పదకోశం"

# Letters of other Indic scripts (Devanagari .. Malayalam, minus Telugu). In these books they are
# OCR misreadings of painted lettering (a cover title read as Kannada); the book font cannot draw
# them, so printed they become rows of empty boxes. Words containing them are left out of the
# exports (they stay in the text and in Review, flagged "other_script").
OTHER_INDIC = regex.compile(r"[\u0900-\u0bff\u0c80-\u0d7f]")
PAGE_PICTURE = regex.compile(r"^!\[[^\]]*\]\((figures/p\d+_page\.png)\)$")   # a whole page kept as a picture


def drop_other_scripts(pages: list[list[str]]) -> tuple[list[list[str]], list[str]]:
    """Remove words with letters of another Indic script. Returns (pages, removed words)."""
    removed: list[str] = []

    def fix(p: str) -> str:
        def one(m):
            removed.append(m.group())
            return ""
        out = regex.sub(r"\S*[\u0900-\u0bff\u0c80-\u0d7f]\S*", one, p)
        out = regex.sub(r"[ \t]{2,}", " ", out)
        return regex.sub(r"^(#{1,6})\s*$", "", out.strip())     # a heading left empty goes too
    out = [[q for q in (fix(p) for p in paras) if q] for paras in pages]
    return out, removed


def cover_page(pages: list[list[str]]) -> tuple[str, list[list[str]]]:
    """If the book starts with a picture page (a cover kept as an image), return its path and
    the pages without it, so every format can show it as the cover instead of a body page."""
    for i, paras in enumerate(pages):
        if not paras:
            continue
        m = PAGE_PICTURE.match(paras[0].strip()) if len(paras) == 1 else None
        if m:
            return m.group(1), pages[:i] + [[]] + pages[i + 1:]
        break
    return "", pages


# ---------- assemble ----------

def assemble(pages: list[list[str]], title: str, author: str = "", glossary_md: str = "",
             cover: str = "") -> str:
    """Paragraphs per page -> one markdown document with a YAML header."""
    meta = ["---", f'title: "{title}"']
    if author:
        meta.append(f'author: "{author}"')
    if cover:
        meta.append(f'cover-image: "{cover}"')      # pandoc: EPUB cover; LaTeX/Typst: first page
    meta += ["lang: te", "---", ""]
    body = []
    for paras in pages:
        for p in paras:
            p = regex.sub(r"\n\s*\n", "\n", p.strip())
            if not p:
                continue
            if "\n" in p and not p.startswith("#"):
                # verse: markdown hard line breaks (two trailing spaces -> use backslash)
                body.append("::: verse\n" + " \\\n".join(p.split("\n")) + "\n:::")
            else:
                body.append(p)
    if glossary_md:
        body.append(glossary_md.strip())
    return "\n".join(meta) + "\n\n".join(body) + "\n"


def _split_md(md: str) -> tuple[dict, list[str]]:
    meta = {}
    if md.startswith("---"):
        head, _, md = md[3:].partition("\n---")
        for line in head.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip().strip('"')
    blocks = [b.strip() for b in regex.split(r"\n\s*\n", md) if b.strip()]
    return meta, blocks


def _verse_lines(block: str) -> list[str]:
    return [l.rstrip(" \\") for l in block.splitlines()[1:-1]]


def _inline_plain(s: str) -> str:
    """Markdown emphasis used by the glossary (**word**, *note*) -> plain text."""
    return re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*", lambda m: m.group(1) or m.group(2), s)


def _with_notes(text: str, notes: dict, esc, wrap) -> str:
    """Body text with each [^id] replaced by wrap(escaped note) and the rest escaped by esc."""
    out, last = [], 0
    for m in footnotes.REF.finditer(text):
        out.append(esc(text[last:m.start()]))
        if m.group(1) in notes:
            out.append(wrap(esc(notes[m.group(1)])))
        last = m.end()
    out.append(esc(text[last:]))
    return "".join(out)


# ---------- plain text / markdown ----------

def to_text(md: str) -> str:
    meta, blocks = _split_md(md)
    out = [meta.get("title", "")] + ([meta["author"]] if meta.get("author") else []) + [""]
    in_glossary = False                  # **bold** / *italic* are markup only in the glossary
    numbers = {}                         # footnote id -> [n], in order of first mark
    for b in blocks:
        for m in footnotes.REF.finditer(b):
            numbers.setdefault(m.group(1), len(numbers) + 1)
    for b in blocks:
        if b.startswith("<!--"):
            continue
        if (d := footnotes.DEF.match(b)):
            out.append(f"    [{numbers.get(d.group(1), '*')}] {d.group(2).strip()}")
            continue
        b = footnotes.REF.sub(lambda m: f"[{numbers[m.group(1)]}]", b)
        if b == f"# {GLOSSARY_TITLE}":
            in_glossary = True
        if b.startswith("::: verse"):
            out.append("\n".join("    " + l for l in _verse_lines(b)))
        elif is_figure_line(b):
            out.append(f"[చిత్రం: {figure_path(b)}]")
        else:
            line = regex.sub(r"^#{1,6}\s+", "", b)
            out.append(_inline_plain(line) if in_glossary else line)
    return "\n\n".join(out).strip() + "\n"


# ---------- EPUB / DOCX (pandoc) ----------

def _pandoc() -> str:
    """System pandoc if installed, else the copy bundled by the pypandoc_binary wheel."""
    exe = shutil.which("pandoc")
    if exe:
        return exe
    try:
        import pypandoc
        return pypandoc.get_pandoc_path()
    except Exception:
        raise RuntimeError("pandoc not found: pip install pypandoc_binary (or install pandoc)") from None


def to_epub(md_path: Path, out: Path) -> Path:
    pandoc = _pandoc()
    css = out.with_suffix(".css")
    css.write_text(EPUB_CSS, encoding="utf-8")
    try:
        subprocess.run([
            pandoc, str(md_path), "-o", str(out), "--resource-path", str(md_path.parent),
            "--css", str(css), "--epub-embed-font", str(FONT_FILE),
            "--split-level=2", "--toc", "--toc-depth=2",   # a file per chapter (## too): readers stay fast
        ], check=True, creationflags=NO_WINDOW, cwd=str(md_path.parent))   # cover-image is relative
    finally:
        css.unlink(missing_ok=True)
    return out


def _docx_reference(path: Path) -> Path:
    """pandoc's default reference.docx with every style in Mandali (Telugu is a 'complex
    script' in Word, so the cs font must be set too)."""
    import zipfile
    raw = subprocess.run([_pandoc(), "--print-default-data-file", "reference.docx"],
                         capture_output=True, check=True, creationflags=NO_WINDOW).stdout
    tmp = path.with_suffix(".tmp.docx")
    tmp.write_bytes(raw)
    fonts = (f'<w:rFonts w:ascii="{FONT_NAME}" w:hAnsi="{FONT_NAME}" '
             f'w:eastAsia="{FONT_NAME}" w:cs="{FONT_NAME}"/>')
    with zipfile.ZipFile(tmp) as zin, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/styles.xml":
                xml = data.decode("utf-8")
                xml = re.sub(r"<w:rFonts [^>]*/>", fonts, xml)
                xml = xml.replace("<w:rPrDefault><w:rPr>", "<w:rPrDefault><w:rPr>" + fonts, 1) \
                    if fonts not in xml else xml
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    tmp.unlink()
    return path


def to_docx(md_path: Path, out: Path) -> Path:
    ref = _docx_reference(out.with_name("_reference.docx"))
    try:
        subprocess.run([_pandoc(), str(md_path), "-o", str(out), "--resource-path", str(md_path.parent),
                        "--reference-doc", str(ref)], check=True, creationflags=NO_WINDOW)
    finally:
        ref.unlink(missing_ok=True)
    return out


# ---------- glyph check ----------

def missing_glyphs(text: str, font_file: Path = FONT_FILE) -> dict[str, int]:
    """Characters of `text` the font has no glyph for: {char: count}. Joiners, spaces and
    control characters are not drawn, so they are not counted."""
    import fitz
    font = fitz.Font(fontfile=str(font_file))
    out: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        if ch.isspace() or cp in (0x200C, 0x200D, 0xFEFF) or cp < 32:
            continue
        if not font.has_glyph(cp):
            out[ch] = out.get(ch, 0) + 1
    return out


# ---------- PDF via LuaLaTeX ----------

def lualatex() -> str | None:
    """data/TinyTeX (installed by install.ps1) first, then lualatex on PATH."""
    for sub in ("bin/windows/lualatex.exe", "bin/win64/lualatex.exe", "bin/x86_64-linux/lualatex",
                "bin/universal-darwin/lualatex"):
        p = PKG / "data" / "TinyTeX" / sub
        if p.exists():
            return str(p)
    return shutil.which("lualatex")


_TEX_SPECIAL = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
                "#": r"\#", "^": r"\^{}", "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}"}


def _tex_escape(s: str) -> str:
    return "".join(_TEX_SPECIAL.get(c, c) for c in s)


# Book parts, marked by structure.mark: front matter in roman page numbers, the story from page 1
# after the table of contents, end matter. A chapter marked without a heading starts a new page.
MAIN = "<!-- mainmatter -->"
MAIN_TEX = "\\clearpage\\tableofcontents\n\\mainmatter\n\\pagestyle{plain}"
PART_TEX = {"<!-- frontmatter -->": "\\pagestyle{plain}", MAIN: MAIN_TEX,
            "<!-- chapter -->": "\\clearpage", "<!-- backmatter -->": "\\backmatter"}


def to_latex(md: str, page_size: str = DEFAULT_PAGE, glossary=None, page_numbers=None) -> str:
    """LaTeX source for LuaLaTeX. glossary: list of glossary.Entry (printed as an appendix).

    Each glossary occurrence's paragraph gets a \\label, so the appendix can cite *printed*
    page numbers: page_numbers maps label -> printed page (read from the .aux of a first run);
    until then the source page numbers are shown."""
    meta, blocks = _split_md(md)
    w, h = PAGE_SIZES.get(page_size, PAGE_SIZES[DEFAULT_PAGE])
    title, author = meta.get("title", ""), meta.get("author", "")
    cover = meta.get("cover-image", "")
    cover_tex = (r"\begin{titlepage}\centering\includegraphics[width=\textwidth,"
                 r"height=0.97\textheight,keepaspectratio]{" + cover + r"}\end{titlepage}" + "\n"
                 ) if cover else ""
    gl_blocks = set()
    if glossary:          # glossary text in md is replaced by the LaTeX version below
        md_start = next((i for i, b in enumerate(blocks) if b == f"# {GLOSSARY_TITLE}"), None)
        if md_start is not None:
            blocks = blocks[:md_start]
    labels_for_block = {}
    if glossary:
        for e in glossary:
            for pg, pi in e.places:
                labels_for_block.setdefault((pg, pi), f"gw-{pg}-{pi}")
    out = [rf"""\documentclass[11pt,openany]{{book}}
\usepackage[paperwidth={w},paperheight={h},inner=0.8in,outer=0.6in,top=0.75in,bottom=0.8in]{{geometry}}
\usepackage{{fontspec}}
\setmainfont{{{FONT_FILE.name}}}[Path={FONTS.as_posix()}/, Renderer=HarfBuzz, Script=Telugu, WordSpace={{1,1.6,0.6}}]
\usepackage{{graphicx}}
\tracinglostchars=2
% Telugu has no hyphenation patterns, so lines may only break at spaces: give the spaces room to
% stretch (WordSpace above, emergencystretch) so every line is justified and none runs into the
% margin, and one space after a full stop, as Telugu books are set.
\emergencystretch=3em
\tolerance=3000
\frenchspacing
\linespread{{1.3}}
\setlength{{\parindent}}{{1.5em}}
\title{{{_tex_escape(title)}}}
\author{{{_tex_escape(author)}}}
\date{{}}
\begin{{document}}
\frontmatter\let\cleardoublepage\clearpage
{cover_tex}\maketitle\thispagestyle{{empty}}
""" + ("" if MAIN in blocks else MAIN_TEX)]
    # '<!-- page N -->' markers (assemble_with_pages) give each paragraph's (page, paragraph),
    # so a glossary occurrence can be labelled where it is printed.
    notes = {d.group(1): d.group(2).strip() for b in blocks if (d := footnotes.DEF.match(b))}
    page, para = 0, 0
    for b in blocks:
        if b.startswith("<!-- page "):
            page, para = int(b[10:].split()[0]), 0
            continue
        if b in PART_TEX:                    # book parts (structure.mark)
            out.append(PART_TEX[b])
            continue
        if footnotes.DEF.match(b):
            continue          # printed as \footnote where its mark is
        label = labels_for_block.get((page, para), "")
        label = rf"\label{{{label}}}" if label else ""
        para += 1
        if b.startswith("::: verse"):
            verse = " \\\\\n".join(_tex_escape(l) for l in _verse_lines(b))
            out.append(label + "\\begin{verse}\n" + verse + "\n\\end{verse}")
        elif PAGE_PICTURE.match(b):          # a whole page kept as a picture: a page of its own
            out.append(r"\clearpage\thispagestyle{empty}\vspace*{\fill}\begin{center}\includegraphics["
                       r"width=\linewidth,height=0.95\textheight,keepaspectratio]{" + figure_path(b)
                       + r"}\end{center}\vspace*{\fill}\clearpage")
        elif is_figure_line(b):
            out.append(r"\begin{center}\includegraphics[width=\linewidth,height=0.55\textheight,"
                       r"keepaspectratio]{" + figure_path(b) + r"}\end{center}")
        elif m := regex.match(r"^(#{1,6})\s+(.*)$", b):
            cmd = {1: "chapter*", 2: "section*"}.get(len(m.group(1)), "subsection*")
            head = _tex_escape(footnotes.REF.sub('', m.group(2)))
            toc = rf"\addcontentsline{{toc}}{{chapter}}{{{head}}}" if len(m.group(1)) <= 2 else ""
            out.append(rf"\{cmd}{{{head}}}" + toc + label)
        else:
            out.append(label + _with_notes(b.replace("\n", " "), notes, _tex_escape,
                                           lambda n: r"\footnote{" + n + "}"))
    if glossary:
        out.append(rf"\chapter*{{{GLOSSARY_TITLE}}}")
        out.append(r"{\small\setlength{\parindent}{0pt}\setlength{\parskip}{0.5em}")
        for e in glossary:
            head = e.word if e.word == e.headword else f"{e.word} ({e.headword})"
            if page_numbers:
                pages = sorted({page_numbers[f"gw-{pg}-{pi}"] for pg, pi in e.places
                                if f"gw-{pg}-{pi}" in page_numbers}, key=lambda p: (len(p), p))
            else:
                pages = [str(p) for p in e.pages]
            out.append(rf"\textbf{{{_tex_escape(head)}}}: {_tex_escape(e.meaning)} "
                       rf"[{_tex_escape(e.source)}] --- పుట {', '.join(pages)}")
        out.append("}")
    out.append(r"\end{document}")
    return "\n\n".join(out) + "\n"


def _aux_pages(aux: Path) -> dict[str, str]:
    if not aux.exists():
        return {}
    pages = {}
    for m in re.finditer(r"\\newlabel\{(gw-\d+-\d+)\}\{\{[^}]*\}\{([^}]*)\}", aux.read_text(encoding="utf-8", errors="replace")):
        pages[m.group(1)] = m.group(2)
    return pages


def to_pdf_latex(md_path: Path, out: Path, page_size: str = DEFAULT_PAGE, glossary=None) -> dict:
    """Two LuaLaTeX runs: the first finds the printed page of every glossary occurrence, the
    second prints them. Returns {"pdf", "engine", "missing_glyphs"} (from the TeX log)."""
    exe = lualatex()
    if not exe:
        raise RuntimeError("LuaLaTeX not installed")
    md = md_path.read_text(encoding="utf-8")
    tex = out.with_suffix(".tex")
    tex.write_text(to_latex(md, page_size, glossary), encoding="utf-8")

    def run():
        r = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", tex.name],
                           cwd=str(out.parent), capture_output=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            log = out.with_suffix(".log")
            tail = log.read_text(encoding="utf-8", errors="replace")[-2000:] if log.exists() else r.stdout[-2000:]
            raise RuntimeError(f"LuaLaTeX failed:\n{tail}")
    run()
    if glossary:
        pages = _aux_pages(out.with_suffix(".aux"))
        tex.write_text(to_latex(md, page_size, glossary, pages), encoding="utf-8")
        run()
    if tex.with_suffix(".pdf") != out:
        shutil.move(str(tex.with_suffix(".pdf")), str(out))
    log = out.with_suffix(".log").read_text(encoding="utf-8", errors="replace")
    missing = sorted(set(re.findall(r"Missing character: There is no (.) ", log)))
    return {"pdf": out, "engine": "LuaLaTeX", "missing_glyphs": missing}


# ---------- PDF via Typst (fallback) ----------

TYPST_SPECIAL = regex.compile(r"([\\#*_`$<>@\[\]~=/\-+\"])")


def _typst_escape(s: str) -> str:
    return TYPST_SPECIAL.sub(r"\\\1", s)


def _typst_inline(s: str) -> str:
    parts = re.split(r"(\*\*.+?\*\*|\*.+?\*)", s)
    out = []
    for p in parts:
        if p.startswith("**") and p.endswith("**") and len(p) > 4:
            out.append("#strong[" + _typst_escape(p[2:-2]) + "]")
        elif p.startswith("*") and p.endswith("*") and len(p) > 2:
            out.append("#emph[" + _typst_escape(p[1:-1]) + "]")
        else:
            out.append(_typst_escape(p))
    return "".join(out)


def to_typst(md: str, page_size: str = DEFAULT_PAGE) -> str:
    meta, blocks = _split_md(md)
    title, author = meta.get("title", ""), meta.get("author", "")
    w, h = PAGE_SIZES.get(page_size, PAGE_SIZES[DEFAULT_PAGE])
    cover = meta.get("cover-image", "")
    cover_typ = (f'#page(numbering: none)[#align(center + horizon)[#image("{cover}", width: 100%, '
                 f'height: 100%, fit: "contain")]]\n') if cover else ""
    out = [f"""#set document(title: "{title}", author: "{author}")
#set page(width: {w}, height: {h}, margin: (inside: 2cm, outside: 1.5cm, y: 1.9cm),
  numbering: "1", number-align: center)
#set text(font: "{FONT_NAME}", size: 11pt, lang: "te")
#set par(justify: true, leading: 0.9em, first-line-indent: 1.5em, spacing: 0.9em)
#show heading: set align(center)
#show heading: set block(above: 1.6em, below: 1.2em)

{cover_typ}#align(center + horizon)[
  #text(size: 24pt)[{_typst_escape(title)}]
  #v(1em)
  #text(size: 14pt)[{_typst_escape(author)}]
]
#pagebreak()
"""]
    inline = _typst_escape               # **bold** / *italic* are markup only in the glossary
    notes = {d.group(1): d.group(2).strip() for b in blocks if (d := footnotes.DEF.match(b))}
    for b in blocks:
        if b.startswith("<!--") or footnotes.DEF.match(b):
            continue
        if b == f"# {GLOSSARY_TITLE}":
            inline = _typst_inline
        if b.startswith("::: verse"):
            body = " \\\n".join(_typst_escape(l) for l in _verse_lines(b))
            out.append(f"#block(inset: (x: 2em, y: 0.4em))[#set par(first-line-indent: 0em, justify: false)\n{body}]")
        elif PAGE_PICTURE.match(b):
            out.append(f'#page(numbering: none)[#align(center + horizon)[#image("{figure_path(b)}", '
                       f'width: 100%, height: 100%, fit: "contain")]]')
        elif is_figure_line(b):
            out.append(f'#align(center)[#image("{figure_path(b)}", width: 100%, height: 55%, fit: "contain")]')
        elif m := regex.match(r"^(#{1,6})\s+(.*)$", b):
            if m.group(2) == GLOSSARY_TITLE:
                out.append("#pagebreak()")
            out.append("=" * len(m.group(1)) + " " + inline(footnotes.REF.sub("", m.group(2))))
        else:
            out.append(_with_notes(b.replace("\n", " "), notes, inline,
                                   lambda n: "#footnote[" + n + "]"))
    return "\n\n".join(out) + "\n"


def to_pdf(md_path: Path, out: Path, page_size: str = DEFAULT_PAGE, glossary=None, engine: str = "") -> dict:
    """Print PDF with LuaLaTeX if installed (or engine="lualatex"), else Typst.

    Returns {"pdf", "engine", "missing_glyphs"}; missing glyphs are also checked against the
    font directly, whatever the engine."""
    md = md_path.read_text(encoding="utf-8")
    font_missing = sorted(missing_glyphs(to_text(md)))
    if engine != "typst" and (engine == "lualatex" or lualatex()):
        r = to_pdf_latex(md_path, out, page_size, glossary)
    else:
        import typst  # pip install typst  (bundles the compiler; no separate install)
        src = out.with_suffix(".typ")
        src.write_text(to_typst(md, page_size), encoding="utf-8")
        typst.compile(str(src), output=str(out), font_paths=[str(FONTS)], root=str(out.parent))
        r = {"pdf": out, "engine": "Typst", "missing_glyphs": []}
    r["missing_glyphs"] = sorted(set(r["missing_glyphs"]) | set(font_missing))
    return r


# ---------- everything ----------

def assemble_with_pages(pages: list[list[str]], title: str, author: str = "", glossary_md: str = "",
                        cover: str = "") -> str:
    """assemble() plus a '<!-- page N -->' comment before each page (invisible in every
    format; lets the LaTeX glossary map paragraphs back to book pages)."""
    tagged = [[f"<!-- page {n} -->", *paras] if paras else paras for n, paras in enumerate(pages, 1)]
    return assemble(tagged, title, author, glossary_md, cover)


def publish_all(book: Path, pages: list[list[str]], title: str, author: str = "",
                formats=("pdf", "epub", "docx", "md", "txt"), page_size: str = DEFAULT_PAGE,
                glossary: bool = True, dic=None, progress=None) -> dict:
    """Write book.md, book.txt, book.docx, book.epub and book.pdf into the book folder."""
    from . import glossary as gl
    report = progress or (lambda i, n, msg: None)
    pages, dropped = drop_other_scripts(pages)
    cover, pages = cover_page(pages)
    entries = []
    if glossary:
        old, modern = gl.load_sources(dic)
        entries = gl.build(pages, old, modern)
    gmd = gl.to_markdown(entries, "పుట సంఖ్యలు ఈ డిజిటల్ ప్రతిలోని పుటలు.") if entries else ""
    md = assemble_with_pages(pages, title, author, gmd, cover)
    md_path = book / "book.md"
    md_path.write_text(md, encoding="utf-8")
    result = {"md": md_path, "glossary_words": len(entries), "dropped_words": dropped, "cover": cover}
    steps = [f for f in formats if f != "md"]
    for i, f in enumerate(steps):
        report(i, len(steps), f"Making {f.upper()}...")
        if f == "txt":
            (book / "book.txt").write_text(to_text(md), encoding="utf-8")
            result["txt"] = book / "book.txt"
        elif f == "epub":
            result["epub"] = to_epub(md_path, book / "book.epub")
        elif f == "docx":
            result["docx"] = to_docx(md_path, book / "book.docx")
        elif f == "pdf":
            r = to_pdf(md_path, book / "book.pdf", page_size, entries)
            result.update(pdf=r["pdf"], pdf_engine=r["engine"], missing_glyphs=r["missing_glyphs"])
    report(len(steps), len(steps), "Done")
    return result
