"""Import offline Telugu dictionaries (Babylon text format) into Punarnava.

Sources: github.com/indic-dict/stardict-telugu
  brown       C.P. Brown, Telugu-English Dictionary (1903 ed.)  ~19.7k entries, public domain
  janapada    Janapada Telugu-English dictionary (Brown-based, with village words)  ~19.6k
  wiktionary  Telugu Wiktionary (te-te), CC BY-SA                                   ~105k

Each source becomes two plain files:
  <app>/data/lexicon/base/<name>.txt     headwords, used by spellcheck/flagging
  ~/Punarnava/dictionaries/<name>.tsv    word<TAB>meaning, shown on the dictionary card

Babylon format: optional '#key=value' header lines, then entries separated by a blank line:
  headword|alt1|alt2
  definition (HTML, <br> for line breaks)
"""
import html
import re
import unicodedata
from pathlib import Path

from . import telugu

SOURCES = {
    "brown": "te-head/en-entries/brown/brown.babylon",
    "janapada": "te-head/en-entries/janapada/janapada.babylon",
    "wiktionary": "te-head/te-entries/wiktionary_telugu/wiktionary_telugu.babylon",
}
# Pinned so every install gets the same files.
COMMIT = "932f8a5993693064ce136e4c876450c5be2fe821"
RAW = "https://raw.githubusercontent.com/indic-dict/stardict-telugu/{commit}/{path}"

MAX_MEANING = 600
_RULE = "—" * 5
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def parse(text: str):
    """Yield (headwords, definition_html) for each entry."""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [ln for ln in block.split("\n") if ln.strip() and not ln.startswith("#")]
        if len(lines) < 2:
            continue
        heads = [h.strip() for h in lines[0].split("|") if h.strip()]
        if heads:
            yield heads, " ".join(lines[1:])


def _plain(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = html.unescape(_TAG.sub("", s))
    return s


def clean_meaning(name: str, definition: str, head: str = "") -> str:
    """One readable line of meaning text, without the decorative headers."""
    s = _plain(definition)
    if name == "wiktionary":
        # keep only the 'అర్థ వివరణ' (meaning) section
        m = re.search(r"అర్థ వివరణ│(.*?)(?:│☘|$)", s, flags=re.S)
        s = m.group(1) if m else ""
    elif name == "janapada":
        # drop the header box: rule / word / devanagari / pronunciation / rule
        parts = s.split("\n")
        rules = [i for i, ln in enumerate(parts) if ln.strip().startswith(_RULE)]
        if len(rules) >= 2:
            parts = parts[rules[1] + 1:]
        s = "\n".join(parts)
    s = "\n".join(ln for ln in s.split("\n") if not ln.strip().startswith(_RULE))
    s = _SPACE.sub(" ", s).strip()
    if head and s.startswith(head + " "):           # Brown repeats the headword
        s = s[len(head):]
    s = s.lstrip(" •")
    if len(s) > MAX_MEANING:
        s = s[:MAX_MEANING].rsplit(" ", 1)[0] + " …"
    return s


def is_telugu_word(w: str) -> bool:
    return bool(w) and " " not in w and any(telugu.is_telugu_char(c) for c in w) \
        and all(telugu.is_telugu_char(c) or c in "‌‍" for c in w)


def convert(name: str, text: str, wordlist_path: Path, tsv_path: Path) -> dict:
    words, n_mean = set(), 0
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    wordlist_path.parent.mkdir(parents=True, exist_ok=True)
    with tsv_path.open("w", encoding="utf-8") as out:
        out.write(f"# {name}: from github.com/indic-dict/stardict-telugu @ {COMMIT[:7]}\n")
        for heads, definition in parse(text):
            head = unicodedata.normalize("NFC", heads[0])
            if not is_telugu_word(head):
                continue
            words.add(head)
            meaning = clean_meaning(name, definition, head)
            if meaning:
                out.write(f"{head}\t{meaning}\n")
                n_mean += 1
    wordlist_path.write_text("".join(w + "\n" for w in sorted(words)), encoding="utf-8")
    return {"name": name, "headwords": len(words), "meanings": n_mean}
