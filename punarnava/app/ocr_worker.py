"""Reads a book in its own process, so the app can stop it at once (Stop now) without waiting
for the page to finish. Started by Api._run_ocr; reports progress as JSON lines on stdout.

  python -m punarnava.app.ocr_worker <book dir> '<options json>'

Stopping after the current page: the app creates <book>/.stop. Stopping now: the app ends this
process (and the llama-server it may have started). Every page file is written atomically, with
the page's JSON last, so a page cut off mid-way is simply read again next time.
"""
import json
import sys
from pathlib import Path


def main():
    book, opts = Path(sys.argv[1]), json.loads(sys.argv[2] if len(sys.argv) > 2 else "{}")
    sys.stdout.reconfigure(encoding="utf-8")
    from .. import ocr
    stop = book / ".stop"

    def report(done, total, msg):
        print(json.dumps({"done": done, "total": total, "msg": msg}, ensure_ascii=False), flush=True)

    ocr.ocr_pdf(book / "source.pdf", book, pages=opts.get("pages", ""), dpi=int(opts.get("dpi", ocr.DPI)),
                clean=not opts.get("no_clean", False), progress=report, should_stop=stop.exists,
                proofread=opts.get("proofread"), text_layer=not opts.get("no_text_layer", False))


if __name__ == "__main__":
    main()
