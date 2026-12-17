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
        self.killed = False
        self.proc = None            # the OCR worker process, while one runs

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

    # ---------------- page selection and printed numbering ----------------

    def set_numbering(self, book_id: str, offset=None):
        """printed page number = book page - offset (None: the book's own page numbers)."""
        d = self._book(book_id)
        meta = _read_json(d / "book.json", {})
        if offset is None or offset == "":
            meta.pop("page_offset", None)
        else:
            meta["page_offset"] = int(offset)
        _write_json(d / "book.json", meta)
        return self._summary(d)

    def detect_numbering(self, book_id: str):
        """Guess the offset from the page numbers OCR found printed on the pages."""
        d = self._book(book_id)
        votes, seen = {}, 0
        digits = str.maketrans("౦౧౨౩౪౫౬౭౮౯", "0123456789")
        for f in sorted((d / "json").glob("p[0-9][0-9][0-9][0-9].json")):
            n = int(f.stem[1:])
            for b in _read_json(f, {}).get("blocks", []):
                if b.get("label") not in ("Page-number", "Folio", "Header", "Footer"):
                    continue
                t = (b.get("text") or "").translate(digits).strip()
                if regex.fullmatch(r"[-–— ]*\d{1,4}[-–— ]*", t):
                    seen += 1
                    off = n - int(regex.sub(r"\D", "", t))
                    votes[off] = votes.get(off, 0) + 1
        if not votes:
            return {"offset": None, "votes": 0, "seen": 0}
        off, v = max(votes.items(), key=lambda kv: kv[1])
        return {"offset": off if v >= 2 and v * 2 >= seen else None, "votes": v, "seen": seen}

    def plan_pages(self, book_id: str, spec: str, printed: bool = False):
        """Turn "1-5, 12, 20-30" (book pages, or printed numbers) into book pages and the PDF
        scans to read. A two-page spread is one scan, so its other half comes along."""
        from .. import ocr
        d = self._book(book_id)
        total = self._page_count(d)
        off = _read_json(d / "book.json", {}).get("page_offset") if printed else None
        want, bad = set(), []
        for part in [x.strip() for x in regex.split(r"[,;\s]+", spec or "") if x.strip()]:
            m = regex.fullmatch(r"(\d+)(?:\s*[-–]\s*(\d+))?", part)
            if not m:
                bad.append(part)
                continue
            a, b = int(m[1]), int(m[2] or m[1])
            for x in range(min(a, b), max(a, b) + 1):
                n = x + off if off is not None else x
                if 1 <= n <= total:
                    want.add(n)
                else:
                    bad.append(str(x))
        plan = ocr.page_plan(d / "source.pdf", d)
        scans = sorted({plan[n - 1][0] + 1 for n in want if n <= len(plan)})
        along = sorted(n for n, (idx, _) in enumerate(plan, 1) if idx + 1 in scans and n not in want)
        done = {int(f.stem[1:]) for f in (d / "json").glob("p[0-9][0-9][0-9][0-9].json")}
        return {"pages": sorted(want), "scans": ",".join(map(str, scans)), "along": along,
                "already": sorted(want & done), "bad": bad[:10], "total": total}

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
            "page_offset": meta.get("page_offset"),
            "picture_pages": meta.get("picture_pages", []),     # printed page = book page - page_offset
            "pages": self._page_count(d),
            "ocr_done": (len(list((d / "json").glob("p*.json"))) or len(list((d / "text").glob("p*.md")))
                         or (self._page_count(d) if meta.get("final") else 0)),
            "cleaned": (d / "clean").exists() or (d / "book.xml").exists(),
            "flagged": (d / "flags.json").exists(),
            "flags_total": len(flags),
            "flags_open": len(open_flags),
            "high_open": sum(f["priority"] == "high" for f in open_flags),
            "approved": (d / ".approved").exists() or bool(meta.get("final")),
            "final": bool(meta.get("final")),
            "epub": (d / "book.epub").exists(),
            "pdf": (d / "book.pdf").exists(),
            "docx": (d / "book.docx").exists(),
            "txt": (d / "book.txt").exists(),
            "md": (d / "book.md").exists(),
            "figures": len(list((d / "figures").glob("*.png"))) if (d / "figures").exists() else 0,
            "busy": self.job.running and self.job.book == d.name,
        }

    def book(self, book_id: str):
        d = self._book(book_id)
        s = self._summary(d)
        s["timing"] = _read_json(d / "timing.json", [])
        s["autofix_log"] = _read_json(d / "autofix_log.json", [])[:300]
        s["lexicon"] = Lexicon().stats()
        s["folder"] = str(d)
        s["loops"] = _loop_pages(d)
        return s

    def structure(self, book_id: str):
        """The book's parts for the Structure view: the guess with your choices applied, and a
        row per opening page (its role, first words, headings)."""
        from .. import structure
        d = self._book(book_id)
        pages = self._clean_pages(d)
        st = structure.resolve(pages, _read_json(d / "book.json", {}).get("structure"))
        return {"structure": st, "rows": structure.preview(pages, st)}

    def set_structure(self, book_id: str, change: dict):
        """Store a choice: {"body_start": page} (story starts here), {"back_start": page|0},
        {"chapter": page, "on": bool} (a chapter starts at this page), {"confirmed": true}."""
        d = self._book(book_id)
        meta = _read_json(d / "book.json", {})
        s = dict(meta.get("structure") or {})
        if "body_start" in change:
            s["body_start"] = int(change["body_start"])
        if "back_start" in change:
            s["back_start"] = int(change["back_start"] or 0)
        if "chapter" in change:
            p = int(change["chapter"])
            pages = set(s.get("chapter_pages", []))
            drop = [x for x in s.get("not_chapters", []) if x[0] != p]
            if change.get("on", True):
                pages.add(p)
            else:
                pages.discard(p)
                from .. import structure
                paras = (self._clean_pages(d) + [[]] * p)[p - 1]
                drop += [[p, i] for i, _, _ in structure.headings(paras)]   # its headings are not chapters
            s["chapter_pages"], s["not_chapters"] = sorted(pages), drop
        s["confirmed"] = True
        meta["structure"] = s
        _write_json(d / "book.json", meta)
        return self.structure(book_id)

    def final_plan(self, book_id: str):
        """What Publish final copy would remove and keep, for its confirm dialog."""
        from .. import finalcopy
        return finalcopy.plan(self._book(book_id))

    def _run_final(self, d: Path, o: dict):
        """Make every format once more, then keep only the original PDF, book.xml (DocBook
        master), the pictures and work.zip (OCR + review data)."""
        from .. import finalcopy
        if (d / "reread.json").exists():
            raise RuntimeError("Pages are still being read again; finish that first.")
        meta = _read_json(d / "book.json", {})
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Clean the book first")
        self.job.report(0, 2, "Writing the master copy (book.xml)...")
        r = finalcopy.finalize(d, pages, meta)
        mb = lambda b: f"{b / 1048576:.0f} MB"
        self.job.report(2, 2, f"Final copy kept: original PDF, book.xml, pictures and work data. "
                              f"{mb(r['before'])} -> {mb(r['after'])}. Make any format again from the Publish step.")

    def _run_reopen(self, d: Path, o: dict):
        from .. import finalcopy
        n = finalcopy.reopen(d, self.job.report)
        self.job.report(1, 1, f"Reopened for editing: {n} page scans made again from the PDF.")

    def repair(self, book_id: str):
        """Remove lines made up at box edges (pages read before that check), then read again
        only the pages whose OCR got stuck repeating itself; every other page, and the review
        work on it, stays as it is (old files go to previous/ first)."""
        d = self._book(book_id)
        fixed = _fix_edge_lines(self, d)
        pages = _loop_pages(d)["pages"]
        if not pages:
            if fixed["pages"]:
                return {"pages": [], "edge_lines": fixed}
            raise ValueError("No page needs repairing: none has repeated garbage left to read again.")
        return {**self.reread(book_id, pages), "edge_lines": fixed}

    # ---------------- jobs ----------------

    def job_status(self):
        return self.job.snapshot()

    def stop_job(self):
        """Stop after the page being read (nothing is lost)."""
        self.job.stop = True
        if self.job.running and self.job.kind == "ocr" and self.job.book:
            try:
                (library_root() / self.job.book / ".stop").touch()
            except OSError:
                pass
        return True

    def stop_now(self):
        """Stop reading at once. The page being read is dropped and read again next time."""
        proc = self.job.proc
        self.job.stop = True
        if not (self.job.running and proc and proc.poll() is None):
            return False
        self.job.killed = True
        if os.name == "nt":       # the whole tree: the worker may have started llama-server
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            proc.kill()
        return True

    def delete_book(self, book_id: str):
        """Move a book out of the library into <library>/../trash (it can be moved back)."""
        d = self._book(book_id)
        if self.job.running and self.job.book == book_id:
            raise RuntimeError("This book is being worked on. Stop it first.")
        trash = library_root().parent / "trash"
        trash.mkdir(exist_ok=True)
        dest = trash / d.name
        if dest.exists():
            dest = trash / f"{d.name}-{int(time.time())}"
        shutil.move(str(d), str(dest))
        return {"moved_to": str(dest)}

    # ---------------- queue: several books, one after another (e.g. overnight) ----------------
    # <library>/../queue.json  {"running": bool, "items": [{"book", "pages", "state", ...}]}
    # Each book is read (only pages not read yet, so a stopped book continues where it was),
    # then cleaned and its words to review found, unless it already has review work.
    # <library>/../queue_report.json keeps what happened, for the morning.

    def _queue_path(self) -> Path:
        return library_root().parent / "queue.json"

    def _queue(self) -> dict:
        q = _read_json(self._queue_path(), {"running": False, "items": []})
        q["items"] = [it for it in q["items"] if (library_root() / it["book"] / "book.json").exists()]
        if not getattr(self, "_queue_active", False) and (q["running"] or any(it["state"] in ("reading", "cleaning") for it in q["items"])):
            # the app (or the computer) stopped while the queue ran: nothing is lost, it continues
            # from the pages already read when started again
            q["running"] = False
            for it in q["items"]:
                if it["state"] in ("reading", "cleaning"):
                    it["state"] = "stopped"
        return q

    def queue_list(self):
        q = self._queue()
        books = {}
        for it in q["items"]:
            try:
                books[it["book"]] = self._summary(self._book(it["book"]))
            except ValueError:
                pass
        return {"running": q["running"], "items": [it | {"summary": books.get(it["book"])} for it in q["items"]],
                "report": _read_json(library_root().parent / "queue_report.json", {})}

    def queue_add(self, book_id: str, pages: str = ""):
        self._book(book_id)
        q = self._queue()
        q["items"] = [it for it in q["items"] if it["book"] != book_id]
        q["items"].append({"book": book_id, "pages": pages, "state": "waiting"})
        _write_json(self._queue_path(), q)
        return self.queue_list()

    def queue_remove(self, book_id: str):
        q = self._queue()
        q["items"] = [it for it in q["items"] if it["book"] != book_id]
        _write_json(self._queue_path(), q)
        return self.queue_list()

    def queue_move(self, book_id: str, step: int):
        q = self._queue()
        i = next((k for k, it in enumerate(q["items"]) if it["book"] == book_id), None)
        if i is not None:
            j = max(0, min(len(q["items"]) - 1, i + step))
            q["items"].insert(j, q["items"].pop(i))
            _write_json(self._queue_path(), q)
        return self.queue_list()

    def queue_start(self):
        self._queue_active = True
        q = self._queue()
        q["running"] = True
        for it in q["items"]:
            if it["state"] in ("stopped", "error"):
                it["state"] = "waiting"
        _write_json(self._queue_path(), q)
        _write_json(library_root().parent / "queue_report.json",
                    {"started": time.strftime("%Y-%m-%d %H:%M"), "books": []})
        if not getattr(self, "_queue_thread", None) or not self._queue_thread.is_alive():
            self._queue_thread = threading.Thread(target=self._queue_loop, daemon=True)
            self._queue_thread.start()
        return self.queue_list()

    def queue_stop(self, now: bool = False):
        """Stop the queue after the current page (or at once with now=True). Nothing is lost."""
        q = self._queue()
        q["running"] = False
        _write_json(self._queue_path(), q)
        if self.job.running and getattr(self, "_queue_book", None) == self.job.book:
            self.stop_now() if now else self.stop_job()
        return self.queue_list()

    def _queue_set(self, book_id: str, **kw):
        q = self._queue()
        for it in q["items"]:
            if it["book"] == book_id:
                it.update(kw)
        _write_json(self._queue_path(), q)

    def _queue_report(self, entry: dict):
        path = library_root().parent / "queue_report.json"
        r = _read_json(path, {"books": []})
        r["books"] = [b for b in r.get("books", []) if b["book"] != entry["book"]] + [entry]
        r["updated"] = time.strftime("%Y-%m-%d %H:%M")
        _write_json(path, r)

    def _queue_wait(self):
        while self.job.running:
            time.sleep(2)
        return self.job.error

    def _queue_loop(self):
        while True:
            q = self._queue()
            todo = [it for it in q["items"] if it["state"] == "waiting"]
            if not q["running"] or not todo:
                q["running"] = False if not todo else q["running"]
                _write_json(self._queue_path(), q)
                self._queue_book = None
                self._queue_active = False
                return
            if self.job.running:              # something the user started: wait for it
                self._queue_wait()
                continue
            it = todo[0]
            b, d = it["book"], library_root() / it["book"]
            self._queue_book = b
            self._queue_set(b, state="reading", started=time.strftime("%H:%M"))
            t0 = time.time()
            before = len(list((d / "json").glob("p*.json")))
            entry = {"book": b, "title": _read_json(d / "book.json", {}).get("title", b)}
            try:
                opts = {"pages": it["pages"]} if it.get("pages") else {}
                self.start_job(b, "ocr", opts)
                err = self._queue_wait()
                stopped = self.job.stop or self.job.killed
                read = len(list((d / "json").glob("p*.json"))) - before
                entry |= {"pages_read": read, "hours": round((time.time() - t0) / 3600, 2)}
                if err:
                    raise RuntimeError(err)
                if stopped:
                    self._queue_set(b, state="stopped")
                    entry["state"] = "stopped"
                    self._queue_report(entry)
                    continue
                # clean + find words to review, but never over review work already done
                if not (d / "review.json").exists() and not (d / ".approved").exists():
                    self._queue_set(b, state="cleaning")
                    self.start_job(b, "autofix", {"overwrite": True})
                    if (err := self._queue_wait()):
                        raise RuntimeError(err)
                    self.start_job(b, "flag", {})
                    if (err := self._queue_wait()):
                        raise RuntimeError(err)
                s = self._summary(d)
                entry |= {"state": "done", "pages": s["pages"], "ocr_done": s["ocr_done"],
                          "flags_open": s["flags_open"], "high_open": s["high_open"]}
                self._queue_set(b, state="done", finished=time.strftime("%H:%M"))
            except Exception as e:
                entry |= {"state": "error", "error": str(e)[:300]}
                self._queue_set(b, state="error", error=str(e)[:300])
            self._queue_report(entry)

    def start_job(self, book_id: str, kind: str, options: dict | None = None):
        options = options or {}
        d = self._book(book_id)
        with self.job.lock:
            if self.job.running:
                raise RuntimeError(f"Busy: {self.job.kind} is still running")
            self.job.reset()
            self.job.running, self.job.kind, self.job.book = True, kind, book_id
        target = {"ocr": self._run_ocr, "autofix": self._run_autofix, "flag": self._run_flag,
                  "finish": self._run_finish, "publish": self._run_publish,
                  "final": self._run_final, "reopen": self._run_reopen}[kind]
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
        """Reading runs in its own process (app/ocr_worker.py) so Stop now can end it at once."""
        import sys
        prefs = _read_json(_prefs_path(), {})
        opts = {k: o[k] for k in ("pages", "dpi", "no_clean") if k in o}
        opts["proofread"] = o.get("proofread", prefs.get("proofread"))
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        # "Paragraphs live": read one block at a time so the Live view fills in as it goes (slower)
        if o.get("live_paragraphs", prefs.get("live_paragraphs")):
            env["PUNARNAVA_OCR_BATCH"] = "1"
        else:
            env.pop("PUNARNAVA_OCR_BATCH", None)
        (d / ".stop").unlink(missing_ok=True)
        exe = Path(sys.executable)
        if exe.stem.lower().startswith("pythonw") and (exe.parent / "python.exe").exists():
            exe = exe.parent / "python.exe"            # pythonw has no stdout to report through
        log = d / "ocr.log"
        with open(log, "w", encoding="utf-8", errors="replace") as err:
            proc = subprocess.Popen(
                [str(exe), "-m", "punarnava.app.ocr_worker", str(d), json.dumps(opts)],
                cwd=str(Path(__file__).resolve().parents[2]), env=env, stdout=subprocess.PIPE,
                stderr=err, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.job.proc = proc
            seen = len(list((d / "json").glob("p*.json")))
            for line in proc.stdout:
                try:
                    m = json.loads(line.decode("utf-8"))
                    self.job.report(m["done"], m["total"], m["msg"])
                except (ValueError, KeyError):
                    continue
                now = len(list((d / "json").glob("p*.json")))
                if now != seen and _prefs(self).get("review_while_reading", True):
                    seen = now
                    try:
                        self._review_while_reading(d)
                    except Exception as e:      # never let this stop the reading
                        self.job.log.append(f"Review while reading: {type(e).__name__}: {e}")
            rc = proc.wait()
        self.job.proc = None
        (d / ".stop").unlink(missing_ok=True)
        if (d / ".interim").exists() and not (d / "reread.json").exists():
            try:
                self._review_while_reading(d, final=True)
            except Exception as e:
                self.job.log.append(f"Review while reading: {type(e).__name__}: {e}")
        made = self._picture_pages_auto(d)
        self._finish_reread(d)
        if made:
            self.job.report(self.job.done, self.job.total,
                            f"Kept as a picture, not text: page {', '.join(map(str, made))} "
                            "(mostly artwork, like a cover). Undo in Read & compare.")
        if self.job.killed:
            self.job.report(self.job.done, self.job.total,
                            "Stopped now. The page being read was dropped; it is read again when you continue.")
        elif rc != 0:
            tail = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            raise RuntimeError("Reading stopped with an error: " + (tail[-1] if tail else f"exit code {rc}"))

    def reread(self, book_id: str, pages="all"):
        """Read pages again with the current OCR (to pick up later fixes). pages: list of book
        page numbers, or "all" for every page read so far. Their old files go to
        <book>/previous/<time>/ first, so nothing is lost."""
        from .. import ocr
        d = self._book(book_id)
        if self.job.running:
            raise RuntimeError(f"Busy: {self.job.kind} is still running")
        done = sorted(int(f.stem[1:]) for f in (d / "json").glob("p[0-9][0-9][0-9][0-9].json"))
        targets = done if pages == "all" else sorted({int(n) for n in pages} & set(done))
        if not targets:
            raise ValueError("Those pages have not been read yet")
        backup = d / "previous" / time.strftime("%Y%m%d-%H%M%S")
        for n in targets:
            for sub, ext in (("json", "json"), ("text", "md"), ("proofread", "json")):
                f = d / sub / f"p{n:04d}.{ext}"
                if f.exists():
                    (backup / sub).mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(backup / sub / f.name))
        timing = _read_json(d / "timing.json", [])
        _write_json(d / "timing.json", [t for t in timing if t.get("page") not in targets])
        _write_json(d / "reread.json", {"pages": targets, "backup": str(backup)})
        plan = ocr.page_plan(d / "source.pdf", d)
        scans = sorted({plan[n - 1][0] + 1 for n in targets if n <= len(plan)})
        self.start_job(book_id, "ocr", {"pages": ",".join(map(str, scans))})
        return {"pages": targets, "backup": str(backup)}

    def _review_while_reading(self, d: Path, final: bool = False):
        """Proofread while the book is still being read: each page gets its cleaned text and its
        words to review as soon as it is read, so Review can start at once. Pages already
        reviewed are never touched. <book>/.interim marks this automatic cleaning, so a later
        full Clean is allowed while no review decision exists. At the end of reading (final),
        pages not reviewed yet are cleaned again with the whole book known (running headers,
        paragraphs across pages), which a page-by-page clean cannot see."""
        if (d / "reread.json").exists():
            return                       # re-reading has its own way of updating pages
        read = sorted(int(f.stem[1:]) for f in (d / "json").glob("p[0-9][0-9][0-9][0-9].json"))
        if not read:
            return
        if not (d / "clean").exists():
            if (d / "flags.json").exists() or (d / "review.json").exists():
                return
            (d / ".interim").write_text("auto")
            self._clean_and_flag(d, read, fresh=True)
            return
        if not (d / ".interim").exists():
            return                       # the user ran Clean themselves: leave it to them
        have = {int(f.stem[1:]) for f in (d / "clean").glob("p[0-9][0-9][0-9][0-9].md")}
        reviewed = {f["page"] for f in _read_json(d / "flags.json", {}).get("flags", [])
                    if f["id"] in _read_json(d / "review.json", {})}
        todo = [n for n in read if n not in reviewed] if final else [n for n in read if n not in have]
        if todo:
            self._clean_and_flag(d, todo)
        if final:
            self.job.report(self.job.done, self.job.total,
                            f"Cleaned and checked {len(todo)} pages for words to review"
                            + (f"; {len(reviewed)} reviewed pages left as they are." if reviewed else "."))

    def _clean_and_flag(self, d: Path, pages: list[int], fresh: bool = False):
        """Clean the given pages (with the whole book's text as context) and replace their flags
        and review entries; other pages keep theirs."""
        texts = sorted((d / "text").glob("p[0-9][0-9][0-9][0-9].md"))
        cleaned, log = self._autofix(texts)
        by_page = {int(f.stem[1:]): paras for f, paras in zip(texts, cleaned)}
        (d / "clean").mkdir(exist_ok=True)
        for n in pages:
            if n in by_page:
                self._write_clean(d, n, by_page[n])
        if fresh:
            _write_json(d / "autofix_log.json", log.entries)
        else:
            _merge_loop_log(d, log, texts, pages)
        old = _read_json(d / "flags.json", {"flags": []})
        review = _read_json(d / "review.json", {})
        drop = set(pages)
        gone = [f["id"] for f in old.get("flags", []) if f["page"] in drop]
        if any(i in review for i in gone):
            for i in gone:
                review.pop(i, None)
            _write_json(d / "review.json", review)
        self.dic.ready.wait(timeout=60)
        allp = self._clean_pages(d)
        found = flagging.flag_book(allp, Lexicon(), self.dic, self._common(), fixed=_book_fixes(d), cut=_book_cuts(d))
        keep = [f for f in old.get("flags", []) if f["page"] not in drop]
        add = [f for f in flagging.to_json(found) if f["page"] in drop]
        _write_json(d / "flags.json", {"summary": flagging.summary(found, [p for p in allp if p]),
                                       "flags": sorted(keep + add, key=lambda f: (f["page"], f["para"], f["start"]))})

    def _finish_reread(self, d: Path):
        """After re-reading: give each new page its cleaned text and its own flags, leaving
        every other page (and the review work on it) as it was."""
        info = _read_json(d / "reread.json", None)
        if not info:
            return
        left = [n for n in info["pages"] if not (d / "json" / f"p{n:04d}.json").exists()]
        new = [n for n in info["pages"] if n not in left]
        if left:
            _write_json(d / "reread.json", {**info, "pages": left})
        else:
            (d / "reread.json").unlink(missing_ok=True)
        if not new or not (d / "clean").exists():
            return
        texts = sorted((d / "text").glob("p*.md"))
        cleaned, log = self._autofix(texts)
        _merge_loop_log(d, log, texts, new)
        by_page = {int(f.stem[1:]): paras for f, paras in zip(texts, cleaned)}
        for n in new:
            if n in by_page:
                (d / "clean" / f"p{n:04d}.md").write_text("\n\n".join(by_page[n]) + "\n", encoding="utf-8")
        flags = _read_json(d / "flags.json", None)
        if flags is None:
            return
        old = [f for f in flags.get("flags", []) if f["page"] in new]
        review = _read_json(d / "review.json", {})
        for f in old:
            review.pop(f["id"], None)
        _write_json(d / "review.json", review)
        self.dic.ready.wait(timeout=60)
        pages = self._clean_pages(d)
        fresh = flagging.flag_book(pages, Lexicon(), self.dic, self._common(), fixed=_book_fixes(d), cut=_book_cuts(d))
        keep = [f for f in flags.get("flags", []) if f["page"] not in new]
        add = [f for f in flagging.to_json(fresh) if f["page"] in new]
        _write_json(d / "flags.json", {"summary": flagging.summary(fresh, pages),
                                       "flags": sorted(keep + add, key=lambda f: (f["page"], f["para"], f["start"]))})
        self.job.report(self.job.done, self.job.total,
                        f"Re-read {len(new)} page(s): cleaned again and checked for words to review.")

    # ---------------- picture pages (covers, plates) ----------------

    PICTURE_SHARE = 0.6      # a figure covering this much of the page makes it a picture page

    def _picture_pages_auto(self, d: Path) -> list[int]:
        meta = _read_json(d / "book.json", {})
        keep_text = set(meta.get("text_pages", []))
        made = []
        for f in sorted((d / "json").glob("p[0-9][0-9][0-9][0-9].json")):
            n = int(f.stem[1:])
            if n in keep_text:
                continue
            page = _read_json(f, {})
            if page.get("picture_page"):
                continue
            area = (page.get("width") or 0) * (page.get("height") or 0)
            figs = [b.get("bbox_xyxy") for b in page.get("blocks", [])
                    if b.get("label") in ("Image", "Diagram", "Chart") and b.get("bbox_xyxy")]
            big = max(((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in figs), default=0)
            if area and big >= self.PICTURE_SHARE * area:
                try:
                    self._make_picture_page(d, n)
                    made.append(n)
                except Exception as e:          # never let this spoil a reading run
                    self.job.log.append(f"Page {n} could not be kept as a picture: {e}")
        return made

    def _make_picture_page(self, d: Path, n: int):
        """Store page n as one picture (in colour) instead of text."""
        import fitz
        from .. import figures, ocr, spread
        from ..imageio import imwrite
        name = f"p{n:04d}"
        plan = ocr.page_plan(d / "source.pdf", d)
        idx, part = plan[n - 1]
        with fitz.open(str(d / "source.pdf")) as doc:
            img = ocr._page_image(doc, idx, 200)
        if part:
            img = spread.split(img)[0 if part == "L" else 1]
        (d / "figures").mkdir(exist_ok=True)
        rel = f"figures/{name}_page.png"
        imwrite(d / rel, img)
        backup = d / "previous" / time.strftime("%Y%m%d-%H%M%S")
        for sub, ext in (("json", "json"), ("text", "md"), ("clean", "md")):
            f = d / sub / f"{name}.{ext}"
            if f.exists():
                (backup / sub).mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, backup / sub / f.name)
        md = figures.figure_line(rel) + "\n"
        old = _read_json(d / "json" / f"{name}.json", {})
        (d / "text").mkdir(exist_ok=True)
        (d / "text" / f"{name}.md").write_text(md, encoding="utf-8")
        if (d / "clean").exists():
            (d / "clean" / f"{name}.md").write_text(md, encoding="utf-8")
            # auto-clean may have moved text across the page break (a heading continued on the
            # next page): clean the next page again from its raw text, now without this one
            nxt = d / "text" / f"p{n + 1:04d}.md"
            if nxt.exists() and (d / "clean" / nxt.name).exists():
                texts = sorted((d / "text").glob("p*.md"))
                texts[texts.index(d / "text" / f"{name}.md")].write_text(md, encoding="utf-8")
                cleaned, _ = self._autofix(texts)
                for f, paras in zip(texts, cleaned):
                    if f.name == nxt.name:
                        self._write_clean(d, int(f.stem[1:]), paras)
        _write_json(d / "json" / f"{name}.json",
                    {"image": old.get("image", ""), "width": img.shape[1], "height": img.shape[0],
                     "blocks": [], "markdown": md, "figures": [rel], "picture_page": True})
        flags = _read_json(d / "flags.json", None)
        if flags:
            gone = {f["id"] for f in flags.get("flags", []) if f["page"] == n}
            flags["flags"] = [f for f in flags["flags"] if f["id"] not in gone]
            _write_json(d / "flags.json", flags)
            review = _read_json(d / "review.json", {})
            _write_json(d / "review.json", {k: v for k, v in review.items() if k not in gone})
        meta = _read_json(d / "book.json", {})
        meta["picture_pages"] = sorted(set(meta.get("picture_pages", [])) | {n})
        meta["text_pages"] = [x for x in meta.get("text_pages", []) if x != n]
        _write_json(d / "book.json", meta)

    def set_picture_page(self, book_id: str, page: int, picture: bool = True):
        """picture=True: keep page as an image only (no text). False: read it as text again."""
        d = self._book(book_id)
        if self.job.running:
            raise RuntimeError(f"Busy: {self.job.kind} is still running")
        page = int(page)
        if picture:
            self._make_picture_page(d, page)
            return self._summary(d)
        meta = _read_json(d / "book.json", {})
        meta["picture_pages"] = [x for x in meta.get("picture_pages", []) if x != page]
        meta["text_pages"] = sorted(set(meta.get("text_pages", [])) | {page})
        _write_json(d / "book.json", meta)
        return self.reread(book_id, [page])

    # ---------------- skip review ----------------

    def skip_review(self, book_id: str, scope="all"):
        """Close open review items without changing text. scope: "all", "low" (keep the
        high-priority ones), or a page number. Skipped words are not taught to the lexicon."""
        d = self._book(book_id)
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        review = _read_json(d / "review.json", {})
        now = time.time()
        n = 0
        for f in flags:
            if f["id"] in review:
                continue
            if scope == "low" and f["priority"] != "low":
                continue
            if scope == "wiki" and not _wiki_only(f):
                continue
            if scope == "common" and not _common_only(f):
                continue
            if scope not in ("all", "low", "wiki", "common") and f["page"] != int(scope):
                continue
            review[f["id"]] = {"action": "skip", "value": "", "t": now, "bulk": True}
            n += 1
        _write_json(d / "review.json", review)
        return {"skipped": n, "summary": self._summary(d)}

    def skip_counts(self, book_id: str):
        """How many open words each Skip choice would close."""
        d = self._book(book_id)
        flags = _read_json(d / "flags.json", {}).get("flags", [])
        review = _read_json(d / "review.json", {})
        open_ = [f for f in flags if f["id"] not in review]
        return {"all": len(open_), "low": sum(f["priority"] == "low" for f in open_),
                "wiki": sum(1 for f in open_ if _wiki_only(f)),
                "common": sum(1 for f in open_ if _common_only(f))}

    def unskip_review(self, book_id: str):
        """Reopen every item closed by skip_review."""
        d = self._book(book_id)
        review = _read_json(d / "review.json", {})
        keep = {k: v for k, v in review.items() if not v.get("bulk")}
        _write_json(d / "review.json", keep)
        return {"reopened": len(review) - len(keep), "summary": self._summary(d)}

    def replace_word(self, book_id: str, page: int, para: int, start: int, word: str, value: str):
        """Read & compare: replace one word with a dictionary suggestion, in the text shown."""
        d = self._book(book_id)
        f = _text_files(d)[page - 1]
        text = f.read_text(encoding="utf-8")
        spans, pos = [], 0         # paragraphs exactly as compare() splits them (blank lines)
        for m in regex.finditer(r"\n[ \t]*\n\s*", text + "\n\n"):
            chunk = text[pos:m.start()]
            if chunk.strip():
                spans.append((pos + len(chunk) - len(chunk.lstrip()), pos + len(chunk.rstrip())))
            pos = m.end()
        a, b = spans[para]
        p = text[a:b]
        if p[start:start + len(word)] == word:
            s = start
        else:
            hits = [m.start(1) for m in regex.finditer(WORD_EDGE.format(regex.escape(word)), p)]
            if not hits:
                raise ValueError("The word is no longer in this paragraph")
            s = min(hits, key=lambda h: abs(h - start))
        value = unicodedata.normalize("NFC", value.strip())
        new = text[:a] + p[:s] + value + p[s + len(word):] + text[b:]
        tmp = f.with_suffix(".tmp")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(f)
        return {"page": page, "para": para, "start": s, "old": word, "new": value}

    def _common(self):
        """Review setting "trust common words": forms common in Telugu corpora are not listed as
        'not in dictionary' (data/lexicon/te_common.u64, scripts/build_common_words.py)."""
        from .. import corpus
        if not _prefs(self).get("trust_common_words", True) or not corpus.COMMON.exists():
            return None
        return lambda w: corpus.has(w, corpus.COMMON)

    def _autofix(self, files) -> tuple:
        """Auto-clean with every word list and this book's own vocabulary (booklex)."""
        return autofix.autofix_book([f.read_text(encoding="utf-8") for f in files], self._known_word,
                                    _wiki_has, self._common(), strong=self.dic.strong,
                                    corrections=self.dic.lex.corrections)

    def _known_word(self, w: str) -> bool:
        """For auto-clean's line joins: a word list, or a known stem + ending."""
        lex = self.dic.lex
        return lex.known(w) or any(lex.known(st) for st in telugu.stems(w))

    def _clean_pages(self, d: Path) -> list[list[str]]:
        """Paragraphs per page; list index = book page - 1. A page not read yet (chosen pages
        can leave gaps) is an empty list, so page numbers never shift."""
        files = sorted((d / "clean").glob("p[0-9][0-9][0-9][0-9].md"))
        if not files:
            from .. import finalcopy          # a final copy: the text lives in book.xml
            return finalcopy.pages_from_master(d)
        out = [[] for _ in range(int(files[-1].stem[1:]))]
        for f in files:
            out[int(f.stem[1:]) - 1] = [p.strip() for p in f.read_text(encoding="utf-8").split("\n\n")
                                        if p.strip()]
        return out

    def _write_clean(self, d: Path, page_no: int, paras: list[str]):
        (d / "clean" / f"p{page_no:04d}.md").write_text("\n\n".join(paras) + "\n", encoding="utf-8")

    def _run_autofix(self, d: Path, o: dict):
        files = sorted((d / "text").glob("p*.md"))
        if not files:
            raise RuntimeError("Run OCR first")
        auto = (d / ".interim").exists() and not _read_json(d / "review.json", {})
        if (d / "clean").exists() and not o.get("overwrite") and not auto:
            raise RuntimeError("Already cleaned. Re-running would discard review fixes; "
                               "confirm overwrite in the app.")
        self.job.report(0, 1, f"Cleaning {len(files)} pages...")
        pages, log = self._autofix(files)
        shutil.rmtree(d / "clean", ignore_errors=True)
        (d / "clean").mkdir()
        for f, paras in zip(files, pages):
            (d / "clean" / f.name).write_text("\n\n".join(paras) + "\n", encoding="utf-8")
        _write_json(d / "autofix_log.json", log.entries)
        for stale in ("flags.json", "review.json", ".approved", ".interim"):
            (d / stale).unlink(missing_ok=True)
        self.job.report(1, 1, f"Cleaned. {len(log.entries)} changes logged.")

    def _run_flag(self, d: Path, o: dict):
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Run auto-fix first")
        self.job.report(0, 1, "Finding words to review...")
        self.dic.ready.wait(timeout=60)
        flags = flagging.flag_book(pages, Lexicon(), self.dic, self._common(), fixed=_book_fixes(d), cut=_book_cuts(d))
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
        still_open = {f["word"] for f in flags
                      if f["id"] not in review or review[f["id"]].get("action") == "skip"}
        words = {w for paras in pages for p in paras for w in telugu.words(p)} - still_open
        added = self.dic.add_approved(words)
        (d / ".approved").write_text(str(len(added)))
        self.job.report(1, 1, f"Lexicon learned {len(added)} new words from this book.")

    def _run_publish(self, d: Path, o: dict):
        meta = _read_json(d / "book.json", {})
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Nothing to publish yet")
        formats = [f for f in ("pdf", "epub", "docx", "md", "txt") if o.get(f, True)]
        from .. import structure
        pages = structure.mark(pages, structure.resolve(pages, meta.get("structure")))
        pages = [p for p in pages if p]          # pages not read yet leave no blank page
        r = publish.publish_all(d, pages, meta.get("title", ""), meta.get("author", ""), formats,
                                o.get("page_size", publish.DEFAULT_PAGE), o.get("glossary", True),
                                self.dic, self.job.report)
        note = f"Published: {', '.join(f.upper() for f in formats)}"
        if "pdf" in formats:
            note += f" (PDF by {r['pdf_engine']})"
        if r.get("glossary_words"):
            note += f"; glossary of {r['glossary_words']} old words"
        if r.get("missing_glyphs"):
            note += f". Font has no glyph for: {' '.join(r['missing_glyphs'])}"
        _write_json(d / "publish.json", {k: str(v) for k, v in r.items()})
        self.job.report(1, 1, note)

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
        stem = f"p{f['page']:04d}"
        proof = _read_json(d / "proofread" / f"{stem}.json", {}).get("changes", []) if stem else []
        proof = [c for c in proof if c.get("old") and (c["old"] in para or c.get("new", "") in para)]
        return f | {"paragraph": para, "proofread": proof, "crop": scan["crop"] if scan else None, "scan": scan,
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

    def _replace_everywhere(self, d: Path, word: str, value: str) -> int:
        pat = regex.compile(WORD_EDGE.format(regex.escape(word)))
        count = 0
        for n, paras in enumerate(self._clean_pages(d), 1):
            new = []
            for p in paras:
                q, k = pat.subn(value, p)
                new.append(q); count += k
            if new != paras:
                self._write_clean(d, n, new)
        return count

    def replace_everywhere(self, book_id: str, word: str, value: str):
        """Read & compare: replace a word typed by the user in every page of the cleaned text."""
        d = self._book(book_id)
        if not (d / "clean").exists():
            raise ValueError("Auto-clean the book first: whole-book changes apply to the cleaned text")
        value = unicodedata.normalize("NFC", value.strip())
        if not value:
            raise ValueError("Type the correct word first")
        return {"count": self._replace_everywhere(d, unicodedata.normalize("NFC", word), value)}

    # ---------------- misc ----------------

    def quality_report(self, book_id: str, open_it: bool = False):
        """Write quality.html / quality.json (report.py) from the book's current state."""
        from .. import report
        d = self._book(book_id)
        pages = self._clean_pages(d)
        if not pages:
            raise RuntimeError("Auto-clean the book first")
        common = self._common()
        known = lambda w: self._known_word(w) or bool(common and common(w))  # noqa: E731
        r = report.write(d, pages, _read_json(d / "book.json", {}).get("title", ""), known)
        if open_it:
            self.open_path(book_id, "quality.html")
        return {k: v for k, v in r.items() if k != "per_page"}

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

def _wiki_only(f: dict) -> bool:
    """A low-priority "not in dictionary" word that Telugu Wikipedia does use."""
    return f["priority"] == "low" and f["reason"] in ("unknown_rare", "weak_spelling") and _wiki_has(f["word"])


def _common_only(f: dict) -> bool:
    """A low-priority "not in dictionary" word that is common in Telugu corpora."""
    from .. import corpus
    return (f["priority"] == "low" and f["reason"] in ("unknown_rare", "near_common") and corpus.COMMON.exists()
            and corpus.has(f["word"], corpus.COMMON))


def _book_fixes(d: Path) -> list:
    """Letter fixes auto-clean made from this book's own evidence (autofix_log.json)."""
    log = _read_json(d / "autofix_log.json", [])
    return [e for e in log if isinstance(e, dict) and e.get("action") == "book_fix"]


def _merge_loop_log(d: Path, log, texts: list, pages: list) -> None:
    """Put the repetition loops auto-clean cut from these pages into autofix_log.json, in place of
    the ones recorded for them before (the other pages' entries stay)."""
    pages = set(pages)
    new = []
    for e in log.entries:
        if e.get("action") == "ocr_loop" and 1 <= e["page"] <= len(texts):
            n = int(texts[e["page"] - 1].stem[1:])
            if n in pages:
                new.append({**e, "page": n})
    old = _read_json(d / "autofix_log.json", [])
    keep = [e for e in old if not (isinstance(e, dict) and e.get("action") == "ocr_loop" and e.get("page") in pages)]
    if new or len(keep) != len(old):
        _write_json(d / "autofix_log.json", keep + new)


def _book_cuts(d: Path) -> list:
    """For Review: repetition loops auto-clean cut off (autofix_log.json), and the lines made up
    from half a neighbouring line that reading removed or doubted (json "edge_lines")."""
    log = _read_json(d / "autofix_log.json", [])
    return [e for e in log if isinstance(e, dict) and e.get("action") == "ocr_loop"] + _edge_entries(d)


_EDGE_CACHE: dict = {}


def _edge_entries(d: Path) -> list:
    from .. import edgelines
    files = sorted((d / "json").glob("p[0-9][0-9][0-9][0-9].json"))
    key = (str(d), len(files), max((f.stat().st_mtime for f in files), default=0))
    if _EDGE_CACHE.get("key") != key:
        out = []
        for f in files:
            page = _read_json(f, {})
            out += edgelines.entries(int(f.stem[1:]), page.get("edge_lines") or [])
        _EDGE_CACHE.update(key=key, entries=out)
    return list(_EDGE_CACHE["entries"])


def _cut_from_clean(paras: list[str], line: str, anchor: str = "", side: str = "last"):
    """(para, start, end) of line in the cleaned paragraphs, spaces ignored, with the space or
    line break that joined it to the rest; None if it is not there exactly once or is the whole
    paragraph. anchor: the text the line stood next to in its block (before it for side "last",
    after it for "first"), so a line that copies its neighbour is told apart from the original."""
    want = "".join(line.split())
    near = "".join((anchor or "").split())
    if len(want) < 2:
        return None
    hits = []
    for pi, para in enumerate(paras):
        where = [i for i, c in enumerate(para) if not c.isspace()]
        flat = "".join(para[i] for i in where)
        both = near + want if side == "last" else want + near
        k = flat.find(both)
        while k >= 0:
            a = k + len(near) if side == "last" else k
            hits.append((pi, where[a], where[a + len(want) - 1] + 1))
            k = flat.find(both, k + 1)
    if len(hits) != 1:
        return None
    pi, s, e = hits[0]
    para = paras[pi]
    if not para[:s].strip() and not para[e:].strip():
        return None
    if para[e:].strip():
        while e < len(para) and para[e].isspace():
            e += 1
    else:
        while s > 0 and para[s - 1].isspace():
            s -= 1
    return pi, s, e


def _fix_edge_lines(api, d: Path, pages=None) -> dict:
    """Books read before the made-up line check: run it on every page read (or the given ones)
    once, remove the lines it is sure of from the OCR and the cleaned text, and put flags on
    them and on the doubtful ones. Review decisions stay: flags after a removed line move with
    the text, and only flags on the removed line itself go."""
    from .. import edgelines
    from ..ocr import blocks_to_markdown
    clean = (d / "clean").exists()
    paras_by_page = api._clean_pages(d) if clean else []
    flags = _read_json(d / "flags.json", None)
    review = _read_json(d / "review.json", {})
    removed, doubtful, touched = 0, 0, []
    for f in sorted((d / "json").glob("p[0-9][0-9][0-9][0-9].json")):
        n = int(f.stem[1:])
        if pages is not None and n not in pages:
            continue
        page = _read_json(f, {})
        if page.get("edge_checked") or not page.get("blocks") or str(page.get("source", "")).startswith("text-layer"):
            continue
        img = d / "images" / (page.get("image") or f"{f.stem}.png")
        if not img.exists():
            continue
        before = [b.get("text") for b in page["blocks"]]
        found = edgelines.remove(page["blocks"], img)
        paras = paras_by_page[n - 1] if clean and n - 1 < len(paras_by_page) else None
        for x in found:
            if not x["sure"]:
                continue
            spot = _cut_from_clean(paras, x["line"], x.get("anchor", ""), x["side"]) if paras is not None else None
            if paras is not None and spot is None:
                # not in the cleaned text as read (edited since, or joined): keep it, ask instead
                b = page["blocks"][x["block"]]
                lines = b["text"].split("\n")
                b["text"] = "\n".join(lines + [x["line"]] if x["side"] == "last" else [x["line"]] + lines)
                x["sure"] = False
                x.pop("anchor", None)
                continue
            if spot:
                pi, s, e = spot
                paras[pi] = paras[pi][:s] + paras[pi][e:]
                if flags is not None:
                    _shift_flags(flags, review, n, pi, s, e, paras[pi])
            removed += 1
        doubtful += sum(not x["sure"] for x in found)
        page["edge_checked"] = True
        if found:
            page["edge_lines"] = [{**x, "order": page["blocks"][x["block"]].get("order", x["block"])} for x in found]
            touched.append(n)
            md = d / "text" / f"{f.stem}.md"
            if md.exists() and any(b.get("text") != t for b, t in zip(page["blocks"], before)):
                md.write_text(blocks_to_markdown(page), encoding="utf-8")
            if paras is not None:
                api._write_clean(d, n, paras)
        _write_json(f, page)
    if flags is not None and touched:
        pages_now = api._clean_pages(d)
        new = [e for e in _edge_entries(d) if e["page"] in touched]
        have = {x["id"] for x in flags["flags"]}
        add = [x for x in flagging.to_json(flagging.edge_flags(pages_now, new)) if x["id"] not in have]
        flags["flags"] = sorted(flags["flags"] + add, key=lambda x: (x["page"], x["para"], x["start"]))
        _write_json(d / "flags.json", flags)
        _write_json(d / "review.json", review)
    return {"removed": removed, "doubtful": doubtful, "pages": touched}


def _shift_flags(flags: dict, review: dict, pg: int, pi: int, s: int, e: int, text: str) -> None:
    """Text [s, e) of a paragraph was removed: drop the flags inside it, then move its later flags
    (and their review decisions) back by its length."""
    here = lambda x: x["page"] == pg and x["para"] == pi                     # noqa: E731
    gone = [x for x in flags["flags"] if here(x) and x["end"] > s and x["start"] < e]
    for x in gone:
        review.pop(x["id"], None)
    flags["flags"] = [x for x in flags["flags"] if not any(x is g for g in gone)]
    moved = {}
    for x in flags["flags"]:
        if here(x) and x["start"] >= e:
            old = x["id"]
            x["start"] -= e - s
            x["end"] -= e - s
            x["id"] = f"p{pg}-{pi}-{x['start']}"
            x["context"] = flagging._context(text, x["start"], x["end"])
            if old in review:
                moved[x["id"]] = review.pop(old)
    review.update(moved)


def _loop_pages(d: Path) -> dict:
    """Pages whose saved OCR still holds a repetition loop: {"pages": [...], "retried": [...]}
    (retried: read again with the loop guard and still looping, so reading again will not help;
    Review shows them). Cached on the json files' times."""
    from .. import loops
    files = sorted((d / "json").glob("p[0-9][0-9][0-9][0-9].json"))
    stamp = (len(files), max((f.stat().st_mtime for f in files), default=0))
    hit = _LOOP_CACHE.get(str(d))
    if hit and hit[0] == stamp:
        return hit[1]
    bad, tried, unchecked = [], [], []
    for f in files:
        page = _read_json(f, {})
        blocks = [b for b in page.get("blocks", []) if loops.is_loop(b.get("text") or "")]
        if blocks:
            (tried if all((b.get("loop") or {}).get("retried") for b in blocks) else bad).append(int(f.stem[1:]))
        if page.get("blocks") and not page.get("edge_checked") \
                and not str(page.get("source", "")).startswith("text-layer"):
            unchecked.append(int(f.stem[1:]))
    out = {"pages": bad, "retried": tried, "unchecked": unchecked}
    _LOOP_CACHE[str(d)] = (stamp, out)
    return out


_LOOP_CACHE: dict = {}


def _wiki_has(w: str) -> bool:
    from .. import corpus
    return bool(corpus.has(w))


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
            # blocks found on the page, each with its text once the recognizer has read it
            preview = _read_json(d / "live" / f"p{n:04d}.json", None)
            if preview:
                out["reading_blocks"] = preview
    if latest and latest != since:
        tf = d / "text" / f"p{latest:04d}.md"
        out["latest_text"] = tf.read_text(encoding="utf-8")[:2500] if tf.exists() else ""
        ip = d / "images" / f"p{latest:04d}.png"
        out["latest_image"] = _thumb(ip, 520) if ip.exists() else None
    counts = _book_counts(self, d)
    out["words"] = sum(counts.values())
    out["unique"] = len(counts)
    out["aksharas"] = sum(len(telugu.graphemes(w)) * n for w, n in counts.items())
    out["page_aksharas"] = _page_aksharas(self, d)
    return out


def _avg_ocr_seconds(timing: list) -> float | None:
    """Average OCR time per page; pages taken from a typed PDF's own text don't count."""
    ocrd = [t["seconds"] for t in timing if not t.get("source")]
    return round(sum(ocrd) / len(ocrd), 1) if ocrd else None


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
        "avg_seconds": _avg_ocr_seconds(timing),
        "dictionary": self.dic.stats(),
        "page_aksharas": _page_aksharas(self, d),
    }


