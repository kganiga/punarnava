"""Command line.

  python -m punarnava ocr     book.pdf out/book1 [--pages 1-5]   # IndicOCR -> text/, json/, images/
  python -m punarnava autofix out/book1       # out/book1/text/*.md  -> clean/ + autofix_log.json
  python -m punarnava flag    out/book1        # clean/ -> flags.json (+ summary)
  python -m punarnava approve out/book1        # trust every unflagged word of this book
  python -m punarnava report  out/book1        # quality.html: pages to proofread first
  python -m punarnava publish out/book1 --title "..." --author "..."   # -> book.pdf/.epub/.docx/.md/.txt
  python -m punarnava figures out/book1      # crop pictures for pages OCR'd before figure support
  python -m punarnava score   ocr_page.md answer_key.md                # OCR accuracy (AER/WER)

Book folder layout:
  text/p0001.md       raw OCR as Markdown (from `ocr`)
  json/p0001.json     IndicOCR blocks with bbox (review UI crops from these)
  clean/p0001.md      after autofix (one paragraph per blank-line block); review edits these
  autofix_log.json    every line removed or joined, for a quick sanity check
  flags.json          words to review
"""
import argparse
import json
from pathlib import Path

from . import autofix, flagging, publish, telugu
from .lexicon import Lexicon



def _read_pages(folder: Path) -> list[str]:
    files = sorted(folder.glob("p*.md"))
    if not files:
        raise SystemExit(f"No p*.md pages in {folder}")
    return [f.read_text(encoding="utf-8") for f in files], files


def load_clean(book: Path) -> list[list[str]]:
    texts, _ = _read_pages(book / "clean")
    return [[p.strip() for p in t.split("\n\n") if p.strip()] for t in texts]


def cmd_autofix(book: Path):
    texts, files = _read_pages(book / "text")
    from . import corpus
    from .dictionary import Dictionary
    dic = Dictionary()
    known = lambda w: dic.lex.known(w) or any(dic.lex.known(st) for st in telugu.stems(w))  # noqa: E731
    common = (lambda w: corpus.has(w, corpus.COMMON)) if corpus.COMMON.exists() else None
    pages, log = autofix.autofix_book(texts, known, corpus.has, common, strong=dic.strong,
                                      corrections=dic.lex.corrections)
    (book / "clean").mkdir(exist_ok=True)
    for f, paras in zip(files, pages):
        (book / "clean" / f.name).write_text("\n\n".join(paras) + "\n", encoding="utf-8")
    (book / "autofix_log.json").write_text(
        json.dumps(log.entries, ensure_ascii=False, indent=2), encoding="utf-8")
    kinds = {}
    for e in log.entries:
        kinds[e["action"]] = kinds.get(e["action"], 0) + 1
    print(f"{len(files)} pages cleaned. Changes: {kinds or 'none'}")
    print(f"Check {book / 'autofix_log.json'} once per book: nothing is deleted without a record.")


