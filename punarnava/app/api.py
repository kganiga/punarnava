"""Backend for the desktop app. Every public method is callable from the UI.

Library layout (default ~/Punarnava, override with PUNARNAVA_HOME):
  books/<id>/book.json     title, author, created
  books/<id>/source.pdf    copy of the scanned PDF
  books/<id>/images|json|text|clean/...   pipeline outputs (see cli.py)
  books/<id>/review.json   your decisions per flag
"""
import base64
import json
import os
import platform
import shutil
import subprocess
import threading
import time
import traceback
import unicodedata
from pathlib import Path

import regex

from .. import autofix, bookmeta, flagging, publish, telugu, wordbox
from ..dictionary import Dictionary, spellcheck
from ..imageio import imread
from ..lexicon import Lexicon

WORD_EDGE = r"(?<![\w‌‍])({})(?![\w‌‍])"


def library_root() -> Path:
    root = Path(os.environ.get("PUNARNAVA_HOME", Path.home() / "Punarnava")) / "books"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _slug(title: str) -> str:
    base = regex.sub(r"[^\w]+", "-", title).strip("-")[:40] or "book"
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{base}"


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.running = False
        self.kind = self.book = ""
        self.done, self.total = 0, 0
        self.message, self.error = "", ""
        self.log: list[str] = []
        self.stop = False

    def report(self, done, total, msg):
        self.done, self.total, self.message = done, total, msg
        self.log.append(time.strftime("%H:%M:%S ") + msg)
        self.log = self.log[-200:]

    def snapshot(self):
        return {k: getattr(self, k) for k in
                ("running", "kind", "book", "done", "total", "message", "error")} | {"log": self.log[-30:]}


