"""Lines the recognizer made up from the edge of a paragraph box.

The layout model often draws a paragraph box taller than its lines, so the box also holds the top
or bottom half of the next paragraph's line. The recognizer reads that half line as best it can and
adds a line that is not in this paragraph ("కొన్న పడుకుంటే ఇంకో చెట్టు" under a paragraph whose
neighbour below starts "మరికొంత దూరంలో ఇంకో చెట్టు"). On a curved or skewed page no straight
blank row separates the boxes, so cutting them apart before OCR does not work; nor does matching
the text, since the made-up line is often only half like the real one.

So count the lines on the scan instead. The box is cut into narrow vertical strips (a curved line
is nearly straight over a strip); in each strip the ink rows form bands, one per line. A band that
touches the box's top or bottom edge is a part line; the others are whole lines. The box holds as
many lines as the strip with the most whole lines. If the text has more lines than that, and the
box overlaps a neighbouring paragraph's box on the side where a part line sits, the text's line
on that side is the made-up one.
"""
from __future__ import annotations

from difflib import SequenceMatcher

import numpy as np

TEXT_TYPES = {"Text"}
STRIPS = 6
ROW_INK = 0.03          # a row of a strip with more ink than this is part of a line
WHOLE = 0.45            # a band at least this share of a line's height is a line
PART = 0.25             # an edge band at least this tall is a part line
LOOK = 3                # neighbour lines to compare an edge line with
SURE = 0.5              # an edge line this much copied from a neighbour's line is made up
OVERLAP = 0.25          # the neighbour's box must reach this share of a line's height into ours


def dark(gray: np.ndarray) -> np.ndarray:
    """Ink mask of a grayscale page: well below the paper's tone."""
    paper = float(np.percentile(gray, 90))
    return gray < paper * 0.6


