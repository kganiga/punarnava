"""Build a word list from any Telugu text (a corpus, or your own clean books).

  python scripts/build_wordlist.py corpus.txt data/lexicon/base/te_wiki.txt --min-count 3

Keeps Telugu-only words seen at least --min-count times, so one-off typos in the
corpus don't sneak in. Real text has the inflected forms (verbs especially) that
dictionaries lack, which is what cuts false alarms.
"""
import argparse
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import regex

WORD = regex.compile(r"[ఀ-౿‌‍]+")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus", type=Path, nargs="+")
    ap.add_argument("out", type=Path)
    ap.add_argument("--min-count", type=int, default=3)
    a = ap.parse_args()
    counts = Counter()
    for f in a.corpus:
        with f.open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                counts.update(WORD.findall(unicodedata.normalize("NFC", line)))
    words = sorted(w for w, n in counts.items()
                   if n >= a.min_count and len(regex.findall(r"\X", w)) >= 2
                   and unicodedata.category(w[0]) not in ("Mn", "Mc"))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(words) + "\n", encoding="utf-8")
    print(f"{len(words)} words -> {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
