#!/usr/bin/env python3
"""Does reading with 8-bit drafts (PUNARNAVA_OCR_SPECULATE=1) give the original model's exact text,
and how much faster is it?

  python scripts/bench_speculate.py <book dir> [--pages 5,10] [--plain]

Reads <book>/images/pNNNN.png with the original model + drafts and compares every block's text
with the original-only reading already saved in <book>/json/pNNNN.json. --plain re-reads with
the original only (to time it on this machine now).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book", type=Path)
    ap.add_argument("--pages", default="")
    ap.add_argument("--plain", action="store_true")
    a = ap.parse_args()
    if not a.plain:
        os.environ["PUNARNAVA_OCR_SPECULATE"] = "1"
    from punarnava import indicocr
    t = time.time()
    parser = indicocr.load("original")
    print(f"loaded {parser.backend} in {time.time() - t:.0f}s", flush=True)
    imgs = sorted((a.book / "images").glob("p*.png"))
    if a.pages:
        want = {int(x) for x in a.pages.split(",")}
        imgs = [i for i in imgs if int(i.stem[1:]) in want]
    same = diff = 0
    total = 0.0
    try:
        for img in imgs:
            ref = json.loads((a.book / "json" / f"{img.stem}.json").read_text(encoding="utf-8"))
            t = time.time()
            page = parser.parse(str(img))
            secs = time.time() - t
            total += secs
            old = [b.get("text", "") for b in ref.get("blocks", [])]
            new = [b.get("text", "") for b in page.get("blocks", [])]
            n_same = sum(x == y for x, y in zip(old, new)) if len(old) == len(new) else 0
            same += n_same
            diff += max(len(old), len(new)) - n_same
            print(f"{img.stem}: {secs:6.0f}s  blocks identical {n_same}/{max(len(old), len(new))}", flush=True)
            for x, y in zip(old, new):
                if x != y:
                    print("   original:", x[:200].replace("\n", " / "))
                    print("   drafted :", y[:200].replace("\n", " / "))
    finally:
        st = getattr(parser, "stats", {})
        parser.close()
    print(f"total {total:.0f}s for {len(imgs)} pages; blocks identical {same}, different {diff}")
    if st.get("proposed"):
        print(f"draft tokens accepted {st['accepted']}/{st['proposed']}; drafting {st['draft_s']:.0f}s, "
              f"checking {st['check_s']:.0f}s")


if __name__ == "__main__":
    main()