class Api:
    def __init__(self):
        self.job = Job()
        self.window = None          # set by the desktop launcher (for file dialogs)
        self.dic = Dictionary()
        self.dic.build_in_background()
        self._counts_cache: dict[str, tuple[float, dict]] = {}

    # ---------------- library ----------------

    def _book(self, book_id: str) -> Path:
        p = library_root() / book_id
        if not (p / "book.json").exists() or ".." in book_id:
            raise ValueError(f"No such book: {book_id}")
        return p

    def list_books(self):
        books = []
        for d in sorted(library_root().iterdir(), reverse=True):
            if (d / "book.json").exists():
                books.append(self._summary(d))
        return books

    def pick_pdf(self):
        """Native file dialog (desktop window only). Returns a path or None."""
        if not self.window:
            return None
        import webview
        res = self.window.create_file_dialog(webview.OPEN_DIALOG,
                                             file_types=("PDF files (*.pdf)",))
        return res[0] if res else None

    def suggest_metadata(self, pdf_path: str):
        """Title/author guesses for a PDF about to be added: PDF metadata, then file name."""
        src = Path((pdf_path or "").strip().strip('"'))
        if not src.is_file() or src.suffix.lower() != ".pdf":
            return None
        return bookmeta.suggest(src)

    def metadata_options(self, book_id: str):
        """Guesses for a book already in the library, now including its OCR'd title page."""
        d = self._book(book_id)
        meta = _read_json(d / "book.json", {})
        return bookmeta.suggest(d / "source.pdf", d, Path(meta.get("original", "")).name)

    def add_book(self, pdf_path: str, title: str, author: str = ""):
        src = Path(pdf_path.strip().strip('"'))
        if not src.is_file() or src.suffix.lower() != ".pdf":
            raise ValueError(f"Not a PDF file: {src}")
        if not title.strip():
            title = bookmeta.suggest(src).get("title") or src.stem
        d = library_root() / _slug(title)
        d.mkdir(parents=True)
        shutil.copy2(src, d / "source.pdf")
        _write_json(d / "book.json", {"title": title, "author": author.strip(),
                                      "original": str(src), "created": time.time()})
        return self._summary(d)

    def update_book(self, book_id: str, title: str, author: str):
        d = self._book(book_id)
        meta = _read_json(d / "book.json", {})
        meta.update(title=title.strip() or meta.get("title", ""), author=author.strip())
        _write_json(d / "book.json", meta)
        return self._summary(d)

    def _page_count(self, d: Path) -> int:
        cache = d / ".pages"
        if cache.exists():
            return int(cache.read_text())
        try:                # book pages, not PDF pages: two-page spreads count as two
            from .. import ocr
            n = len(ocr.page_plan(d / "source.pdf", d))
        except Exception:
            n = len(list((d / "text").glob("p*.md")))
        cache.write_text(str(n))
        return n

    def _summary(self, d: Path) -> dict:
        meta = _read_json(d / "book.json", {})
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        review = _read_json(d / "review.json", {})
        open_flags = [f for f in flags if f["id"] not in review]
        return {
            "id": d.name, "title": meta.get("title", d.name), "author": meta.get("author", ""),
            "pages": self._page_count(d),
            "ocr_done": len(list((d / "json").glob("p*.json"))) or len(list((d / "text").glob("p*.md"))),
            "cleaned": (d / "clean").exists(),
            "flagged": (d / "flags.json").exists(),
            "flags_total": len(flags),
            "flags_open": len(open_flags),
            "high_open": sum(f["priority"] == "high" for f in open_flags),
            "approved": (d / ".approved").exists(),
            "epub": (d / "book.epub").exists(),
            "pdf": (d / "book.pdf").exists(),
            "busy": self.job.running and self.job.book == d.name,
        }

    def book(self, book_id: str):
        d = self._book(book_id)
        s = self._summary(d)
        s["timing"] = _read_json(d / "timing.json", [])
        s["autofix_log"] = _read_json(d / "autofix_log.json", [])[:300]
        s["lexicon"] = Lexicon().stats()
        return s

    # ---------------- jobs ----------------

    def job_status(self):
        return self.job.snapshot()

    def stop_job(self):
        self.job.stop = True
        return True

    def start_job(self, book_id: str, kind: str, options: dict | None = None):
        options = options or {}
        d = self._book(book_id)
        with self.job.lock:
            if self.job.running:
                raise RuntimeError(f"Busy: {self.job.kind} is still running")
            self.job.reset()
            self.job.running, self.job.kind, self.job.book = True, kind, book_id
        target = {"ocr": self._run_ocr, "autofix": self._run_autofix, "flag": self._run_flag,
                  "finish": self._run_finish, "publish": self._run_publish}[kind]
        threading.Thread(target=self._guard, args=(target, d, options), daemon=True).start()
        return True

    def _guard(self, fn, d, options):
        try:
            fn(d, options)
        except Exception as e:  # surface every failure in the UI
            self.job.error = f"{type(e).__name__}: {e}"
            self.job.log.append(traceback.format_exc()[-1500:])
        finally:
            self.job.running = False

    def _run_ocr(self, d: Path, o: dict):
        from .. import ocr
        ocr.ocr_pdf(d / "source.pdf", d, pages=o.get("pages", ""), dpi=int(o.get("dpi", 300)),
                    clean=not o.get("no_clean", False), progress=self.job.report,
                    should_stop=lambda: self.job.stop)

    def _clean_pages(self, d: Path) -> list[list[str]]:
        files = sorted((d / "clean").glob("p*.md"))
        return [[p.strip() for p in f.read_text(encoding="utf-8").split("\n\n") if p.strip()]
                for f in files]

    def _write_clean(self, d: Path, page_no: int, paras: list[str]):
        f = sorted((d / "clean").glob("p*.md"))[page_no - 1]
        f.write_text("\n\n".join(paras) + "\n", encoding="utf-8")

    def _run_autofix(self, d: Path, o: dict):
        files = sorted((d / "text").glob("p*.md"))
        if not files:
            raise RuntimeError("Run OCR first")
        if (d / "clean").exists() and not o.get("overwrite"):
            raise RuntimeError("Already cleaned. Re-running would discard review fixes; "
                               "confirm overwrite in the app.")
        self.job.report(0, 1, f"Cleaning {len(files)} pages...")
        pages, log = autofix.autofix_book([f.read_text(encoding="utf-8") for f in files])
        shutil.rmtree(d / "clean", ignore_errors=True)
        (d / "clean").mkdir()
        for f, paras in zip(files, pages):
            (d / "clean" / f.name).write_text("\n\n".join(paras) + "\n", encoding="utf-8")
        _write_json(d / "autofix_log.json", log.entries)
        for stale in ("flags.json", "review.json", ".approved"):
            (d / stale).unlink(missing_ok=True)
        self.job.report(1, 1, f"Cleaned. {len(log.entries)} changes logged.")

    def _run_flag(self, d: Path, o: dict):
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Run auto-fix first")
        self.job.report(0, 1, "Finding words to review...")
        self.dic.ready.wait(timeout=60)
        flags = flagging.flag_book(pages, Lexicon(), self.dic)
        s = flagging.summary(flags, pages)
        _write_json(d / "flags.json", {"summary": s, "flags": flagging.to_json(flags)})
        (d / "review.json").unlink(missing_ok=True)
        self.job.report(1, 1, f"{s['flags']} words to review ({s['high']} high priority) "
                              f"out of {s['words']}.")

    def _run_finish(self, d: Path, o: dict):
        """Trust every word that is not still flagged-and-open."""
        pages = self._clean_pages(d)
        review = _read_json(d / "review.json", {})
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        still_open = {f["word"] for f in flags if f["id"] not in review}
        words = {w for paras in pages for p in paras for w in telugu.words(p)} - still_open
        added = self.dic.add_approved(words)
        (d / ".approved").write_text(str(len(added)))
        self.job.report(1, 1, f"Lexicon learned {len(added)} new words from this book.")

    def _run_publish(self, d: Path, o: dict):
        meta = _read_json(d / "book.json", {})
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Nothing to publish yet")
        md = publish.assemble(pages, meta.get("title", ""), meta.get("author", ""))
        (d / "book.md").write_text(md, encoding="utf-8")
        steps = [s for s in ("epub", "pdf") if o.get(s, True)]
        for i, s in enumerate(steps):
            self.job.report(i, len(steps), f"Making {s.upper()}...")
            if s == "epub":
                publish.to_epub(d / "book.md", d / "book.epub")
            else:
                publish.to_pdf(d / "book.md", d / "book.pdf", o.get("page_size", "a5"))
        self.job.report(len(steps), len(steps), "Published: " + ", ".join(s.upper() for s in steps))

    # ---------------- review ----------------

    def review_list(self, book_id: str, show: str = "open"):
        d = self._book(book_id)
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        review = _read_json(d / "review.json", {})
        order = {"high": 0, "low": 1}
        out = []
        for f in sorted(flags, key=lambda f: (order[f["priority"]], f["page"], f["para"], f["start"])):
            dec = review.get(f["id"])
            if show == "open" and dec:
                continue
            out.append(f | {"decision": dec})
        return out

    def review_item(self, book_id: str, flag_id: str):
        d = self._book(book_id)
        flags = {f["id"]: f for f in _read_json(d / "flags.json", {}).get("flags", [])}
        f = flags[flag_id]
        pages = self._clean_pages(d)
        para = pages[f["page"] - 1][f["para"]] if f["para"] < len(pages[f["page"] - 1]) else ""
        counts = _book_counts(self, d)
        scan = self._scan(d, f["page"], f["word"], para, f["start"])
        return f | {"paragraph": para, "crop": scan["crop"] if scan else None, "scan": scan,
                    "count": sum(x["word"] == f["word"] for x in flags.values()),
                    "tokens": spellcheck(para, self.dic, counts) if para else [],
                    "lookup": self.dic.lookup(f["word"], counts)}

    def _scan(self, d: Path, page: int, word: str, para: str, start: int = -1, pad: int = 40,
              have=None):
        """Crop of the scan around the block holding the word, with the word's box.

        Coordinates are page-image pixels; `rect` is the crop's place on the page, so the UI
        can draw the word box on the crop or on the whole page."""
        def blocks_of(n):
            return _read_json(d / "json" / f"p{n:04d}.json", {}).get("blocks", [])

        page_no = page                                    # a paragraph may continue on the next page
        if not wordbox.pick_block(blocks_of(page), word, para)[1] and                 wordbox.pick_block(blocks_of(page + 1), word, para)[1]:
            page_no = page + 1
        img_path = d / "images" / f"p{page_no:04d}.png"
        img = imread(img_path) if img_path.exists() else None
        if img is None:
            return None
        loc = wordbox.locate(img, blocks_of(page_no), word, para, start)
        H, W = img.shape[:2]
        if loc:
            x0, y0, x1, y1 = loc["block"]
            rect = [max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)]
        else:
            rect = [0, 0, W, H]
        return {"page": page_no, "size": [W, H], "rect": rect,
                "box": loc["box"] if loc else None, "line": loc["line"] if loc else None,
                "exact": bool(loc and loc["exact"]),
                "crop": None if have is True or have == rect else _encode_img(img[rect[1]:rect[3], rect[0]:rect[2]])}

    def word_box(self, book_id: str, page: int, para: int, start: int, word: str, have=None):
        """Box of any word of a paragraph (clicked in review or compare). `have`: the crop rect
        the UI already shows (the image is not resent if it is unchanged), or true for no image."""
        d = self._book(book_id)
        files = [f for f in _text_files(d) if f.stem == f"p{page:04d}"]   # clean text, else raw
        paras = [p.strip() for p in files[0].read_text(encoding="utf-8").split("\n\n")
                 if p.strip()] if files else []
        text = paras[para] if 0 <= para < len(paras) else ""
        return self._scan(d, page, word, text, start, have=have)

    def _crop(self, d: Path, f: dict, para: str):
        """Crop of the scan around the block containing the word (falls back to the page)."""
        word = f["word"]
        for page_no in (f["page"], f["page"] + 1):        # paragraph may continue on next page
            img_path = d / "images" / f"p{page_no:04d}.png"
            if not img_path.exists():
                continue
            blocks = _read_json(d / "json" / f"p{page_no:04d}.json", {}).get("blocks", [])
            ctx = set(telugu.words(para))
            best, score = None, -1
            for b in blocks:
                text = unicodedata.normalize("NFC", b.get("text") or "")
                if word in text:
                    s = len(ctx & set(telugu.words(text)))
                    if s > score:
                        best, score = b, s
            if best is None and page_no != f["page"]:
                continue
            return _encode_crop(img_path, best["bbox_xyxy"] if best else None)
        return None

    def review_decide(self, book_id: str, flag_id: str, action: str,
                      value: str = "", all_occurrences: bool = False):
        """action: 'approve' (word is correct), 'fix' (replace with value), 'skip'."""
        d = self._book(book_id)
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        byid = {f["id"]: f for f in flags}
        f = byid[flag_id]
        review = _read_json(d / "review.json", {})
        lex = self.dic.lex                 # one shared lexicon, so every screen sees the same state
        word = f["word"]
        value = unicodedata.normalize("NFC", value.strip())

        if action == "approve":
            self.dic.add_approved([word])
            targets = [x for x in flags if x["word"] == word]      # same word everywhere is fine
        elif action == "fix":
            if not value:
                raise ValueError("Type the correct text")
            if all_occurrences:
                self._replace_everywhere(d, word, value)
                targets = [x for x in flags if x["word"] == word]
            else:
                self._replace_one(d, f, value)
                targets = [f]
            lex.add_correction(word, value)
            self.dic.add_approved([w for w in value.split() if w])
        elif action == "skip":
            targets = [x for x in flags if x["word"] == word] if all_occurrences else [f]
        else:
            raise ValueError(action)

        for t in targets:
            if t["id"] not in review or t["id"] == flag_id:
                review[t["id"]] = {"action": action, "value": value, "t": time.time()}
        _write_json(d / "review.json", review)
        ids = [t["id"] for t in targets if review[t["id"]]["action"] == action]
        return {"decided": len(targets), "ids": ids, "summary": self._summary(d)}

    def review_undo(self, book_id: str, flag_id, *more):
        """Reopen decisions (one id or a list). Text fixes stay; the UI restores the paragraph."""
        d = self._book(book_id)
        review = _read_json(d / "review.json", {})
        ids = (flag_id if isinstance(flag_id, list) else [flag_id]) + list(more)
        for i in ids:
            review.pop(i, None)
        _write_json(d / "review.json", review)
        return True

    def save_paragraph(self, book_id: str, page: int, para: int, text: str):
        """Free edit of a whole paragraph from the review screen."""
        d = self._book(book_id)
        pages = self._clean_pages(d)
        paras = pages[page - 1]
        paras[para] = unicodedata.normalize("NFC", text.strip())
        self._write_clean(d, page, paras)
        return True

    def _replace_one(self, d: Path, f: dict, value: str):
        pages = self._clean_pages(d)
        paras = pages[f["page"] - 1]
        text = paras[f["para"]]
        if text[f["start"]:f["end"]] == f["word"]:
            s = f["start"]
        else:   # paragraph changed since flagging: use the nearest occurrence
            hits = [m.start(1) for m in regex.finditer(WORD_EDGE.format(regex.escape(f["word"])), text)]
            if not hits:
                raise ValueError("The word is no longer in this paragraph")
            s = min(hits, key=lambda h: abs(h - f["start"]))
        paras[f["para"]] = text[:s] + value + text[s + len(f["word"]):]
        self._write_clean(d, f["page"], paras)

    def _replace_everywhere(self, d: Path, word: str, value: str):
        pat = regex.compile(WORD_EDGE.format(regex.escape(word)))
        for n, paras in enumerate(self._clean_pages(d), 1):
            new = [pat.sub(value, p) for p in paras]
            if new != paras:
                self._write_clean(d, n, new)

    # ---------------- misc ----------------

    def open_path(self, book_id: str, name: str = ""):
        p = self._book(book_id) / name if name else self._book(book_id)
        if not p.exists():
            raise FileNotFoundError(p)
        if "microsoft" in platform.uname().release.lower():           # WSL -> Windows app
            win = subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True).stdout.strip()
            subprocess.Popen(["explorer.exe", win])
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(p)])
        elif platform.system() == "Windows":
            os.startfile(str(p))  # noqa: S606
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True

    def page_image(self, book_id: str, page: int):
        p = self._book(book_id) / "images" / f"p{page:04d}.png"
        return _encode_crop(p, None) if p.exists() else None


