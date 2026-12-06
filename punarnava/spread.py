"""Two-page spreads: scans where one image holds the left and right pages of an open book.

Detected by shape (a book page is portrait; a spread is wider than tall) and split at the
gutter, so each half is OCR'd, deskewed and reviewed as its own page, left page first.

  plan(doc)          -> [(pdf_index, part)], part "" (whole page), "L" or "R": the book's pages in order
  find_gutter(gray)  -> x of the gutter
  split(img)         -> (left, right)

PUNARNAVA_SPREADS=off turns detection off (every PDF page stays one page); =on forces it.
"""
import os

SPREAD_RATIO = 1.0      # width / height above this = two pages. Single pages are ~0.6-0.8.
BAND = (0.38, 0.62)     # where to look for the gutter, as a fraction of the width


def mode() -> str:
    return os.environ.get("PUNARNAVA_SPREADS", "auto").lower()


def is_spread(width: float, height: float) -> bool:
    m = mode()
    if m in ("off", "0", "no"):
        return False
    if m in ("on", "1", "yes"):
        return True
    return height > 0 and width / height > SPREAD_RATIO


def plan(doc) -> list[tuple[int, str]]:
    """Book pages in reading order. Uses page shapes only (fast, no rendering)."""
    out = []
    for i in range(len(doc)):
        r = doc[i].rect                    # already accounts for /Rotate
        out += [(i, "L"), (i, "R")] if is_spread(r.width, r.height) else [(i, "")]
    return out


def find_gutter(gray) -> int:
    """x of the fold between the two pages.

    1. The fold's shadow: remove the text (morphological closing keeps only the paper's
       brightness), take each column's median brightness, and find the darkest dip near the
       middle. Text that runs right up to the fold does not move this line.
    2. Flat scans with no visible shadow: fall back to the emptiest column (least text)."""
    import cv2
    import numpy as np
    h, w = gray.shape[:2]
    lo, hi = int(w * BAND[0]), int(w * BAND[1])
    k = max(9, (h // 60) | 1)                        # wider than a text stroke
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    col = np.median(paper[int(h * 0.1):int(h * 0.9)], axis=0).astype(float)
    s = max(3, w // 300)
    col = np.convolve(col, np.ones(s) / s, mode="same")
    band = col[lo:hi]
    x = int(np.argmin(band))
    if np.median(band) - band[x] >= 8:               # a real shadow: >= 8 grey levels darker
        # The closing flattens the bottom of a narrow shadow: cut in the middle of that floor.
        a = b = x
        while a > 0 and band[a - 1] <= band[x] + 1.5:
            a -= 1
        while b < len(band) - 1 and band[b + 1] <= band[x] + 1.5:
            b += 1
        return lo + (a + b) // 2
    return _emptiest_column(gray)


def _emptiest_column(gray) -> int:
    """Column between the two pages: the emptiest column (least text) near the middle.

    Adaptive thresholding keeps text but drops the smooth shadow that most gutters have, so the
    shadow itself does not count as ink. Among near-empty columns, prefer the one nearest the
    centre (the spine is close to the middle on any reasonable scan)."""
    import cv2
    import numpy as np
    h, w = gray.shape[:2]
    block = max(15, (min(h, w) // 40) | 1)
    ink = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 15)
    top, bottom = int(h * 0.08), int(h * 0.92)        # skip running heads/feet and page edges
    profile = ink[top:bottom].sum(axis=0).astype(float)
    k = max(3, w // 100)
    profile = np.convolve(profile, np.ones(k) / k, mode="same")
    lo, hi = int(w * BAND[0]), int(w * BAND[1])
    band = profile[lo:hi]
    floor = band.min()
    near_empty = np.where(band <= floor + 0.15 * (band.max() - floor) + 1)[0]
    centre = (hi - lo) / 2
    # The gutter is usually a run of empty columns; take the run nearest the centre, then its middle.
    runs, start = [], near_empty[0]
    for a, b in zip(near_empty, near_empty[1:]):
        if b != a + 1:
            runs.append((start, a))
            start = b
    runs.append((start, near_empty[-1]))
    s, e = min(runs, key=lambda r: abs((r[0] + r[1]) / 2 - centre))
    return lo + (s + e) // 2


def split(img):
    """(left, right) halves of a spread image (BGR or gray), cut at the gutter."""
    import cv2
    gray = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    x = find_gutter(gray)
    return img[:, :x].copy(), img[:, x:].copy()
