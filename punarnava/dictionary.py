"""Dictionary checking: which word lists know a word, how it breaks into stem + ending,
the nearest real words (one akshara away), and meanings from optional dictionary files.

Sources (all offline, plain text):
  <app>/data/lexicon/base/*.txt          word lists (scripts/fetch_wordlists.sh)
  ~/Punarnava/lexicon/approved.txt       your approved words
  ~/Punarnava/lexicon/corrections.tsv    your past fixes
  ~/Punarnava/dictionaries/*.tsv         meanings: word<TAB>meaning  (add any you have,
                                         installed for C.P. Brown, Janapada and Wiktionary
                                         by scripts/fetch_dictionaries.py)
"""
import os
import threading
import unicodedata
from collections import defaultdict
from pathlib import Path

from . import telugu
from .lexicon import APP_BASE, Lexicon

SOURCE_NAMES = {"te_IN": "Hunspell dictionary", "te_subs": "Subtitles list",
                "te_wiki": "Wikipedia forms", "approved": "Your lexicon",
                "brown": "C.P. Brown (1903)", "janapada": "Janapada", "wiktionary": "Telugu Wiktionary"}


# Lists that also contain common misspellings (crowd-sourced / frequency-based). A word known
# only to these still gets a "weak spelling" check against the curated lists.
WEAK_SOURCES = {"te_subs", "wiktionary"}


def meanings_root() -> Path:
    p = Path(os.environ.get("PUNARNAVA_HOME", Path.home() / "Punarnava")) / "dictionaries"
    p.mkdir(parents=True, exist_ok=True)
    return p


class Dictionary:
    """Loaded once per app; the nearest-word index is built in the background."""

    def __init__(self, base_dirs=(APP_BASE,)):
        self.lex = Lexicon(base_dirs=base_dirs)
        self.sources: dict[str, set[str]] = {}
        for d in (*base_dirs, self.lex.root / "base"):
            for f in sorted(Path(d).glob("*.txt")):
                self.sources[f.stem] = {telugu.key(w) for w in Lexicon._read_words(f)}
        self.sources["approved"] = {telugu.key(w) for w in self.lex.approved}
        self.all: set[str] = set().union(*self.sources.values()) if self.sources else set()
        self.meanings: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for f in sorted(meanings_root().glob("*.tsv")):
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "\t" in line and not line.startswith("#"):
                    w, m = line.split("\t", 1)
                    self.meanings[telugu.key(unicodedata.normalize("NFC", w.strip()))].append(
                        (SOURCE_NAMES.get(f.stem, f.stem), m.strip()))
        self._index: dict[str, list[str]] | None = None
        self._lock = threading.Lock()
        self.ready = threading.Event()

    # ---- nearest words: delete-neighbourhood index (SymSpell idea), 1 akshara ----

    @staticmethod
    def _deletes(g: list[str]):
        for i in range(len(g)):
            yield "".join(g[:i] + g[i + 1:])

    def build_index(self):
        with self._lock:
            if self._index is not None:
                return
            idx = defaultdict(list)
            for w in self.all:
                g = telugu.graphemes(w)
                if len(g) < 2:
                    continue
                idx[w].append(w)
                for d in self._deletes(g):
                    idx[d].append(w)
            self._index = idx
            self.ready.set()

    def build_in_background(self):
        threading.Thread(target=self.build_index, daemon=True).start()

    def nearest(self, word: str, limit: int = 6) -> list[str]:
        if self._index is None:
            self.build_index()
        k = telugu.key(word)
        g = telugu.graphemes(k)
        cands = set(self._index.get(k, []))
        for d in self._deletes(g):
            cands.update(self._index.get(d, []))
        cands.discard(k)
        out = [c for c in cands if telugu.grapheme_distance(k, c, 1) <= 1]
        # prefer words also in more sources, then same length
        out.sort(key=lambda c: (telugu.char_distance(k, c),                # fewest letters changed
                                -sum(c in s for s in self.sources.values()), c))
        return out[:limit]

    def suggest(self, word: str, limit: int = 4) -> list[str]:
        """nearest(), falling back to stem + ending (హంత్తకుడికి -> హంతకుడి + కి)."""
        out = self.nearest(word, limit)
        if len(out) < limit:
            k = telugu.key(word)
            for st in telugu.stems(word):
                ending = k[len(st):]
                for n in self.nearest(st, limit):
                    cand = n + ending
                    if cand not in out and telugu.char_distance(k, cand) <= 3:
                        out.append(cand)
        out.sort(key=lambda c: telugu.char_distance(word, c))
        return out[:limit]

    # ---- lookups ----

    def status(self, word: str, book_counts=None) -> str:
        """'known' | 'inflected' | 'book' (frequent in this book) | 'unknown'."""
        k = telugu.key(word)
        if k in self.all:
            return "known"
        if any(st in self.all for st in telugu.stems(word)):
            return "inflected"
        if book_counts and book_counts.get(k, 0) >= 3:
            return "book"
        return "unknown"

    def strong(self, word: str) -> bool:
        """In a curated list (Brown, Janapada, Hunspell, your lexicon), not only a noisy one."""
        k = telugu.key(word)
        return any(k in s for n, s in self.sources.items() if n not in WEAK_SOURCES)

    def lookup(self, word: str, book_counts=None) -> dict:
        word = unicodedata.normalize("NFC", word.strip())
        k = telugu.key(word)
        stem = next(((st, k[len(st):]) for st in telugu.stems(word) if st in self.all), None)
        return {
            "word": word,
            "status": self.status(word, book_counts),
            "sources": [SOURCE_NAMES.get(n, n) for n, s in self.sources.items() if k in s],
            "stem": {"stem": stem[0], "ending": stem[1]} if stem else None,
            "in_book": (book_counts or {}).get(k, 0),
            "nearest": self.suggest(word, 6),
            "meanings": [{"dict": d, "text": m} for d, m in
                         (self.meanings.get(k) or (self.meanings.get(stem[0]) if stem else None) or [])][:6],
            "correction": self.lex.corrections.get(word),
            "aksharas": telugu.graphemes(word),
        }

    def add_approved(self, words):
        added = self.lex.approve(words)
        ks = {telugu.key(w) for w in added}
        self.sources.setdefault("approved", set()).update(ks)
        self.all |= ks
        if self._index is not None:
            with self._lock:
                for w in ks:
                    g = telugu.graphemes(w)
                    self._index[w].append(w)
                    for d in self._deletes(g):
                        self._index[d].append(w)
        return added

    def stats(self) -> dict:
        return {"words": len(self.all), "sources": {SOURCE_NAMES.get(n, n): len(s) for n, s in self.sources.items()},
                "meanings": sum(len(v) for v in self.meanings.values()),
                "corrections": len(self.lex.corrections), "index_ready": self.ready.is_set()}


def spellcheck(text: str, dic: Dictionary, book_counts=None) -> list[dict]:
    """Every word in a paragraph with its dictionary status and offsets."""
    import regex
    out = []
    for m in regex.finditer(r"[\w‌‍]+", text):
        w = m.group()
        if not any(telugu.is_telugu_char(c) for c in w):
            continue
        out.append({"start": m.start(), "end": m.end(), "word": w, "status": dic.status(w, book_counts)})
    return out
