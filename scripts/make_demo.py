"""Make a demo 'scanned' PDF from tests/sample_book so the app can be tried
before IndicOCR is installed.

  python scripts/make_demo.py                 # writes out/demo/demo_scan.pdf
  PUNARNAVA_DEMO_OCR=tests/sample_book/text python -m punarnava.app
  -> Add book -> out/demo/demo_scan.pdf -> run the steps
  Real page:  PUNARNAVA_DEMO_OCR=out/demo/real  ->  Add book -> out/demo/real_scan.pdf
"""
from pathlib import Path

import typst

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tests" / "sample_book" / "text"
OUT = ROOT / "out" / "demo"


def esc(s: str) -> str:
    return "".join("\\" + c if c in "\\#*_`$<>@[]~=/-+" else c for c in s)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pages = []
    for f in sorted(SRC.glob("p*.md")):
        lines = f.read_text(encoding="utf-8").splitlines()
        body = " \\\n".join(esc(l.lstrip("# ")) if l.strip() else "" for l in lines)
        pages.append(body.replace(" \\\n \\\n", "\n\n"))
    src = ('#set page(paper: "a5", margin: 1.6cm, fill: rgb("#efe6d2"))\n'
           '#set text(font: "Mandali", size: 12.5pt, fill: rgb("#3a3128"))\n'
           '#set par(leading: 1em)\n' + "\n#pagebreak()\n".join(pages))
    (OUT / "demo_scan.typ").write_text(src, encoding="utf-8")
    typst.compile(str(OUT / "demo_scan.typ"), output=str(OUT / "demo_scan.pdf"),
                  font_paths=[str(ROOT / "fonts")])
    print(OUT / "demo_scan.pdf")

    # Real-page demo: your scanned page as the PDF, Tesseract's real output as the "OCR"
    import fitz
    real = ROOT / "tests" / "real_page"
    (OUT / "real").mkdir(exist_ok=True)
    (OUT / "real" / "p0001.md").write_text((real / "tesseract.txt").read_text(encoding="utf-8"),
                                           encoding="utf-8")
    doc = fitz.open()
    img = fitz.open(str(real / "scan.jpg"))
    rect = img[0].rect
    page = doc.new_page(width=rect.width, height=rect.height)
    page.insert_image(rect, filename=str(real / "scan.jpg"))
    doc.save(str(OUT / "real_scan.pdf"))
    print(OUT / "real_scan.pdf", "(demo OCR text: out/demo/real)")


if __name__ == "__main__":
    main()
