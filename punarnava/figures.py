"""Figures: pictures, portraits and diagrams found by IndicOCR's layout stage.

IndicDocLayout labels them Image / Diagram / Chart; IndicOCR returns no text for them and
blocks_to_markdown skips them, so they never reach the OCR text. Here each one is cropped from
the page (in colour when the scan has colour) and saved as

    <book>/figures/p0010_1.png

and the page Markdown gets a line  ![](figures/p0010_1.png)  at the figure's place in the
reading order, so every export (Markdown, EPUB, DOCX, PDF) keeps the picture where it was.
"""
import json
import re
from pathlib import Path

from .imageio import imread, imwrite

FIGURE_LABELS = {"Image", "Diagram", "Chart"}
MIN_SIDE = 40          # px; smaller boxes are specks, not figures
PAD = 6                # px of margin around the crop
FIG_LINE = re.compile(r"^!\[[^\]]*\]\((figures/[^)\s]+)\)$")


def is_figure_block(b: dict) -> bool:
    if b.get("label") not in FIGURE_LABELS:
        return False
    x0, y0, x1, y1 = b.get("bbox_xyxy") or (0, 0, 0, 0)
    return (x1 - x0) >= MIN_SIDE and (y1 - y0) >= MIN_SIDE


def figure_line(rel: str) -> str:
    return f"![]({rel})"


def is_figure_line(text: str) -> bool:
    return bool(FIG_LINE.match(text.strip()))


def figure_path(text: str):
    m = FIG_LINE.match(text.strip())
    return m.group(1) if m else None


def extract(page: dict, image, book: Path, name: str) -> list[dict]:
    """Crop the figure blocks of one OCR'd page into <book>/figures/.

    image: the page image the bounding boxes refer to (BGR or grey numpy array).
    Sets block["figure"] = "figures/<file>.png" on each figure block and returns
    [{"file", "bbox", "label", "order"}]."""
    out = []
    h, w = image.shape[:2]
    n = 0
    for b in sorted(page.get("blocks", []), key=lambda b: b.get("order", 0)):
        if not is_figure_block(b):
            continue
        n += 1
        x0, y0, x1, y1 = (int(round(v)) for v in b["bbox_xyxy"])
        x0, y0 = max(0, x0 - PAD), max(0, y0 - PAD)
        x1, y1 = min(w, x1 + PAD), min(h, y1 + PAD)
        if x1 - x0 < MIN_SIDE or y1 - y0 < MIN_SIDE:
            continue
        rel = f"figures/{name}_{n}.png"
        (book / "figures").mkdir(parents=True, exist_ok=True)
        if not imwrite(book / rel, image[y0:y1, x0:x1]):
            raise OSError(f"could not write {book / rel}")
        b["figure"] = rel
        out.append({"file": rel, "bbox": [x0, y0, x1, y1], "label": b["label"], "order": b.get("order", 0)})
    page["figures"] = out
    return out


def backfill(book: Path) -> int:
    """Extract figures for pages OCR'd before figure support existed (crops from images/).

    Rewrites json/ and text/ for those pages only if a figure is found; clean/ (review edits)
    is never touched. Returns the number of figures saved."""
    from .ocr import blocks_to_markdown, _write_atomic
    total = 0
    for jf in sorted((book / "json").glob("p*.json")):
        page = json.loads(jf.read_text(encoding="utf-8"))
        if "figures" in page or not any(is_figure_block(b) for b in page.get("blocks", [])):
            continue
        img_path = book / "images" / f"{jf.stem}.png"
        if not img_path.exists():
            continue
        figs = extract(page, imread(img_path), book, jf.stem)
        if figs:
            _write_atomic(book / "text" / f"{jf.stem}.md", blocks_to_markdown(page))
            _write_atomic(jf, json.dumps(page, ensure_ascii=False, indent=1))
            total += len(figs)
    return total
