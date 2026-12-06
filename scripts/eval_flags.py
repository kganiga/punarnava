"""How well does flagging point at the real OCR errors on a page with an answer key?

  python scripts/eval_flags.py ocr_page.md answer_key.md

Recall: of the words the OCR got wrong, how many did we flag (high / any)?
Noise:  how many flags were on words the OCR actually got right?
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from punarnava import autofix, flagging, score, telugu  # noqa: E402
from punarnava.lexicon import Lexicon  # noqa: E402
from punarnava.dictionary import Dictionary  # noqa: E402


def evaluate(ocr_text: str, truth_text: str, lex: Lexicon, dic=None) -> dict:
    pages, _ = autofix.autofix_book([ocr_text])
    text = "\n\n".join(pages[0])
    s = score.score(text, truth_text)
    flags = flagging.flag_book(pages, lex, dic)

    wrong = set()
    for d in s["diffs"]:
        for w in d["ocr"].split():
            w = telugu.key(w.strip(".,;:()'\"‘’“”"))
            if any(telugu.is_telugu_char(c) for c in w):
                wrong.add(w)
    fkeys = {telugu.key(f.word): f for f in flags}

    def hit(w, high_only):
        return any((w in k or k in w) and (not high_only or f.priority == "high")
                   for k, f in fkeys.items() if k)

    caught_high = sorted(w for w in wrong if hit(w, True))
    caught_any = sorted(w for w in wrong if hit(w, False))
    noise = [f for f in flags if not any(telugu.key(f.word) in w or w in telugu.key(f.word) for w in wrong)]
    return {"score": s, "flags": flags, "wrong": sorted(wrong), "caught_high": caught_high,
            "caught_any": caught_any, "missed": sorted(set(wrong) - set(caught_any)),
            "noise": noise}


if __name__ == "__main__":
    r = evaluate(Path(sys.argv[1]).read_text(encoding="utf-8"),
                 Path(sys.argv[2]).read_text(encoding="utf-8"), Lexicon(), Dictionary())
    s = r["score"]
    print(f"OCR: AER {s['aer']:.1%}, WER {s['wer']:.1%} ({s['word_errors']} of {s['words']} words wrong)")
    print(f"Flags: {len(r['flags'])} ({sum(f.priority == 'high' for f in r['flags'])} high)")
    print(f"Wrong words flagged high: {len(r['caught_high'])}/{len(r['wrong'])}  {r['caught_high']}")
    print(f"Wrong words flagged at all: {len(r['caught_any'])}/{len(r['wrong'])}")
    print(f"Missed: {r['missed']}")
    print("Flags on real errors (with suggestions):")
    for f in r["flags"]:
        if f not in r["noise"]:
            print(f"   {f.priority:4} {f.reason:13} {f.word}  ->  {f.suggestions[:3]}")
    print(f"False alarms (correct words flagged): {len(r['noise'])}")
    for f in r["noise"]:
        print(f"   {f.priority:4} {f.reason:13} {f.word}  {f.suggestions[:2]}")
