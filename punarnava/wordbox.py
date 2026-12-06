"""Where is a word on the scan?

IndicOCR returns one bounding box per *block* (paragraph, heading...), with the block's text
broken into lines exactly as printed. It does not return word boxes. We recover them:

1. pick the block whose text contains the word (best context match, as the review crop does);
2. find the word's line and its position in that line from the block text;
3. split the block image into that many text lines at the emptiest rows near the expected
   line boundaries;
4. inside the line, the (n_words - 1) widest blank column gaps are the word spaces.

Step 4 is exact when the line's ink splits into at least as many pieces as there are words
(the normal case for printed Telugu); otherwise the box is placed proportionally by akshara
count and marked approximate. Pure image arithmetic on one block: a few milliseconds.
"""
import unicodedata

import numpy as np
import regex

from . import telugu

SKIP_LABELS = {"Header", "Footer", "Page-number", "Folio", "Image", "Advertisement", "Chart", "Diagram"}


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def text_blocks(blocks: list[dict]) -> list[dict]:
    return [b for b in blocks if _nfc(b.get("text")).strip() and b.get("bbox_xyxy")
            and b.get("label") not in SKIP_LABELS and b.get("type") not in ("PageHeader", "PageFooter", "PageNumber")]


def _occurrences(text: str, word: str) -> list[int]:
    pat = regex.compile(r"(?<![\p{L}\p{M}‌‍])" + regex.escape(word) + r"(?![\p{L}\p{M}‌‍])")
    hits = [m.start() for m in pat.finditer(text)]
    return hits or [m.start() for m in regex.finditer(regex.escape(word), text)]


def pick_block(blocks: list[dict], word: str, para: str):
    """The block that holds `word`, preferring the one sharing most words with `para`."""
    ctx = set(telugu.words(para))
    best, best_score = None, (-1, -1)
    for b in text_blocks(blocks):
        text = _nfc(b["text"])
        shared = len(ctx & set(telugu.words(text)))
        score = (1 if word and word in text else 0, shared)
        if score > best_score:
            best, best_score = b, score
    return best, best_score[0] == 1


def _ink(gray: np.ndarray) -> np.ndarray:
    import cv2
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return bw > 0


def _line_bands(ink: np.ndarray, n: int) -> list[tuple[int, int]]:
    h = ink.shape[0]
    if n <= 1:
        return [(0, h)]
    prof = ink.sum(axis=1).astype(float)
    est = h / n
    k = max(1, int(est / 4))
    smooth = np.convolve(prof, np.ones(k) / k, mode="same")
    cuts, lo = [], 0
    for i in range(1, n):
        c = int(i * est)
        a, b = max(lo + 1, int(c - 0.45 * est)), min(h - 1, int(c + 0.45 * est))
        cut = a + int(np.argmin(smooth[a:b])) if b > a else c
        cuts.append(cut)
        lo = cut
    edges = [0, *cuts, h]
    return [(edges[i], edges[i + 1]) for i in range(n)]


def _runs(cols: np.ndarray) -> list[tuple[int, int]]:
    runs, start = [], None
    for x, v in enumerate(cols):
        if v and start is None:
            start = x
        elif not v and start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, len(cols)))
    return runs


def _word_span(line_ink: np.ndarray, tokens: list[str], idx: int):
    """Columns [x0, x1) of token `idx` in a line image. Returns (x0, x1, exact)."""
    cols = line_ink.sum(axis=0) > 0
    runs = _runs(cols)
    if not runs:
        return 0, line_ink.shape[1], False
    n = len(tokens)
    if n == 1:
        return runs[0][0], runs[-1][1], True
    gaps = sorted(range(len(runs) - 1), key=lambda i: runs[i + 1][0] - runs[i][1], reverse=True)
    if len(gaps) >= n - 1:
        cut_after = sorted(gaps[:n - 1])
        starts = [0, *[c + 1 for c in cut_after]]
        ends = [*cut_after, len(runs) - 1]
        return runs[starts[idx]][0], runs[ends[idx]][1], True
    # Fewer gaps than words: place by akshara count across the ink extent.
    lens = [max(1, len(telugu.graphemes(t))) + 0.6 for t in tokens]
    x0, x1 = runs[0][0], runs[-1][1]
    tot = sum(lens)
    a = x0 + (x1 - x0) * sum(lens[:idx]) / tot
    b = x0 + (x1 - x0) * sum(lens[:idx + 1]) / tot
    return int(a), int(b), False


