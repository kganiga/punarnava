"""Build the Windows icon (scripts/punarnava.ico) from punarnava/app/ui/icon.svg.

  python scripts/make_icon.py

Uses PyMuPDF to rasterize the SVG and Pillow to write a multi-size .ico, both already
installed with Punarnava, so this works offline. The .ico is committed; rerun only after
changing the SVG.
"""
import io
from pathlib import Path

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SVG = ROOT / "punarnava" / "app" / "ui" / "icon.svg"
ICO = ROOT / "scripts" / "punarnava.ico"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def render(size: int) -> Image.Image:
    doc = fitz.open("svg", SVG.read_bytes())
    page = doc[0]
    zoom = size / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")


def main():
    big = render(1024)
    frames = [big.resize((s, s), Image.LANCZOS) for s in SIZES]
    frames[-1].save(ICO, format="ICO", sizes=[(s, s) for s in SIZES], append_images=frames[:-1])
    print(f"Wrote {ICO} ({', '.join(map(str, SIZES))} px)")


if __name__ == "__main__":
    main()