def cmd_flag(book: Path):
    pages = load_clean(book)
    lex = Lexicon()
    log = json.loads((book / "autofix_log.json").read_text(encoding="utf-8")) \
        if (book / "autofix_log.json").exists() else []
    flags = flagging.flag_book(pages, lex, fixed=[e for e in log if e.get("action") == "book_fix"],
                               cut=[e for e in log if e.get("action") == "ocr_loop"])
    s = flagging.summary(flags, pages)
    (book / "flags.json").write_text(json.dumps(
        {"summary": s, "flags": flagging.to_json(flags)}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"{s['words']} words, {s['flags']} flagged ({s['flag_rate']:.1%}), "
          f"{s['high']} high-priority. {s['by_reason']}")
    print(f"Lexicon: {lex.stats()}")


def cmd_report(book: Path):
    from . import report
    meta = json.loads((book / "book.json").read_text(encoding="utf-8")) if (book / "book.json").exists() else {}
    r = report.write(book, load_clean(book), meta.get("title", ""))
    print(f"{r['words']} words; {r['high_open']} high / {r['low_open']} low open. "
          f"Proofread first: pages {r['proofread_first'][:10]}. Auto-clean: {r['autoclean']}")
    print(f"Wrote {book / 'quality.html'}")


def cmd_approve(book: Path):
    """After review: every word left unflagged in the corrected text is trusted from now on."""
    pages = load_clean(book)
    lex = Lexicon()
    flagged = {f.word for f in flagging.flag_book(pages, lex)}
    words = {w for paras in pages for p in paras for w in telugu.words(p)} - flagged
    added = lex.approve(words)
    print(f"Added {len(added)} words to the personal lexicon. {lex.stats()}")
    if flagged:
        print(f"{len(flagged)} flagged words were NOT approved; review them first.")


def cmd_publish(book: Path, title: str, author: str, page_size: str, glossary: bool = True):
    from . import structure
    pages = load_clean(book)
    meta = json.loads((book / "book.json").read_text(encoding="utf-8")) if (book / "book.json").exists() else {}
    pages = structure.mark(pages, structure.resolve(pages, meta.get("structure")))
    r = publish.publish_all(book, pages, title, author, page_size=page_size,
                            glossary=glossary, progress=lambda i, n, m: print(m))
    for k in ("pdf", "epub", "docx", "md", "txt"):
        if k in r:
            print(f"{k.upper():5} {r[k]}")
    print(f"PDF engine: {r.get('pdf_engine')}; glossary words: {r['glossary_words']}; "
          f"missing glyphs: {' '.join(r.get('missing_glyphs') or []) or 'none'}")


def main(argv=None):
    import sys
    for stream in (sys.stdout, sys.stderr):      # Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="punarnava")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("autofix", "flag", "approve", "report"):
        sub.add_parser(name).add_argument("book", type=Path)
    p = sub.add_parser("publish")
    p.add_argument("book", type=Path)
    p.add_argument("--title", required=True)
    p.add_argument("--author", default="")
    p.add_argument("--page-size", default="6x9", help="6x9 (print book, default), a5 or a4")
    p.add_argument("--no-glossary", action="store_true", help="leave out the old-words glossary")
    sub.add_parser("figures", help="crop pictures from pages OCR'd before figure support").add_argument("book", type=Path)
    o = sub.add_parser("ocr", help="PDF -> images/, json/, text/ (resumable)")
    o.add_argument("pdf", type=Path)
    o.add_argument("book", type=Path)
    o.add_argument("--pages", default="", help="e.g. 1-5,9 (default: all)")
    o.add_argument("--dpi", type=int, default=350)
    o.add_argument("--no-clean", action="store_true", help="skip denoise/deskew")
    o.add_argument("--proofread", action="store_true", help="run the optional Gemma proofreader")
    o.add_argument("--no-text-layer", action="store_true",
                   help="OCR every page even when a typed PDF's own text checks out")
    sc = sub.add_parser("score", help="compare an OCR page with a hand-checked answer key")
    sc.add_argument("ocr", type=Path)
    sc.add_argument("truth", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "score":
        from . import score
        r = score.score(a.ocr.read_text(encoding="utf-8"), a.truth.read_text(encoding="utf-8"))
        print(score.report(r))
    elif a.cmd == "ocr":
        from . import ocr
        ocr.ocr_pdf(a.pdf, a.book, a.pages, a.dpi, clean=not a.no_clean,
                    proofread=True if a.proofread else None, text_layer=not a.no_text_layer)
    elif a.cmd == "publish":
        cmd_publish(a.book, a.title, a.author, a.page_size, not a.no_glossary)
    elif a.cmd == "figures":
        from . import figures
        print(f"{figures.backfill(a.book)} pictures saved to {a.book / 'figures'}")
    else:
        {"autofix": cmd_autofix, "flag": cmd_flag, "approve": cmd_approve, "report": cmd_report}[a.cmd](a.book)


if __name__ == "__main__":
    main()
