"""Count Telugu word forms in a big text file read from stdin (e.g. xz -dc te.txt.xz | python scripts/count_words.py out.tsv).
Writes word<TAB>count for forms seen at least twice."""
import sys
from collections import Counter
import regex

W = regex.compile(r"[ఀ-౿‌‍]+")
c = Counter()
n = 0
for line in sys.stdin.buffer:
    c.update(W.findall(line.decode("utf-8", "ignore")))
    n += 1
    if n % 2_000_000 == 0:
        if len(c) > 8_000_000:          # keep memory bounded: drop forms seen once so far
            c = Counter({w: k for w, k in c.items() if k > 1})
        print(n, len(c), file=sys.stderr, flush=True)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    for w, k in c.most_common():
        if k < 2:
            break
        f.write(f"{w}\t{k}\n")
print("done", n, len(c), file=sys.stderr)
