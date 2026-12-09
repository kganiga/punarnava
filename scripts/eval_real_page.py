#!/usr/bin/env python3
"""Measure the OCR pipeline on tests/real_page (CER/AER/WER against truth.md), per variant.

  python scripts/eval_real_page.py out/eval                       # default variants
  python scripts/eval_real_page.py out/eval --variants native_clean,render350_clean
  python scripts/eval_real_page.py out/eval --backend gguf --proofread

The scan is wrapped in a PDF page sized as a 300-dpi scan, so the same PyMuPDF path is used as
for a real book. Variants:
  native_raw        embedded image as is, no clean-up
  native_old        the previous default: denoise, old min-area-rect deskew (a no-op on OpenCV 5)
  native_clean      embedded image, denoise + deskew (punarnava.preprocess)
  render350_clean   PyMuPDF render at 350 dpi, denoise + deskew
  tilt2_raw         the page rotated 2 degrees, no clean-up (what a skewed scan does to OCR)
  tilt2_clean       the same tilted page after denoise + deskew
Writes <out>/<variant>.md, .json and results.json.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from punarnava import indicocr, preprocess, score  # noqa: E402
from punarnava.imageio import imwrite  # noqa: E402
from punarnava.ocr import _page_image, blocks_to_markdown  # noqa: E402

REAL = ROOT / "tests" / "real_page"
VARIANTS = ["native_old", "native_raw", "native_clean", "render350_clean", "tilt2_raw", "tilt2_clean"]


def page_pdf(out: Path) -> Path:
    import fitz
    import cv2
    from punarnava.imageio import imread
    h, w = imread(REAL / "scan.jpg", cv2.IMREAD_GRAYSCALE).shape
    pdf = out / "real_page.pdf"
    doc = fitz.open()
    rect = fitz.Rect(0, 0, w * 72 / 300, h * 72 / 300)
    doc.new_page(width=rect.width, height=rect.height).insert_image(rect, filename=str(REAL / "scan.jpg"))
    doc.save(str(pdf))
    return pdf


def image_for(variant: str, doc):
    if variant.startswith("render350"):
        img = _page_image(doc, 0, 350, native=False)
    else:
        img = _page_image(doc, 0, 350, native=True)
    if variant.startswith("tilt2"):
        img = preprocess.rotate(img, 2.0)
    angle = 0.0
    if variant.endswith("_old"):
        import cv2
        img = cv2.fastNlMeansDenoising(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), h=10)
    if variant.endswith("_clean"):
        img, angle = preprocess.clean(img)
    return img, angle


def main():
    import fitz
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--backend", default="")
    ap.add_argument("--proofread", action="store_true", help="also run the Gemma proofreader")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    truth = (REAL / "truth.md").read_text(encoding="utf-8")
    doc = fitz.open(str(page_pdf(a.out)))
    t0 = time.time()
    parser = indicocr.load(a.backend)
    print(f"loaded {parser.backend} in {time.time() - t0:.0f}s", flush=True)
    proof = None
    if a.proofread:
        from punarnava import proofread
        proof = proofread.load()
    results = json.loads((a.out / "results.json").read_text()) if (a.out / "results.json").exists() else {}
    try:
        for v in a.variants.split(","):
            img, angle = image_for(v, doc)
            path = a.out / f"{v}.png"
            imwrite(path, img)
            t = time.time()
            page = parser.parse(str(path))
            secs = time.time() - t
            md = blocks_to_markdown(page)
            (a.out / f"{v}.md").write_text(md, encoding="utf-8")
            (a.out / f"{v}.json").write_text(json.dumps(page, ensure_ascii=False, indent=1), encoding="utf-8")
            s = score.score(md, truth)
            labels = sorted({b.get("label") for b in page.get("blocks", [])})
            r = {"backend": parser.backend, "seconds": round(secs, 1), "deskew_angle": angle,
                 "size": list(img.shape[:2]), "blocks": len(page.get("blocks", [])), "labels": labels,
                 **{k: s[k] for k in ("cer", "char_errors", "aer", "akshara_errors", "wer", "word_errors")},
                 "diffs": s["diffs"]}
            if proof:
                t = time.time()
                log = proof.proofread_page(page, str(path))
                r["proofread_seconds"] = round(time.time() - t, 1)
                md2 = blocks_to_markdown(page)
                (a.out / f"{v}.proofread.md").write_text(md2, encoding="utf-8")
                (a.out / f"{v}.proofread_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1),
                                                                encoding="utf-8")
                s2 = score.score(md2, truth)
                r["proofread"] = {k: s2[k] for k in ("cer", "char_errors", "aer", "wer", "diffs")}
                r["proofread"]["accepted"] = sum(1 for e in log if e["status"] == "accepted")
                r["proofread"]["rejected"] = sum(1 for e in log if e["status"] != "accepted")
            results[f"{v}@{parser.backend}{'+proof' if proof else ''}"] = r
            (a.out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            extra = f"  proofread CER {r['proofread']['cer']:.2%} (+{r['proofread_seconds']}s)" if proof else ""
            print(f"{v}: CER {s['cer']:.2%} ({s['char_errors']})  AER {s['aer']:.2%}  WER {s['wer']:.1%}  "
                  f"{secs:.0f}s  angle {angle}  blocks {r['blocks']} {labels}{extra}", flush=True)
    finally:
        parser.close()
        if proof:
            proof.close()


if __name__ == "__main__":
    main()