def _bands(profile: np.ndarray) -> list[tuple[int, int]]:
    on = np.convolve(profile, np.ones(5) / 5, mode="same") > ROW_INK
    out, start = [], None
    for i, v in enumerate(list(on) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    return out


def _strips(ink: np.ndarray, box) -> list[list[tuple[int, int]]]:
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0 = max(0, x0), max(0, y0)
    crop = ink[y0:y1, x0:x1]
    if crop.size == 0:
        return []
    w = max(1, crop.shape[1] // STRIPS)
    return [_bands(crop[:, j * w:(j + 1) * w].mean(axis=1)) for j in range(STRIPS) if crop[:, j * w:(j + 1) * w].size]


def line_height(ink: np.ndarray, boxes) -> float:
    """Typical height of a line's ink band on this page (whole bands only)."""
    heights = []
    for box in boxes:
        for bands in _strips(ink, box):
            h = int(round(box[3])) - max(0, int(round(box[1])))
            heights += [e - s for s, e in bands if s > 1 and e < h - 1 and e - s >= 8]
    return float(np.median(heights)) if heights else 0.0


def count(ink: np.ndarray, box, lh: float) -> tuple[int, bool, bool]:
    """(whole lines in the box, part line at the top, part line at the bottom)."""
    h = int(round(box[3])) - max(0, int(round(box[1])))
    best, tops, bottoms, strips = 0, 0, 0, 0
    for bands in _strips(ink, box):
        if not bands:
            continue
        strips += 1
        whole = 0
        for s, e in bands:
            if s <= 1 or e >= h - 1:
                continue
            n = e - s                    # two lines can touch: a band twice as tall is two
            whole += max(1, round(n / lh)) if n >= WHOLE * lh else 0
        best = max(best, whole)
        s, e = bands[0]
        tops += s <= 1 and e - s >= PART * lh
        s, e = bands[-1]
        bottoms += e >= h - 1 and e - s >= PART * lh
    need = max(2, strips // 3)
    return best, tops >= need, bottoms >= need


def _same_column(a, b) -> bool:
    shared = min(a[2], b[2]) - max(a[0], b[0])
    return shared > 0.5 * min(a[2] - a[0], b[2] - b[0])


def _norm(t: str) -> str:
    return "".join(t.split())


def _copied(line: str, other: str) -> float:
    """How much of line appears, in order, in other (0..1)."""
    a, b = _norm(line), _norm(other)
    if len(a) < 3 or not b:
        return 0.0
    m = SequenceMatcher(None, a, b, autojunk=False)
    return sum(x.size for x in m.get_matching_blocks()) / len(a)


def check(blocks: list[dict], ink: np.ndarray) -> list[dict]:
    """Edge lines the scan does not hold. Each: {"block": index, "side": "first"/"last",
    "line": text, "sure": bool}. sure: the line is a garbled copy of a line the neighbouring
    paragraph holds, so it can go; otherwise it is only flagged for Review."""
    text = [(i, b) for i, b in enumerate(blocks) if b.get("type") in TEXT_TYPES and (b.get("text") or "").strip()]
    lh = line_height(ink, [b["bbox_xyxy"] for _, b in text])
    if lh < 8:
        return []
    info = {}
    for i, b in text:
        box = b["bbox_xyxy"]
        lines = b["text"].split("\n")
        whole, _, _ = count(ink, box, lh)
        others = [(j, o) for j, o in text if j != i and _same_column(box, o["bbox_xyxy"])]
        up = [(j, o) for j, o in others if o["bbox_xyxy"][1] < box[1] and o["bbox_xyxy"][3] - box[1] >= OVERLAP * lh]
        down = [(j, o) for j, o in others if o["bbox_xyxy"][3] > box[3] and box[3] - o["bbox_xyxy"][1] >= OVERLAP * lh]
        info[i] = {"lines": lines, "extra": len(lines) - whole if whole else 0,
                   "up": max(up, key=lambda t: t[1]["bbox_xyxy"][3])[0] if up else None,
                   "down": min(down, key=lambda t: t[1]["bbox_xyxy"][1])[0] if down else None}
    cands = []
    for i, v in info.items():
        if v["extra"] < 1 or len(v["lines"]) < 2:
            continue
        for side, nb, idx in (("first", v["up"], 0), ("last", v["down"], -1)):
            if nb is None:
                continue
            line = v["lines"][idx]
            theirs = info[nb]["lines"]
            near = theirs[-LOOK:] if side == "first" else theirs[:LOOK]
            score, match = max(((_copied(line, t), k) for k, t in enumerate(near)), default=(0.0, None))
            # the line it resembles: the neighbour's own facing edge line?
            facing = match is not None and (match == len(near) - 1 if side == "first" else match == 0)
            cands.append({"block": i, "side": side, "line": line, "score": score, "nb": nb, "facing": facing,
                          "other": near[match] if match is not None else ""})
    out = []
    for i, v in info.items():
        mine = [c for c in cands if c["block"] == i and not (
            # a pair of lines copied from each other across the two boxes: the longer is the real one
            c["facing"] and c["score"] >= SURE and info[c["nb"]]["extra"] >= 1
            and len(_norm(c["line"])) >= len(_norm(c["other"])))]
        mine.sort(key=lambda c: -c["score"])
        take = mine[:v["extra"]]
        if take and take[-1]["score"] < SURE:
            take = [c for c in take if c["score"] >= SURE] or take[:1]   # doubtful: the likeliest only
        for c in take:
            out.append({"block": i, "side": c["side"], "line": c["line"], "sure": c["score"] >= SURE})
    return out


def remove(blocks: list[dict], image) -> list[dict]:
    """Drop the made-up edge lines check() is sure of from the blocks' text, in place; returns
    every finding (the unsure ones are for Review). image: PIL image or path."""
    from PIL import Image
    if not isinstance(image, Image.Image):
        image = Image.open(image)
    found = check(blocks, dark(np.asarray(image.convert("L"))))
    for f in sorted(found, key=lambda f: f["side"] == "first"):
        if not f["sure"]:
            continue
        lines = blocks[f["block"]]["text"].split("\n")
        if len(lines) > 1:
            blocks[f["block"]]["text"] = "\n".join(lines[:-1] if f["side"] == "last" else lines[1:])
        else:
            f["sure"] = False
    for f in found:
        if f["sure"]:              # where Review shows it: the text the made-up line stood next to
            kept = blocks[f["block"]]["text"]
            f["anchor"] = kept[-40:] if f["side"] == "last" else kept[:40]
    return found


def entries(page_no: int, found: list[dict]) -> list[dict]:
    """Review entries for a page's findings (see flagging.flag_book's cut)."""
    out = []
    for f in found:
        if f.get("sure") and f.get("anchor"):
            out.append({"page": page_no, "action": "made_up_line", "text": f["anchor"],
                        "at": "start" if f["side"] == "first" else "end", "removed": f["line"]})
        elif not f.get("sure"):
            out.append({"page": page_no, "action": "extra_line", "text": f["line"]})
    return out