def _page_aksharas(api: "Api", d: Path) -> list:
    """Aksharas on each read page, in book order (the status strip's per-page bars)."""
    files = _text_files(d)
    stamp = (max((f.stat().st_mtime for f in files), default=0), len(files))
    hit = api._counts_cache.get(("aks", d.name))
    if hit and hit[0] == stamp:
        return hit[1]
    out = [sum(len(telugu.graphemes(w)) for w in telugu.words(f.read_text(encoding="utf-8"))) for f in files]
    api._counts_cache[("aks", d.name)] = (stamp, out)
    return out


_GLOSS = {}


def _page_glossary(self, book_id: str, page: int, limit: int = 12):
    """Old words on one page with their C.P. Brown / Janapada meaning (the live view's
    పాత పదకోశం strip). Same rule as the glossary appendix; empty without those dictionaries."""
    from .. import glossary
    from ..dictionary import meanings_root
    root = meanings_root()
    stamp = (str(root),) + tuple((root / f"{n}.tsv").stat().st_mtime if (root / f"{n}.tsv").exists() else 0
                                 for n in glossary.OLD_DICTS)
    if _GLOSS.get("stamp") != stamp:
        _GLOSS.update(stamp=stamp, src=glossary.load_sources(self.dic))
    old, modern = _GLOSS["src"]
    if not old:
        return []
    d = self._book(book_id)
    files = _text_files(d)
    if not 1 <= page <= len(files):
        return []
    paras = [p for p in files[page - 1].read_text(encoding="utf-8").split("\n\n") if p.strip()]
    entries = glossary.build([paras], old, modern)
    entries.sort(key=lambda e: -len(e.places))
    return [{"word": e.word, "headword": e.headword, "meaning": e.meaning, "source": e.source}
            for e in entries[:limit]]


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
    from ..figures import figure_path
    for p in [p.strip() for p in text.split("\n\n") if p.strip()]:
        fig = figure_path(p)
        if fig:                                    # a cropped picture: show it, no spellcheck
            out["paragraphs"].append({"text": p, "tokens": [], "figure": _thumb(d / fig, 700)
                                      if (d / fig).exists() else None})
            continue
        out["paragraphs"].append({"text": p, "tokens": spellcheck(p, self.dic, counts)})
    out["proofread"] = _read_json(d / "proofread" / f"{files[n - 1].stem}.json", None)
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
Api.page_glossary = _page_glossary
Api.lookup = _lookup
Api.spellcheck = _spellcheck
Api.compare = _compare
Api.lexicon = _lexicon
Api.approve_word = _approve_word
Api.prefs = _prefs
Api.set_pref = _set_pref
