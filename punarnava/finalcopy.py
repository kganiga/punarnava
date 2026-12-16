"""Publish final copy: keep a finished book small.

Kept:    source.pdf (the original), book.xml (DocBook master, every format is made from it),
         figures/ (its pictures), book.json (title, parts), work.zip (OCR data and review
         history, ~5 MB, so a mistake found later can still be fixed without reading the book again)
Removed: page scans (made again from source.pdf), OCR json/text, cleaned text, old backups, live
         preview, LaTeX scratch files and the made formats (made again from book.xml on demand).
Files the app did not make (a PDF you renamed, notes you put there) are never touched.

reopen() unpacks work.zip and renders the page scans again, so Review and Read & compare work
as before.
"""
import json
import shutil
import zipfile
from pathlib import Path

from . import docbook, structure

WORK_DIRS = ("json", "text", "clean", "proofread")
WORK_FILES = ("flags.json", "review.json", "autofix_log.json", "pages.json", "timing.json",
              "publish.json", "reread.json", ".interim", ".approved")
SCRATCH_DIRS = ("images", "previous", "live")
MADE = ("book.md", "book.txt", "book.docx", "book.epub", "book.pdf", "book.tex", "book.aux", "book.log",
        "book.toc", "book.out", "book.typ")


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


def plan(d: Path) -> dict:
    """What finalize() would remove and keep, with sizes in bytes (for the confirm dialog)."""
    gone = [d / n for n in (*WORK_DIRS, *SCRATCH_DIRS, *WORK_FILES, *MADE) if (d / n).exists()]
    kept = [d / n for n in ("source.pdf", "figures", "book.json") if (d / n).exists()]
    return {"remove": {p.name: _size(p) for p in gone}, "keep": {p.name: _size(p) for p in kept},
            "before": _size(d)}


def finalize(d: Path, pages: list[list[str]], meta: dict, cover: str = "") -> dict:
    """Write book.xml and work.zip, check both, then remove what can be made again."""
    st = structure.resolve(pages, meta.get("structure"))
    if not cover and st.get("cover"):
        first = pages[st["cover"] - 1][0] if pages[st["cover"] - 1] else ""
        cover = (structure.PICTURE.match(first) and first[first.index("(") + 1:-1]) or ""
    xml = docbook.write(d / "book.xml", pages, st, meta.get("title", ""), meta.get("author", ""), cover)
    back = docbook.read(xml)
    if [p for p in back["pages"]] != [p for p in pages][:len(back["pages"])] or \
            any(pages[len(back["pages"]):]):
        raise RuntimeError("book.xml does not give back the same text; nothing was removed.")
    work = d / "work.zip"
    tmp = work.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in WORK_DIRS:
            for f in sorted((d / n).rglob("*")) if (d / n).is_dir() else []:
                if f.is_file():
                    z.write(f, f.relative_to(d).as_posix())
        for n in WORK_FILES:
            if (d / n).is_file():
                z.write(d / n, n)
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise RuntimeError("work.zip did not check out; nothing was removed.")
    tmp.replace(work)
    before = _size(d)
    for n in (*WORK_DIRS, *SCRATCH_DIRS):
        if (d / n).is_dir():
            shutil.rmtree(d / n)
    for n in (*WORK_FILES, *MADE):
        (d / n).unlink(missing_ok=True)
    meta = {**meta, "final": True, "structure": {**(meta.get("structure") or {}), "confirmed": True}}
    (d / "book.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"before": before, "after": _size(d), "xml": str(xml), "work": str(work)}


def pages_from_master(d: Path) -> list[list[str]]:
    return docbook.read(d / "book.xml")["pages"] if (d / "book.xml").exists() else []


def reopen(d: Path, report=lambda i, n, msg: None) -> int:
    """Unpack work.zip and render the page scans again. Returns the number of scans made."""
    work = d / "work.zip"
    if not work.exists():
        raise RuntimeError("This book has no work.zip to reopen.")
    with zipfile.ZipFile(work) as z:
        for name in z.namelist():
            target = (d / name).resolve()
            if d.resolve() not in target.parents:
                raise RuntimeError(f"work.zip holds an unexpected path: {name}")
        z.extractall(d)
    n = render_scans(d, report)
    work.unlink()
    meta_path = d / "book.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta.pop("final", None)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return n


def render_scans(d: Path, report=lambda i, n, msg: None) -> int:
    """images/pNNNN.png for every page read, as reading made them (same split, same deskew)."""
    import fitz
    from . import ocr, preprocess, spread
    plan_ = ocr.page_plan(d / "source.pdf", d)
    timing = {t["page"]: t for t in json.loads((d / "timing.json").read_text(encoding="utf-8"))} \
        if (d / "timing.json").exists() else {}
    done = sorted(int(f.stem[1:]) for f in (d / "json").glob("p[0-9][0-9][0-9][0-9].json"))
    (d / "images").mkdir(exist_ok=True)
    made, cache = 0, {}
    with fitz.open(str(d / "source.pdf")) as doc:
        for k, n in enumerate(done, 1):
            if n > len(plan_) or (d / "images" / f"p{n:04d}.png").exists():
                continue
            idx, part = plan_[n - 1]
            if part:
                if idx not in cache:
                    cache = {idx: spread.split(ocr._page_image(doc, idx))}
                raw = cache[idx][0 if part == "L" else 1]
            else:
                raw = ocr._page_image(doc, idx)
            cleaned = "deskew" in (timing.get(n) or {"deskew": 0})    # reading cleaned it (the default)
            img = preprocess.clean(raw)[0] if cleaned else raw
            ocr._write_image(d / "images" / f"p{n:04d}.png", img)
            made += 1
            report(k, len(done), f"Page scan {n}")
    return made
