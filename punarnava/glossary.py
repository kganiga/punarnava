"""Rare-word glossary appendix: పాత తెలుగు పదకోశం.

A word of the book goes in when
  * it (or its stem, e.g. రాజ్యమునకు -> రాజ్యము) has an entry in the C.P. Brown (1903) or
    Janapada dictionary (~/Punarnava/dictionaries/brown.tsv, janapada.tsv), and
  * neither the word nor that headword is in the modern word lists (subtitles, Hunspell,
    Wikipedia forms): old or literary words a modern reader may not know.
Each entry lists the book pages it occurs on (page numbers of the digitised book, i.e. the
order in clean/). Nothing in the text is changed.
"""
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import telugu
from .figures import is_figure_line

OLD_DICTS = ("brown", "janapada")
MODERN_LISTS = ("te_subs", "te_IN", "te_wiki")
MIN_AKSHARAS = 3          # అ, ఆట...: too short to be worth a gloss, and noisy
MAX_MEANING = 220         # characters of the dictionary entry shown
# Classical case endings (grammar of the 1900s books), tried after the modern ones in telugu.py.
OLD_SUFFIXES = sorted({"నకు", "నకున్", "నందు", "యందు", "యొక్క", "చేత", "చే", "కొఱకు", "కొరకు",
                       "వలన", "లోన", "తోడ", "తోడన్", "కై", "నన్", "ను", "కున్"}, key=len, reverse=True)


@dataclass
class Entry:
    word: str             # as printed in the book (most frequent form)
    headword: str         # the dictionary entry it was found under
    meaning: str
    source: str           # "C.P. Brown (1903)" / "Janapada"
    pages: list = field(default_factory=list)       # sorted book page numbers
    places: list = field(default_factory=list)      # (page, paragraph) of every occurrence


def _short(meaning: str) -> str:
    m = " ".join(meaning.split())
    return m if len(m) <= MAX_MEANING else m[:MAX_MEANING].rsplit(" ", 1)[0] + " …"


def _heads(word: str):
    """The word itself, then possible dictionary headwords under one ending."""
    k = telugu.key(word)
    yield k
    yield from telugu.stems(word)
    for suf in OLD_SUFFIXES:
        if k.endswith(suf) and len(telugu.graphemes(k[: -len(suf)])) >= 2:
            yield k[: -len(suf)]


def load_sources(dic=None):
    """(old-dictionary meanings {key: (source, meaning)}, modern word keys)."""
    from .dictionary import SOURCE_NAMES, meanings_root
    from .lexicon import APP_BASE, Lexicon
    old = {}
    root = meanings_root()
    for name in OLD_DICTS:
        f = root / f"{name}.tsv"
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "\t" in line and not line.startswith("#"):
                w, m = line.split("\t", 1)
                k = telugu.key(unicodedata.normalize("NFC", w.strip()))
                old.setdefault(k, (SOURCE_NAMES.get(name, name), m.strip()))
    modern = set()
    if dic is not None:
        for n in MODERN_LISTS:
            modern |= dic.sources.get(n, set())
    else:
        for n in MODERN_LISTS:
            for d in (APP_BASE, Lexicon(base_dirs=()).root / "base"):
                f = Path(d) / f"{n}.txt"
                if f.exists():
                    modern |= {telugu.key(w) for w in Lexicon._read_words(f)}
    return old, modern


def build(pages: list[list[str]], old: dict, modern: set) -> list[Entry]:
    """pages: paragraphs per book page (clean/). old/modern: from load_sources()."""
    import regex
    found: dict[str, Entry] = {}
    forms: dict[str, dict[str, int]] = {}
    for pg, paras in enumerate(pages, 1):
        for pi, text in enumerate(paras):
            if is_figure_line(text):
                continue
            for m in regex.finditer(r"[\w‌‍]+", text):
                w = m.group()
                if not any(telugu.is_telugu_char(c) for c in w):
                    continue
                k = telugu.key(w)
                if k in modern:
                    continue
                head = next((h for h in _heads(w) if h in old), None)
                if not head or head in modern or len(telugu.graphemes(head)) < MIN_AKSHARAS:
                    continue
                e = found.get(head)
                if e is None:
                    src, meaning = old[head]
                    e = found[head] = Entry(w, head, _short(meaning), src)
                    forms[head] = {}
                forms[head][w] = forms[head].get(w, 0) + 1
                e.places.append((pg, pi))
                if pg not in e.pages:
                    e.pages.append(pg)
    for head, e in found.items():
        e.word = max(forms[head].items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
    return sorted(found.values(), key=lambda e: telugu.key(e.headword))


def to_markdown(entries: list[Entry], page_note: str = "") -> str:
    """The appendix as Markdown (for book.md, EPUB, DOCX, plain text)."""
    if not entries:
        return ""
    out = ["# పాత తెలుగు పదకోశం", ""]
    if page_note:
        out += [f"*{page_note}*", ""]
    for e in entries:
        head = e.word if e.word == e.headword else f"{e.word} ({e.headword})"
        out.append(f"**{head}**: {e.meaning} [{e.source}] — పుట {', '.join(map(str, e.pages))}")
        out.append("")
    return "\n".join(out)
