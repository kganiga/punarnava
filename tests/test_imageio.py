"""Image I/O must work with Telugu in the path (cv2.imread/imwrite fail there on Windows)."""
import numpy as np

from punarnava.imageio import imread, imwrite


def test_roundtrip_with_telugu_path(tmp_path):
    d = tmp_path / "పుస్తకం"
    d.mkdir()
    img = np.zeros((20, 30, 3), np.uint8)
    img[5:10, 5:10] = 255
    assert imwrite(d / "p0001.png", img)
    back = imread(d / "p0001.png")
    assert back is not None and (back == img).all()


def test_missing_file_returns_none(tmp_path):
    assert imread(tmp_path / "లేదు.png") is None
