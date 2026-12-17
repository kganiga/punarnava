"""Stages 1-3: PDF -> page images -> IndicOCR -> per-page JSON + Markdown.

IndicOCR (bodhan-ai/indic-ocr) runs through punarnava/indicocr.py: the official pipeline code
with GGUF models on llama.cpp (installed by scripts/setup_indicocr.py, no login needed).

Output per page in the book folder:
  images/p0001.png   the image that was OCR'd (the review UI crops from this)
  json/p0001.json    IndicOCR's full output: blocks with order, type, bbox_xyxy, conf, text
  text/p0001.md      Markdown we build from the blocks (input to `punarnava autofix`)
"""
import json
import sys
import time
from pathlib import Path

from .imageio import imread, imwrite

REPO_ID = "bodhan-ai/indic-ocr"

# Block types that never belong in the book body. IndicOCR already returns "" text
# for most of these; we skip them explicitly so a model change can't leak them in.
SKIP_TYPES = {"PageHeader", "PageNumber", "PageFooter", "Header", "Footer"}
SKIP_LABELS = {"Header", "Footer", "Folio", "Page-number", "Advertisement",
               "Image", "Chart", "Diagram", "Flag"}
HEADING_LABELS = {"Title": "#", "Chapter-title": "#", "Section-title": "##",
                  "Sub-section-title": "###", "Sub-sub-section-title": "###"}


class DemoParser:
    """Stand-in for IndicOCR (set PUNARNAVA_DEMO_OCR=<folder of p0001.md...>).

    Returns the folder's text as IndicOCR-shaped blocks with rough page positions,
    so the whole app can be tried before the real model is installed.
    """
    def __init__(self, folder: str):
        self.folder = Path(folder)

    def parse(self, image_path: str) -> dict:
        import cv2
        import numpy as np
        img = imread(image_path, cv2.IMREAD_GRAYSCALE)
        h, w = img.shape[:2]
        ink = np.where((img < 128).sum(axis=1) > 2)[0]          # rows that contain text
        top, bottom = (int(ink[0]), int(ink[-1])) if len(ink) else (0, h)
        name = Path(image_path).stem
        f = self.folder / f"{name}.md"
        paras = [p.strip() for p in (f.read_text(encoding="utf-8") if f.exists() else "").split("\n\n") if p.strip()]
        weights = [max(1, len(p)) for p in paras]
        total, y, blocks = sum(weights) or 1, top, []
        usable = bottom - top
        for i, (p, wt) in enumerate(zip(paras, weights)):
            bh = int(usable * wt / total)
            label = "Chapter-title" if p.startswith("#") else "Paragraph"
            blocks.append({"order": i, "label": label, "type": "Title" if label != "Paragraph" else "Text",
                           "bbox_xyxy": [int(w * 0.08), y, int(w * 0.92), y + bh], "conf": 0.9,
                           "text": p.lstrip("# ").strip()})
            y += bh
        time.sleep(float(__import__('os').environ.get('PUNARNAVA_DEMO_DELAY', '0.4')))
        return {"image": image_path, "width": w, "height": h, "blocks": blocks}


def load_model():
    import os
    if os.environ.get("PUNARNAVA_DEMO_OCR"):
        return DemoParser(os.environ["PUNARNAVA_DEMO_OCR"])
    from . import indicocr                # CPU-friendly GGUF build, or the original if cached
    return indicocr.load()


HEADER_BAND = (0.16, 0.85)    # running headers/footers sit above/below these page fractions


def is_running_header(b: dict, page: dict) -> bool:
    """A 'Folio' block that is really a running header or footer: one line, in the top or
    bottom band of the page. IndicDocLayout also labels imprint text on title/copyright pages
    'Folio' (e.g. 'ప్రథమ ముద్రణ : నవంబర్ 2000' at 22% of the page height); that must be kept."""
    h = page.get("height") or 0
    if not h:
        return True                         # no geometry: old behaviour, drop
    if "\n" in (b.get("text") or "").strip():
        return False                        # several lines: imprint text, not a header
    y0, y1 = b["bbox_xyxy"][1], b["bbox_xyxy"][3]
    mid = (y0 + y1) / 2 / h
    return mid < HEADER_BAND[0] or mid > HEADER_BAND[1]


