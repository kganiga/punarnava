"""Measure OCR accuracy against a hand-checked answer key.

  python -m punarnava score out/book1/text/p0005.md tests/real_page/truth.md

Metrics (lower is better):
  CER  character error rate: Unicode code-point edits / code points in the answer key
       (spaces ignored; the usual OCR "CER")
  AER  akshara error rate: edits needed / aksharas in the answer key (spaces ignored)
  WER  word error rate: word edits / words in the answer key
Plus the list of words that differ, so you can see *what kind* of mistakes the OCR makes.
ZWJ/ZWNJ are ignored by default: they change only how a conjunct is drawn, not the text.
"""
import difflib
import unicodedata

import regex

from . import telugu


def prepare(text: str, keep_joiners: bool = False) -> str:
    text = unicodedata.normalize("NFC", text)
    text = regex.sub(r"^#+\s*", "", text, flags=regex.M)        # markdown headings
    text = text.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    if not keep_joiners:
        text = text.replace("‌", "").replace("‍", "")
    return regex.sub(r"\s+", " ", text).strip()


def _levenshtein(a: list, b: list) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def score(ocr_text: str, truth_text: str, keep_joiners: bool = False) -> dict:
    o, t = prepare(ocr_text, keep_joiners), prepare(truth_text, keep_joiners)
    og = [g for g in telugu.graphemes(o) if not g.isspace()]
    tg = [g for g in telugu.graphemes(t) if not g.isspace()]
    ow, tw = o.split(), t.split()
    akshara_edits = _levenshtein(og, tg)
    oc, tc = [c for c in o if not c.isspace()], [c for c in t if not c.isspace()]
    char_edits = _levenshtein(oc, tc)
    word_edits = _levenshtein(ow, tw)

    diffs = []
    sm = difflib.SequenceMatcher(a=tw, b=ow, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal":
            diffs.append({"op": op, "truth": " ".join(tw[i1:i2]), "ocr": " ".join(ow[j1:j2])})
    return {
        "chars": len(tc), "char_errors": char_edits,
        "cer": round(char_edits / max(1, len(tc)), 4),
        "aksharas": len(tg), "words": len(tw),
        "akshara_errors": akshara_edits, "word_errors": word_edits,
        "aer": round(akshara_edits / max(1, len(tg)), 4),
        "wer": round(word_edits / max(1, len(tw)), 4),
        "diffs": diffs,
    }


def report(s: dict, max_diffs: int = 40) -> str:
    lines = [
        f"Characters: {s['chars']}   Aksharas: {s['aksharas']}   Words: {s['words']}",
        f"CER (character error rate): {s['cer']:.2%}  ({s['char_errors']} edits)",
        f"AER (akshara error rate): {s['aer']:.1%}  ({s['akshara_errors']} edits)",
        f"WER (word error rate):    {s['wer']:.1%}  ({s['word_errors']} words to fix)",
        "",
        "Differences (answer key  →  OCR):",
    ]
    for d in s["diffs"][:max_diffs]:
        lines.append(f"  {d['truth'] or '∅'}  →  {d['ocr'] or '∅'}")
    if len(s["diffs"]) > max_diffs:
        lines.append(f"  … {len(s['diffs']) - max_diffs} more")
    return "\n".join(lines)