def locate(image: np.ndarray, blocks: list[dict], word: str, para: str = "", start: int = -1) -> dict | None:
    """Box of `word` (the occurrence at `start` in `para`) on the page image.

    Returns {'box': [x0,y0,x1,y1], 'block': [...], 'line': [...], 'exact': bool} in image pixels,
    or None when no block can be matched.
    """
    word, para = _nfc(word), _nfc(para)
    block, found = pick_block(blocks, word, para)
    if block is None:
        return None
    H, W = image.shape[:2]
    bx0, by0, bx1, by1 = [int(round(v)) for v in block["bbox_xyxy"]]
    bx0, by0, bx1, by1 = max(0, bx0), max(0, by0), min(W, bx1), min(H, by1)
    out = {"block": [bx0, by0, bx1, by1], "box": None, "line": None, "exact": False}
    if bx1 - bx0 < 4 or by1 - by0 < 4:
        return out

    text = _nfc(block["text"]).strip()
    lines = [ln for ln in text.split("\n")]
    # which occurrence of the word: the same ordinal as in the paragraph
    if found:
        para_hits = _occurrences(para, word) if para else []
        k = sum(1 for h in para_hits if h < start) if start >= 0 and para_hits else 0
        hits = _occurrences(text, word)
        pos = hits[min(k, len(hits) - 1)]
    else:   # word no longer in the OCR text (edited since): proportional position
        frac = (start / max(1, len(para))) if start >= 0 else 0.5
        pos = int(frac * len(text))
    li = text.count("\n", 0, pos)
    line = lines[li]
    line_start = sum(len(x) + 1 for x in lines[:li])
    tokens = line.split()
    off = pos - line_start
    idx, acc = 0, 0
    for i, m in enumerate(regex.finditer(r"\S+", line)):
        if m.start() <= off:
            idx = i
        acc = i
    idx = min(idx, max(0, len(tokens) - 1))

    import cv2
    crop = image[by0:by1, bx0:bx1]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    ink = _ink(gray)
    bands = _line_bands(ink, len(lines))
    ly0, ly1 = bands[min(li, len(bands) - 1)]
    line_ink = ink[ly0:ly1]
    if not tokens or not line_ink.size:
        return out
    x0, x1, exact = _word_span(line_ink, tokens, idx)
    rows = np.where(line_ink[:, x0:x1].sum(axis=1) > 0)[0]
    wy0, wy1 = (ly0 + int(rows[0]), ly0 + int(rows[-1]) + 1) if len(rows) else (ly0, ly1)
    out.update(box=[bx0 + x0, by0 + wy0, bx0 + x1, by0 + wy1], line=[bx0, by0 + ly0, bx1, by0 + ly1],
               exact=bool(exact and found))
    return out


def match_paragraphs(paras: list[str], blocks: list[dict]) -> list[list[int]]:
    """For each paragraph of (cleaned) text, the indices into `blocks` that it came from.

    Auto-clean joins paragraphs across blocks and drops headers, so match by shared words."""
    tb = [(i, set(telugu.words(_nfc(b.get("text"))))) for i, b in enumerate(blocks)
          if b in text_blocks(blocks)]
    pw = [set(telugu.words(_nfc(p))) for p in paras]
    out = [[] for _ in paras]
    for i, words in tb:
        if not words:
            continue
        scores = [len(words & p) / len(words) for p in pw]
        if scores and max(scores) >= 0.3:
            out[int(np.argmax(scores))].append(i)
    return out