def blocks_to_markdown(page: dict) -> str:
    """Reading-ordered Markdown from IndicOCR blocks; headings from layout labels."""
    from .figures import figure_line
    out = []
    for b in sorted(page.get("blocks", []), key=lambda b: b.get("order", 0)):
        if b.get("figure"):                     # cropped picture (figures.py): keep its place
            out.append(figure_line(b["figure"]))
            continue
        text = (b.get("text") or "").strip()
        if not text:
            continue
        if b.get("label") == "Folio" and not is_running_header(b, page):
            pass       # imprint lines the layout model calls "Folio" (ప్రథమ ముద్రణ, వెల...): keep
        elif b.get("type") in SKIP_TYPES or b.get("label") in SKIP_LABELS:
            continue
        if b.get("label") == "Footnote":        # footnotes.py links it to its mark in the body
            out.append("[^]: " + " ".join(l.strip() for l in text.split("\n") if l.strip()))
            continue
        prefix = HEADING_LABELS.get(b.get("label"))
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        if prefix and (len(lines) == 1 or (len(lines) <= 3 and len(text) <= 80)):
            # a short title set on 2-3 lines (కాళికాలయం / (మొదటి భాగం)) is still one heading
            out.append(f"{prefix} {' '.join(lines).lstrip('# ')}")
        else:
            out.append(text)
    return "\n\n".join(out) + "\n"


def _parse_pages(spec: str, total: int) -> list[int]:
    if not spec:
        return list(range(total))
    pages = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            pages.extend(range(int(a) - 1, min(int(b), total)))
        else:
            pages.append(int(part) - 1)
    return [p for p in pages if 0 <= p < total]


MAX_SIDE = 4200   # px; enough for OCR, keeps memory and cleanup time sane
DPI = 350         # render resolution for PDF pages


def _page_image(doc, idx: int, dpi: int = DPI, native: bool = True):
    """Page as a BGR image, rendered by PyMuPDF at `dpi` (capped at MAX_SIDE).

    native=True: a scanned page that is one embedded image at least `dpi` is used at its own
    resolution instead (rendering it would only resample the scan)."""
    import cv2
    import numpy as np
    page = doc[idx]
    imgs = page.get_images(full=True)
    if native and len(imgs) == 1:
        try:
            info = doc.extract_image(imgs[0][0])
            arr = cv2.imdecode(np.frombuffer(info["image"], np.uint8), cv2.IMREAD_COLOR)
            if arr is not None and min(arr.shape[:2]) >= 800:
                h, w = arr.shape[:2]
                if max(h, w) > MAX_SIDE:
                    k = MAX_SIDE / max(h, w)
                    arr = cv2.resize(arr, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
                return arr
        except Exception:
            pass                      # fall back to rendering
    zoom = dpi / 72
    longest = max(page.rect.width, page.rect.height) * zoom
    if longest > MAX_SIDE:
        zoom *= MAX_SIDE / longest
    import fitz
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR if pix.n == 3 else cv2.COLOR_RGBA2BGR)


def _render(doc, idx: int, dpi: int, clean: bool):
    from . import preprocess
    img = _page_image(doc, idx, dpi)
    return preprocess.clean(img)[0] if clean else img


def _write_atomic(path: Path, text: str):
    import os
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _write_image(path: Path, img):
    """Atomic write, so a reader (the live monitor) never sees a half-written PNG."""
    import os
    import cv2
    tmp = path.with_name(path.stem + ".tmp.png")
    if not imwrite(tmp, img):
        raise OSError(f"could not write {tmp}")
    os.replace(tmp, path)


def page_plan(pdf: Path, book: Path | None = None) -> list[tuple[int, str]]:
    """The book's pages in order: (pdf page index, part), part "" / "L" / "R" (see spread.py).

    Saved as <book>/pages.json on first use, so page numbers never shift for a book that is
    already (partly) OCR'd, even if detection rules change later."""
    import fitz
    from . import spread
    saved = book / "pages.json" if book else None
    if saved and saved.exists():
        return [tuple(x) for x in json.loads(saved.read_text(encoding="utf-8"))]
    done_before = book and any((book / "json").glob("p*.json"))
    with fitz.open(str(pdf)) as doc:
        if done_before:            # OCR'd before spreads existed: keep one image = one page
            plan = [(i, "") for i in range(len(doc))]
        else:
            plan = spread.plan(doc)
    if saved:
        saved.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(saved, json.dumps(plan))
    return plan


