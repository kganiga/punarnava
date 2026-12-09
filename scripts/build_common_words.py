#!/usr/bin/env python3
"""Build data/lexicon/te_common.u64: Telugu word forms common enough to trust in Review.

  python scripts/build_common_words.py LEIPZIG_WORDS... --cc100 te_cc100_counts.tsv

Inputs (downloaded by hand, once):
  * Leipzig Corpora Collection, Telugu (CC BY 4.0, https://wortschatz.uni-leipzig.de):
    tel_community_2017, tel_newscrawl_2011_300K, tel_wikipedia_2021_300K; their *-words.txt
    files (id, word, count).
  * CC-100 Telugu (data.statmt.org/cc-100/te.txt.xz), counted into word<TAB>count with
    scripts/count_words.py.
A form is kept when Leipzig has it 3+ times AND CC-100 has it 10+ times (typos rarely repeat in
two independent corpora), and it is not one OCR letter-swap (ప/వ, ా/ు ...) away from a word that
CC-100 has 20+ times more often (వెడితే next to పెడితే): such a form is more likely a misread.

Measured on a 30-page book (300 planted one-letter misreads, scratch evaluation of 2026-12-09):
words sent to Review 27.4% -> 14.4%; misreads still caught 98% -> 97% (the extra misses are
misreads that are themselves real, common words: వేయకపోతే, నచ్చేది).
"""
import argparse
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from punarnava import corpus, telugu  # noqa: E402

PAIRS = [("ప", "వ"), ("చ", "వ"), ("న", "వ"), ("క", "త"), ("త", "ల"), ("మ", "య"), ("ద", "ధ"), ("న", "స"),
         ("ా", "ు"), ("ె", "ే"), ("ి", "ీ"), ("ొ", "ో"), ("బ", "ఐ"), ("ష", "ప"), ("చ", "ప"), ("గ", "స")]
CONF: dict[str, set] = {}
for a, b in PAIRS:
    CONF.setdefault(a, set()).add(b)
    CONF.setdefault(b, set()).add(a)


def read_counts(path: Path, min_count: int) -> dict:
    d: dict = {}
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3:
                parts = [parts[1], parts[-1]]
            if len(parts) != 2 or not parts[1].isdigit() or int(parts[1]) < min_count:
                continue
            k = telugu.key(unicodedata.normalize("NFC", parts[0]))
            if telugu.regex.fullmatch(r"\p{Telugu}+", k):
                d[k] = d.get(k, 0) + int(parts[1])
    return d


def suspicious(k: str, cc: dict) -> bool:
    c = cc.get(k, 0)
    for i, ch in enumerate(k):
        for alt in CONF.get(ch, ()):
            if cc.get(k[:i] + alt + k[i + 1:], 0) >= 20 * max(c, 1):
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("leipzig", nargs="+", type=Path)
    ap.add_argument("--cc100", type=Path, required=True)
    ap.add_argument("--min-leipzig", type=int, default=3)
    ap.add_argument("--min-cc100", type=int, default=10)
    a = ap.parse_args()
    lz: dict = {}
    for p in a.leipzig:
        for k, v in read_counts(p, 1).items():
            lz[k] = lz.get(k, 0) + v
    cc = read_counts(a.cc100, 2)
    keep = [k for k, v in lz.items() if v >= a.min_leipzig and cc.get(k, 0) >= a.min_cc100
            and not suspicious(k, cc)]
    print(f"{corpus.build(keep, corpus.COMMON):,} common word forms -> {corpus.COMMON}")


if __name__ == "__main__":
    main()