def _encode_img(img, max_w: int = 1400) -> str | None:
    import cv2
    if img is None or not img.size:
        return None
    if img.shape[1] > max_w:
        scale = max_w / img.shape[1]
        img = cv2.resize(img, (max_w, max(1, int(img.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", img)
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None


def _encode_crop(img_path: Path, bbox, max_w: int = 1400) -> str:
    import cv2
    img = imread(img_path)
    if img is None:
        return None
    if bbox:
        h, w = img.shape[:2]
        x0, y0, x1, y1 = [int(v) for v in bbox]
        pad = 25
        img = img[max(0, y0 - pad):min(h, y1 + pad), max(0, x0 - pad):min(w, x1 + pad)]
    if img.shape[1] > max_w:
        scale = max_w / img.shape[1]
        img = cv2.resize(img, (max_w, int(img.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", img)
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None


# ---------------- rich UI endpoints ----------------

def _text_files(d: Path) -> list[Path]:
    files = sorted((d / "clean").glob("p*.md"))
    return files or sorted((d / "text").glob("p*.md"))


def _book_counts(api: "Api", d: Path) -> dict:
    files = _text_files(d)
    stamp = max((f.stat().st_mtime for f in files), default=0) + len(files)
    hit = api._counts_cache.get(d.name)
    if hit and hit[0] == stamp:
        return hit[1]
    from collections import Counter
    c = Counter()
    for f in files:
        c.update(telugu.key(w) for w in telugu.words(f.read_text(encoding="utf-8")))
    api._counts_cache[d.name] = (stamp, dict(c))
    return api._counts_cache[d.name][1]


def _thumb(img_path: Path, width: int):
    import cv2
    img = imread(img_path)
    if img is None:
        return None
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else None


def _live(self, book_id: str, since: int = 0, since_reading: int = 0):
    """Live OCR monitor: page grid, timings, totals, and the most recent page."""
    d = self._book(book_id)
    timing = _read_json(d / "timing.json", [])
    total_pages = self._page_count(d)
    done = sorted(int(p.stem[1:]) for p in (d / "json").glob("p*.json")) or \
        sorted(int(p.stem[1:]) for p in (d / "text").glob("p*.md"))
    latest = timing[-1]["page"] if timing else (done[-1] if done else 0)
    out = {"pages": total_pages, "done": done, "timing": timing[-400:], "latest": latest,
           "job": self.job.snapshot(), "reading": None}
    if self.job.running and self.job.kind == "ocr" and self.job.book == book_id:
        pending = [p for p in (d / "images").glob("p[0-9][0-9][0-9][0-9].png")
                   if not (d / "json" / f"{p.stem}.json").exists()]
        if pending:            # the page being read is the newest image without its text yet
            n = int(max(pending, key=lambda p: p.stat().st_mtime).stem[1:])
            out["reading"] = n
            img = d / "images" / f"p{n:04d}.png"
            out["reading_since"] = img.stat().st_mtime if img.exists() else None
            out["now"] = time.time()
            if n != since_reading:
                out["reading_image"] = _thumb(img, 360)
    if latest and latest != since:
        tf = d / "text" / f"p{latest:04d}.md"
        out["latest_text"] = tf.read_text(encoding="utf-8")[:2500] if tf.exists() else ""
        ip = d / "images" / f"p{latest:04d}.png"
        out["latest_image"] = _thumb(ip, 520) if ip.exists() else None
    counts = _book_counts(self, d)
    out["words"] = sum(counts.values())
    out["unique"] = len(counts)
    out["aksharas"] = sum(len(telugu.graphemes(w)) * n for w, n in counts.items())
    return out


def _stats(self, book_id: str):
    d = self._book(book_id)
    counts = _book_counts(self, d)
    flags = _read_json(d / "flags.json", {})
    review = _read_json(d / "review.json", {})
    actions = {}
    for v in review.values():
        actions[v["action"]] = actions.get(v["action"], 0) + 1
    timing = _read_json(d / "timing.json", [])
    return {
        "words": sum(counts.values()), "unique": len(counts),
        "aksharas": sum(len(telugu.graphemes(w)) * n for w, n in counts.items()),
        "by_reason": flags.get("summary", {}).get("by_reason", {}),
        "flag_rate": flags.get("summary", {}).get("flag_rate", 0),
        "review_actions": actions,
        "avg_seconds": round(sum(t["seconds"] for t in timing) / len(timing), 1) if timing else None,
        "dictionary": self.dic.stats(),
    }


def _lookup(self, word: str, book_id: str = ""):
    counts = _book_counts(self, self._book(book_id)) if book_id else None
    return self.dic.lookup(word, counts)


def _spellcheck(self, book_id: str, page: int, para: int):
    d = self._book(book_id)
    pages = self._clean_pages(d)
    text = pages[page - 1][para]
    return {"text": text, "tokens": spellcheck(text, self.dic, _book_counts(self, d))}


def _compare(self, book_id: str, page: int, by_number: bool = False):
    """Read & compare: scan beside the (clean) text, with dictionary status per word.

    `page` is a position in the list of read pages (the slider), or with by_number=True the
    book page number itself (the live view, where pages can finish out of order)."""
    d = self._book(book_id)
    files = _text_files(d)
    if by_number:
        pos = [i for i, f in enumerate(files) if f.stem == f"p{page:04d}"]
        page = pos[0] + 1 if pos else page
    n = max(1, min(page, len(files))) if files else 0
    out = {"page": n, "pages": len(files), "paragraphs": [], "flags": []}
    if not n:
        return out
    out["number"] = int(files[n - 1].stem[1:])
    counts = _book_counts(self, d)
    text = files[n - 1].read_text(encoding="utf-8")
    for p in [p.strip() for p in text.split("\n\n") if p.strip()]:
        out["paragraphs"].append({"text": p, "tokens": spellcheck(p, self.dic, counts)})
    out["flags"] = [f for f in _read_json(d / "flags.json", {}).get("flags", []) if f["page"] == n]
    review = _read_json(d / "review.json", {})
    for f in out["flags"]:
        f["decision"] = review.get(f["id"])
    ip = d / "images" / f"{files[n - 1].stem}.png"
    out["image"] = _thumb(ip, 1100) if ip.exists() else None
    page_json = _read_json(d / "json" / f"{files[n - 1].stem}.json", {})
    blocks = page_json.get("blocks", [])
    out["size"] = [page_json.get("width"), page_json.get("height")]
    out["blocks"] = [{"rect": b["bbox_xyxy"], "label": b.get("label", "")} for b in blocks
                     if b.get("bbox_xyxy")]
    with_box = [b for b in blocks if b.get("bbox_xyxy")]
    out["para_blocks"] = wordbox.match_paragraphs([p["text"] for p in out["paragraphs"]], with_box)
    out["raw"] = not (d / "clean").exists()
    return out


def _prefs_path() -> Path:
    return library_root().parent / "prefs.json"


def _prefs(self):
    """UI preferences (the desktop window does not keep browser storage between runs)."""
    return _read_json(_prefs_path(), {})


def _set_pref(self, key: str, value):
    p = _read_json(_prefs_path(), {})
    p[key] = value
    _write_json(_prefs_path(), p)
    return p


def _lexicon(self, limit: int = 200):
    lex = self.dic.lex
    recent = []
    if lex.approved_path.exists():
        recent = lex.approved_path.read_text(encoding="utf-8").splitlines()[-limit:][::-1]
    return {"stats": self.dic.stats(), "recent": recent,
            "corrections": [{"wrong": w, "right": r} for w, r in list(lex.corrections.items())[-limit:][::-1]],
            "meanings_folder": str(__import__("punarnava.dictionary", fromlist=["x"]).meanings_root())}


def _approve_word(self, word: str):
    return self.dic.add_approved([unicodedata.normalize("NFC", word.strip())])


Api.live = _live
Api.stats = _stats
Api.lookup = _lookup
Api.spellcheck = _spellcheck
Api.compare = _compare
Api.lexicon = _lexicon
Api.approve_word = _approve_word
Api.prefs = _prefs
Api.set_pref = _set_pref