def ocr_pdf(pdf: Path, book: Path, pages: str = "", dpi: int = DPI,
            clean: bool = True, resume: bool = True, progress=None, should_stop=None,
            proofread: bool | None = None, text_layer: bool = True):
    """OCR a PDF into a book folder. Resumable: pages already done are skipped,
    so an overnight run that gets interrupted can simply be restarted.

    Two-page spreads are split at the gutter into two book pages (left first), so book page
    numbers can differ from PDF page numbers. `pages` selects PDF pages ("1-5,9").

    progress(done, total, message) is called after each step (used by the app);
    should_stop() lets the app cancel between pages.
    proofread: run the optional Gemma proofreader (proofread.py); None = PUNARNAVA_PROOFREAD.
    text_layer: pages of a typed PDF whose own text checks out as real Telugu (or can be rebuilt
    from its font) skip OCR; see textlayer.py. False = OCR every page, as before.
    """
    report = progress or (lambda done, total, msg: print(msg))
    import fitz  # PyMuPDF

    for d in ("images", "json", "text"):
        (book / d).mkdir(parents=True, exist_ok=True)
    plan = page_plan(pdf, book)
    doc = fitz.open(str(pdf))
    wanted = set(_parse_pages(pages, len(doc)))
    todo = [(n, idx, part) for n, (idx, part) in enumerate(plan, 1) if idx in wanted]
    if resume:
        todo = [t for t in todo if not (book / "json" / f"p{t[0]:04d}.json").exists()]
    if not todo:
        report(1, 1, "All requested pages already done.")
        return
    spreads = sum(1 for _, p in plan if p == "L")
    if spreads:
        report(0, len(todo), f"{spreads} two-page spreads found: splitting them, "
                             f"{len(doc)} scans -> {len(plan)} book pages.")

    typed = _typed_pages(doc, todo, report) if text_layer else {}
    parser = None
    if len(typed) < len(todo):
        report(0, len(todo), "Loading IndicOCR...")
        t0 = time.time()
        parser = load_model()
        report(0, len(todo), f"Model loaded in {time.time() - t0:.0f}s ({getattr(parser, 'backend', 'IndicOCR')}). "
                            f"{len(todo) - len(typed)} pages to OCR.")

    from . import proofread as pr
    proof = None
    if parser and (pr.enabled() if proofread is None else proofread):
        report(0, len(todo), "Loading the proofreader (Gemma 4 E2B)...")
        proof = pr.load()
    try:
        _ocr_pages(parser, doc, todo, book, dpi, clean, report, should_stop, proof, typed)
    finally:
        if parser:
            getattr(parser, "close", lambda: None)()
        if proof:
            proof.close()


def _typed_pages(doc, todo, report) -> dict:
    """{book page number: textlayer.PageText} for the pages whose own text can be used."""
    from . import textlayer
    if not any(doc[idx].get_text("text").strip() for _, idx, part in todo if not part):
        return {}                                   # a pure scan: nothing to check
    report(0, len(todo), "This PDF has a text layer: checking whether its Telugu text is usable...")
    found, kinds = {}, {}
    for page_no, idx, part in todo:
        if part:                                     # a split two-page scan is never typed
            continue
        pt = textlayer.read_page(doc, idx)
        kinds[pt.kind] = kinds.get(pt.kind, 0) + 1
        if pt.usable:
            found[page_no] = pt
    names = {"good": "typed text used as is", "repaired": "typed text rebuilt from the font",
             "broken": "text layer unusable, OCR", "scan": "scans, OCR", "none": "no text, OCR"}
    report(0, len(todo), "Pages: " + ", ".join(f"{n} {names[k]}" for k, n in kinds.items()) + ".")
    return found


