#!/usr/bin/env python3
"""Time and score an IndicOCR backend on page images.

  python scripts/bench_ocr.py gguf     out/bench page1.png page2.png ...
  python scripts/bench_ocr.py original out/bench page1.png ...

Writes out/bench/<backend>/<page>.md and timing.json. Score afterwards with
  python -m punarnava score out/bench/<backend>/<page>.md tests/real_page/truth.md
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from punarnava import indicocr                    # noqa: E402
from punarnava.ocr import blocks_to_markdown      # noqa: E402


def main():
    backend, out, *images = sys.argv[1:]
    out = Path(out) / backend
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    parser = indicocr.load(backend)
    timing = {"load_seconds": round(time.time() - t0, 1), "pages": {}}
    print(f"{backend}: loaded in {timing['load_seconds']}s", flush=True)
    try:
        for img in images:
            name = Path(img).parent.parent.name + "_" + Path(img).stem
            t = time.time()
            page = parser.parse(img)
            secs = round(time.time() - t, 1)
            (out / f"{name}.md").write_text(blocks_to_markdown(page), encoding="utf-8")
            timing["pages"][name] = secs
            print(f"{backend}: {name} {secs}s", flush=True)
    finally:
        parser.close()
    (out / "timing.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
