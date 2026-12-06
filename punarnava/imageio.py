"""OpenCV image read/write that works with any path.

cv2.imread/cv2.imwrite use the ANSI code page on Windows, so a path with Telugu in it
(book folders are named after the title) silently fails. Going through bytes avoids that.
"""
from pathlib import Path


def imread(path, flags=None):
    import cv2
    import numpy as np
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR if flags is None else flags)


def imwrite(path, img) -> bool:
    import cv2
    ok, buf = cv2.imencode(Path(path).suffix or ".png", img)
    if ok:
        buf.tofile(str(path))
    return ok