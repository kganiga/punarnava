"""Stage 8: book text -> EPUB (pandoc) and print PDF (Typst).

Input is book.md: '# Heading' lines, blank-line-separated paragraphs,
verse paragraphs keep their internal line breaks.
"""
import shutil
import subprocess
from pathlib import Path

import regex

PKG = Path(__file__).resolve().parent.parent
FONTS = PKG / "fonts"
FONT_FILE = FONTS / "Mandali-Regular.ttf"
FONT_NAME = "Mandali"

EPUB_CSS = f"""@font-face {{ font-family: "{FONT_NAME}"; src: url("../fonts/{FONT_FILE.name}"); }}
body {{ font-family: "{FONT_NAME}", serif; line-height: 1.7; }}
p {{ text-indent: 1.5em; margin: 0 0 0.4em 0; text-align: justify; }}
.verse p {{ text-indent: 0; margin: 0.8em 2em; text-align: left; }}
h1, h2 {{ text-align: center; }}
"""


# ---------- assemble ----------

def assemble(pages: list[list[str]], title: str, author: str = "") -> str:
    """Paragraphs per page -> one markdown document with a YAML header."""
    meta = ["---", f'title: "{title}"']
    if author:
        meta.append(f'author: "{author}"')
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


# ---------- EPUB ----------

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
    subprocess.run([
        pandoc, str(md_path), "-o", str(out),
        "--css", str(css),
        "--epub-embed-font", str(FONT_FILE),
        "--split-level=1", "--toc",
    ], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console flash on Windows
    css.unlink()
    return out


# ---------- PDF via Typst ----------

TYPST_SPECIAL = regex.compile(r"([\\#*_`$<>@\[\]~=/\-+])")


def _typst_escape(s: str) -> str:
    return TYPST_SPECIAL.sub(r"\\\1", s)


def to_typst(md: str, page_size: str = "a5") -> str:
    meta, blocks = _split_md(md)
    title, author = meta.get("title", ""), meta.get("author", "")
    out = [f"""#set document(title: "{title}", author: "{author}")
#set page(paper: "{page_size}", margin: (inside: 2cm, outside: 1.6cm, y: 2cm),
  numbering: "1", number-align: center)
#set text(font: "{FONT_NAME}", size: 12pt, lang: "te")
#set par(justify: true, leading: 0.9em, first-line-indent: 1.5em, spacing: 0.9em)
#show heading: set align(center)
#show heading: set block(above: 1.6em, below: 1.2em)

#align(center + horizon)[
  #text(size: 26pt)[{_typst_escape(title)}]
  #v(1em)
  #text(size: 15pt)[{_typst_escape(author)}]
]
#pagebreak()
"""]
    for b in blocks:
        if b.startswith("::: verse"):
            lines = [l.rstrip(" \\") for l in b.splitlines()[1:-1]]
            body = " \\\n".join(_typst_escape(l) for l in lines)
            out.append(f"#block(inset: (x: 2em, y: 0.4em))[#set par(first-line-indent: 0em, justify: false)\n{body}]")
        elif m := regex.match(r"^(#{1,6})\s+(.*)$", b):
            out.append("=" * len(m.group(1)) + " " + _typst_escape(m.group(2)))
        else:
            out.append(_typst_escape(b.replace("\n", " ")))
    return "\n\n".join(out) + "\n"


def to_pdf(md_path: Path, out: Path, page_size: str = "a5") -> Path:
    import typst  # pip install typst  (bundles the compiler; no separate install)
    src = out.with_suffix(".typ")
    src.write_text(to_typst(md_path.read_text(encoding="utf-8"), page_size), encoding="utf-8")
    typst.compile(str(src), output=str(out), font_paths=[str(FONTS)])
    return out
