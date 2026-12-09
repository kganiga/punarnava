"""Guess a book's title and author, best source first. The user always gets to edit them.

1. PDF metadata (Title / Author), unless it is scanner or converter boilerplate.
2. The file name: "కాళికాలయం -మధుబాబు.pdf" -> title కాళికాలయం, author మధుబాబు.
3. The title page, once OCR has read it: the biggest title-like block on the first pages.

Reading the title page is never done just for this: OCR costs minutes per page on a CPU,
so (3) only uses pages the normal OCR run has already produced.
"""
import json
import unicodedata
from pathlib import Path

import regex

from .telugu import telugu_ratio

# PDF metadata values that say nothing about the book.
_JUNK = regex.compile(
    r"^(untitled|unknown|document\d*|scan\w*|img[\s_-]*\d*|image\d*|microsoft word.*|"
    r"\w+\.(docx?|pdf|tiff?|jpe?g|png)|adobe.*|acrobat.*|pdf.*|camscanner.*|abbyy.*|"
    r"administrator|admin|user|owner|hp\b.*|canon.*|epson.*|xerox.*|ricoh.*|book\d*|\d+)$",
    regex.I)
# Download / copy noise at the end of file names.
_NOISE = regex.compile(
    r"(\s*[\(\[]\s*\d{1,3}\s*[\)\]]|[\s_-]*(copy|compressed|ocr|scan(ned)?|final|new|telugu|"
    r"pdf|ebook|e-book|optimized|reduced|www\.\S+|\d{3,})\s*)+$", regex.I)
_SEPARATORS = [r"\s+-\s*|\s*-\s+", r"\s*–\s*|\s*—\s*", r"\s+by\s+", r"_+", r"\s*-\s*"]


def _clean(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").replace("\x00", "")
    s = regex.sub(r"[\s_]+", " ", s).strip(" .-_–—,;:")
    return s


def _meaningful(s: str) -> bool:
    s = _clean(s)
    return len(s) >= 2 and not _JUNK.match(s) and regex.search(r"\p{L}", s) is not None


def from_pdf_metadata(pdf: Path) -> dict:
    try:
        import fitz
        meta = fitz.open(str(pdf)).metadata or {}
    except Exception:
        return {}
    out = {}
    if _meaningful(meta.get("title", "")):
        out["title"] = _clean(meta["title"])
    if _meaningful(meta.get("author", "")):
        out["author"] = _clean(meta["author"])
    return out


def from_filename(name: str) -> dict:
    stem = unicodedata.normalize("NFC", Path(name).stem)
    for _ in range(3):
        stem = _NOISE.sub("", stem).strip(" .-_")
    if not _clean(stem):
        return {}
    for sep in _SEPARATORS:
        parts = [_clean(p) for p in regex.split(sep, stem) if _clean(p)]
        if len(parts) == 2:
            return {"title": parts[0], "author": parts[1]}
        if len(parts) > 2 and sep != _SEPARATORS[-1]:
            return {"title": " - ".join(parts[:-1]), "author": parts[-1]}
    return {"title": _clean(stem)}


TITLE_LABELS = {"Title", "Chapter-title", "Section-title"}
SKIP_LABELS = {"Header", "Footer", "Page-number", "Folio", "Image", "Advertisement"}


def from_title_page(book_dir: Path, pages: int = 3) -> dict:
    """Title and author from the first OCR'd pages: the largest title-like line is the title,
    a short line right after it (not a heading) is a likely author."""
    for n in range(1, pages + 1):
        f = book_dir / "json" / f"p{n:04d}.json"
        if not f.exists():
            continue
        try:
            blocks = json.loads(f.read_text(encoding="utf-8")).get("blocks", [])
        except (json.JSONDecodeError, OSError):
            continue
        blocks = [b for b in blocks if _clean(b.get("text", "")) and b.get("label") not in SKIP_LABELS
                  and b.get("bbox_xyxy") and telugu_ratio(b["text"]) > 0.6]
        if not blocks:
            continue

        def height(b):
            x0, y0, x1, y1 = b["bbox_xyxy"]
            lines = max(1, _clean(b["text"]).count("\n") + 1)
            return (y1 - y0) / lines

        short = [b for b in blocks if len(_clean(b["text"])) <= 60 and "\n" not in b["text"].strip()]
        titled = [b for b in short if b.get("label") in TITLE_LABELS] or short
        if not titled:
            continue
        title_b = max(titled, key=height)
        out = {"title": _clean(title_b["text"].strip("#* "))}
        after = sorted((b for b in short if b is not title_b and b["bbox_xyxy"][1] > title_b["bbox_xyxy"][1]),
                       key=lambda b: b["bbox_xyxy"][1])
        if after and len(_clean(after[0]["text"])) <= 40:
            out["author"] = _clean(after[0]["text"].strip("#* "))
        out["page"] = n
        return out
    return {}


def suggest(pdf: Path, book_dir: Path | None = None, original_name: str = "") -> dict:
    """{'title', 'author', 'title_from', 'author_from', 'options': [...]} — every source's guess
    is listed in `options` so the UI can offer the alternatives."""
    sources = [("pdf", from_pdf_metadata(pdf)), ("filename", from_filename(original_name or pdf.name))]
    if book_dir:
        sources.append(("title page", from_title_page(book_dir)))
    out = {"title": "", "author": "", "title_from": "", "author_from": "", "options": []}
    for src, guess in sources:
        if not guess:
            continue
        out["options"].append({"from": src, "title": guess.get("title", ""), "author": guess.get("author", "")})
        for k in ("title", "author"):
            if guess.get(k) and not out[k]:
                out[k], out[k + "_from"] = guess[k], src
    return out
