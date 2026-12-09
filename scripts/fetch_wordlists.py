#!/usr/bin/env python3
"""Download open Telugu word lists into data/lexicon/base/, then the dictionaries.

Works the same on Windows, Linux and Mac (no curl/grep needed):
  python scripts/fetch_wordlists.py

  te_IN.txt     Hunspell Telugu word list (LibreOffice), GPL-2.0+, ~125k words incl. older -ము forms
  te_subs.txt   Telugu words from OpenSubtitles frequency list (hermitdave/FrequencyWords), CC-BY-SA-4.0
  te_wiki.u64   only with --wiki: 5.5M word forms from Telugu Wikipedia (wipfli/word-corpus, CC BY-SA 4.0,
                ~27 MB download, 42 MB index). It has no counts, so it also holds typos; it is used only
                as weak evidence (see punarnava/corpus.py), never as a dictionary.
Then runs fetch_dictionaries.py (C.P. Brown, Janapada, Wiktionary, ~115 MB, once).
Safe to rerun: a list that already exists is kept unless you pass --force.
"""
import argparse
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import regex

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "data" / "lexicon" / "base"
HUNSPELL = "https://raw.githubusercontent.com/LibreOffice/dictionaries/master/te_IN/te_IN.dic"
SUBS = "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/te/te_full.txt"
WIKI = "https://pub-726b01260c98468a9387cc0dfcb7386b.r2.dev/wikipedia-telugu-corpus.txt.zip"
TELUGU_WORD = regex.compile(r"^\p{Telugu}+$")


def get(url: str) -> bytes:
    print(f"  downloading {url.rsplit('/', 1)[-1]} ...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "punarnava-setup"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def write(name: str, words: list[str]):
    (BASE / name).write_text("\n".join(words) + "\n", encoding="utf-8")
    print(f"  {name}: {len(words):,} words")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="download again even if a list exists")
    ap.add_argument("--wiki", action="store_true", help="also add the unfiltered Wikipedia word list")
    ap.add_argument("--no-dictionaries", action="store_true")
    a = ap.parse_args()
    BASE.mkdir(parents=True, exist_ok=True)
    need = lambda name: a.force or not (BASE / name).exists()  # noqa: E731

    if need("te_IN.txt"):     # Hunspell .dic: first line is a count, entries are word/FLAGS
        lines = get(HUNSPELL).decode("utf-8", errors="replace").splitlines()[1:]
        write("te_IN.txt", [ln.split("/")[0].strip() for ln in lines if ln.strip()])
    if need("te_subs.txt"):   # "word count" per line; keep Telugu-only words
        lines = get(SUBS).decode("utf-8", errors="replace").splitlines()
        write("te_subs.txt", [w for w in (ln.split(" ")[0] for ln in lines) if TELUGU_WORD.match(w)])
    if a.wiki and (a.force or not (ROOT / "data" / "lexicon" / "te_wiki.u64").exists()):
        try:
            sys.path.insert(0, str(ROOT))
            from punarnava import corpus, telugu
            with tempfile.TemporaryDirectory() as tmp:
                z = Path(tmp) / "wiki.zip"
                z.write_bytes(get(WIKI))
                with zipfile.ZipFile(z) as zf:
                    zf.extractall(tmp)

                def words():
                    for f in sorted(Path(tmp).rglob("*.txt")):
                        with f.open(encoding="utf-8", errors="ignore") as fh:
                            for line in fh:
                                w = line.strip()
                                if TELUGU_WORD.match(w) and len(telugu.graphemes(w)) >= 2                                         and not telugu.starts_with_mark(w):
                                    yield w
                print(f"  te_wiki.u64: {corpus.build(words()):,} word forms")
        except Exception as e:
            print(f"  Wikipedia word list skipped ({e}). The lists above still work.")

    sys.path.insert(0, str(ROOT))
    from punarnava import babylon
    todo = [n for n in babylon.SOURCES if need(f"{n}.txt")]
    if a.no_dictionaries or not todo:
        print("  Dictionaries: " + ("skipped" if a.no_dictionaries else "already installed"))
    else:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_dictionaries.py"), "--only", *todo])
        if r.returncode:
            print("  Dictionaries skipped (download failed). Rerun: python scripts/fetch_dictionaries.py")


if __name__ == "__main__":
    main()
