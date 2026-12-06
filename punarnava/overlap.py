"""Remove lines that two neighbouring paragraphs both read.

On some scans (seen on ~150 dpi photographed spreads, where the lines curve near the fold) the
layout model draws paragraph boxes that run a line into the next paragraph. Both crops then hold
that line, so a paragraph ends with a (often garbled) copy of the next one's first line, and the
next one starts with a copy of this one's last line. Cutting the boxes apart does not work on a
curved page (no straight blank row exists), so the duplicates are removed from the text instead:
only between two text blocks whose boxes overlap, and only lines that closely match the
neighbour's own first or last lines.
"""
from difflib import SequenceMatcher

TEXT_TYPES = {"Text"}
MIN_CHARS = 6        # shorter lines ("...", a page number) are never treated as duplicates
SIMILAR = 0.6
LOOK = 3             # how many of the neighbour's lines to compare against


def _norm(s: str) -> str:
    return "".join(s.split())


def _like(a: str, b: str) -> bool:
    # b is cut to a's length; a neighbour line much shorter than a is a different line
    return len(b) >= 0.8 * len(a) and SequenceMatcher(None, a, b, autojunk=False).ratio() >= SIMILAR


def _starts_one_of(line: str, others: list[str]) -> bool:
    n = _norm(line)
    return len(n) >= MIN_CHARS and any(_like(n, _norm(o)[:len(n)]) for o in others)


def _ends_one_of(line: str, others: list[str]) -> bool:
    n = _norm(line)
    return len(n) >= MIN_CHARS and any(_like(n, _norm(o)[-len(n):]) for o in others)


def _overlap(a: dict, b: dict) -> bool:
    ax0, ay0, ax1, ay1 = a["bbox_xyxy"]
    bx0, by0, bx1, by1 = b["bbox_xyxy"]
    shared_w = min(ax1, bx1) - max(ax0, bx0)
    return shared_w > 0.5 * min(ax1 - ax0, bx1 - bx0) and by0 < ay1 and ay0 < by0


def _drop_repeats(lines: list[str]) -> list[str]:
    """A line read twice in a row (the recognizer re-reading a line at the crop edge)."""
    out = []
    for line in lines:
        if out and len(_norm(line)) >= 2 * MIN_CHARS and \
                SequenceMatcher(None, _norm(out[-1]), _norm(line), autojunk=False).ratio() >= 0.9:
            continue
        out.append(line)
    return out


def clean(blocks: list[dict]) -> int:
    """Trim duplicated lines between overlapping text blocks, in place. Returns lines removed."""
    text = sorted((b for b in blocks if b.get("type") in TEXT_TYPES and b.get("text")),
                  key=lambda b: b["bbox_xyxy"][1])
    removed = 0
    for b in text:
        lines = b["text"].split("\n")
        kept = _drop_repeats(lines)
        removed += len(lines) - len(kept)
        b["text"] = "\n".join(kept)
    for a in text:
        below = [b for b in text if _overlap(a, b)]          # same column, starting inside a
        if not below:
            continue
        b = min(below, key=lambda b: b["bbox_xyxy"][1])
        al, bl = a["text"].split("\n"), b["text"].split("\n")
        while len(al) > 1 and _starts_one_of(al[-1], bl[:LOOK]):      # next paragraph's opening
            al.pop()
            removed += 1
        while len(bl) > 1 and _ends_one_of(bl[0], al[-LOOK:]):        # this paragraph's ending
            bl.pop(0)
            removed += 1
        a["text"], b["text"] = "\n".join(al), "\n".join(bl)
    return removed
