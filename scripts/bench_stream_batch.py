#!/usr/bin/env python3
"""Does reading one block at a time (so the app can show each paragraph as it is read) change the
text or the speed of the original IndicOCR backend? Runs the real test page the same way as
scripts/eval_real_page.py (variant native_clean) with the recognizer's batch_size at 8 (default)
and at 1, and scores both against truth.md.

  python scripts/bench_stream_batch.py out/bench_stream
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import eval_real_page as ev  # noqa: E402
from punarnava import indicocr, score  # noqa: E402
from punarnava.imageio import imwrite  # noqa: E402
from punarnava.ocr import blocks_to_markdown  # noqa: E402


def main(out: Path, variant: str = "native_clean"):
    import fitz
    out.mkdir(parents=True, exist_ok=True)
    truth = (ev.REAL / "truth.md").read_text(encoding="utf-8")
    img, _ = ev.image_for(variant, fitz.open(str(ev.page_pdf(out))))
    path = out / f"{variant}.png"
    imwrite(path, img)
    parser = indicocr.load("original")
    hf = parser._p.recognizer.backend
    results = {}
    for bs in (8, 1, 8):                      # 8 twice: the first run also warms up
        hf.batch_size = bs
        t = time.time()
        page = parser.parse(str(path))
        secs = time.time() - t
        text = blocks_to_markdown(page)
        key = f"batch{bs}" + ("_again" if f"batch{bs}" in results else "")
        s = score.score(text, truth)
        results[key] = {"seconds": round(secs, 1), "cer": s["cer"], "char_errors": s["char_errors"], "text": text}
        print(key, results[key]["seconds"], "s  CER", s["cer"], f"({s['char_errors']} chars)", flush=True)
    same = results["batch1"]["text"] == results["batch8_again"]["text"]
    print("identical text:", same)
    (out / "results.json").write_text(json.dumps({**results, "identical": same}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out/bench_stream"))