def _typed_page(pt, doc, idx, page_no, book, dpi, body):
    """Write one page from its text layer: image (for Review), JSON, Markdown. No OCR, no deskew."""
    from . import textlayer
    name = f"p{page_no:04d}"
    img = _page_image(doc, idx, dpi, native=False)
    _write_image(book / "images" / f"{name}.png", img)
    page = textlayer.to_page(pt, doc[idx].rect, img.shape[1], img.shape[0], body)
    page["image"] = str(book / "images" / f"{name}.png")
    md = blocks_to_markdown(page)
    _write_atomic(book / "text" / f"{name}.md", md)
    _write_atomic(book / "json" / f"{name}.json", json.dumps(page, ensure_ascii=False, indent=1))
    return md, page["source"]


def _ocr_pages(parser, doc, todo, book, dpi, clean, report, should_stop, proof=None, typed=None):
    from . import figures, preprocess, spread
    typed = typed or {}
    body = None
    if typed:
        from . import textlayer
        body = textlayer.body_size(doc)
    timing_path = book / "timing.json"
    timing = json.loads(timing_path.read_text(encoding="utf-8")) if timing_path.exists() else []
    cache = {}                                    # the other half of the spread being worked on
    for n, (page_no, idx, part) in enumerate(todo, 1):
        if should_stop and should_stop():
            report(n - 1, len(todo), "Stopped. Run again to resume.")
            return
        name = f"p{page_no:04d}"
        if page_no in typed:
            t = time.time()
            md, source = _typed_page(typed[page_no], doc, idx, page_no, book, dpi, body)
            timing.append({"page": page_no, "scan": idx + 1, "part": part, "seconds": round(time.time() - t, 1),
                           "chars": len(md), "source": source})
            _write_atomic(timing_path, json.dumps(timing, indent=1))
            report(n, len(todo), f"Page {page_no}: {source}, no OCR needed")
            continue
        img_path = book / "images" / f"{name}.png"
        if part:
            if idx not in cache:
                cache = {idx: spread.split(_page_image(doc, idx, dpi))}
            raw = cache[idx][0 if part == "L" else 1]
        else:
            raw = _page_image(doc, idx, dpi)
        _write_image(img_path, raw)              # visible to the live monitor right away
        angle = 0.0
        if clean:                                  # per half for spreads: each page has its own tilt
            img, angle = preprocess.clean(raw)
            _write_image(img_path, img)

        t = time.time()
        page = parser.parse(str(img_path))
        secs = time.time() - t
        # Pictures: crop from the colour scan, turned by the same deskew angle so boxes match.
        figures.extract(page, preprocess.rotate(raw, angle) if angle else raw, book, name)
        proof_secs = None
        if proof:
            from .proofread import write_log
            t = time.time()
            write_log(book, name, proof.proofread_page(page, str(img_path)), time.time() - t)
            proof_secs = round(time.time() - t, 1)

        # The JSON is the "page done" marker that resume checks, so it is written last and
        # atomically: a run killed mid-write never leaves a half page that resume would skip.
        md = blocks_to_markdown(page) if page.get("blocks") else page.get("markdown", "")
        _write_atomic(book / "text" / f"{name}.md", md)
        _write_atomic(book / "json" / f"{name}.json", json.dumps(page, ensure_ascii=False, indent=1))

        where = f"scan {idx + 1}{' ' + ('left' if part == 'L' else 'right') if part else ''}"
        timing.append({"page": page_no, "scan": idx + 1, "part": part, "seconds": round(secs, 1),
                       "chars": len(md), "deskew": angle, "figures": len(page.get("figures", [])),
                       **({"proofread_seconds": proof_secs} if proof_secs is not None else {})})
        _write_atomic(timing_path, json.dumps(timing, indent=1))
        left = sum(1 for t in todo[n:] if t[0] not in typed) * secs / 60
        report(n, len(todo), f"Page {page_no} ({where}): {secs:.1f}s, ~{left:.0f} min left")

    ocrd = [r["seconds"] for r in timing if not r.get("source")]
    if not ocrd:
        report(len(todo), len(todo), "Done. Every page came from the PDF's own text: no OCR was needed.")
        return
    avg = sum(ocrd) / len(ocrd)
    report(len(todo), len(todo),
           f"Done. Average {avg:.1f}s/page -> 250-page book ~ {avg * 250 / 3600:.1f} hours")
