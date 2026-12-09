"""Page image clean-up before OCR: deskew (OpenCV) and light denoise.

Deskew uses a projection profile: rotate a small binarised copy through candidate angles and
keep the one where the row sums are "sharpest" (text lines line up with pixel rows). This is
robust to pictures, margins and stamps, unlike a min-area rectangle around all ink (which
OpenCV 4.5+ reports in a different angle convention, so the old code mostly did nothing).
"""
import cv2
import numpy as np

MAX_ANGLE = 8.0      # degrees; a scan tilted more than this is probably a layout, not a skew
MIN_ANGLE = 0.15     # below this, rotating only blurs the glyphs


def _binary_small(gray, side: int = 1200):
    h, w = gray.shape[:2]
    k = min(1.0, side / max(h, w))
    small = cv2.resize(gray, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
    return cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]


def _sharpness(binary, angle: float) -> float:
    h, w = binary.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rot = cv2.warpAffine(binary, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
    rows = rot.sum(axis=1, dtype=np.float64)
    return float(((rows[1:] - rows[:-1]) ** 2).sum())


def skew_angle(gray) -> float:
    """Angle (degrees, counter-clockwise) that makes the text lines horizontal; 0 if unsure."""
    binary = _binary_small(gray)
    if cv2.countNonZero(binary) < 500:
        return 0.0
    coarse = max(np.arange(-MAX_ANGLE, MAX_ANGLE + 1e-6, 0.5), key=lambda a: _sharpness(binary, a))
    fine = max(np.arange(coarse - 0.5, coarse + 0.5 + 1e-6, 0.05), key=lambda a: _sharpness(binary, a))
    base = _sharpness(binary, 0.0)
    # Keep 0 unless the rotation is clearly better (flat profiles: blank or picture pages).
    if _sharpness(binary, fine) < base * 1.02:
        return 0.0
    return round(float(fine), 2)


def rotate(img, angle: float):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def deskew(gray):
    """(deskewed image, angle applied)."""
    a = skew_angle(gray)
    if abs(a) < MIN_ANGLE:
        return gray, 0.0
    return rotate(gray, a), a


def clean(bgr):
    """Grey, denoised, deskewed page; returns (image, angle)."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    gray = cv2.fastNlMeansDenoising(gray, h=10)
    return deskew(gray)
