#!/usr/bin/env python3
"""Download C.P. Brown, Janapada and Telugu Wiktionary, and install them for Punarnava.

  python scripts/fetch_dictionaries.py                 # download (~115 MB, once) and install
  python scripts/fetch_dictionaries.py --from DIR      # use a local clone of indic-dict/stardict-telugu
  python scripts/fetch_dictionaries.py --only brown janapada

After this the app works fully offline: headwords feed spellcheck, meanings show on the
dictionary card. Restart the app to load them.
"""
import argparse
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from punarnava import babylon                      # noqa: E402
from punarnava.dictionary import meanings_root     # noqa: E402
from punarnava.lexicon import APP_BASE             # noqa: E402


def read_source(name: str, local: Path | None) -> str:
    rel = babylon.SOURCES[name]
    if local:
        return (local / rel).read_text(encoding="utf-8", errors="replace")
    url = babylon.RAW.format(commit=babylon.COMMIT, path=rel)
    print(f"  downloading {name} ...", flush=True)
    with urllib.request.urlopen(url, timeout=300) as r:
        return r.read().decode("utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="local", type=Path, help="local stardict-telugu folder")
    ap.add_argument("--only", nargs="+", choices=list(babylon.SOURCES), default=list(babylon.SOURCES))
    a = ap.parse_args()
    for name in a.only:
        try:
            text = read_source(name, a.local)
        except Exception as e:  # keep going: one failed source shouldn't block the others
            print(f"  {name}: FAILED ({e})")
            continue
        r = babylon.convert(name, text, APP_BASE / f"{name}.txt", meanings_root() / f"{name}.tsv")
        print(f"  {name}: {r['headwords']:,} headwords, {r['meanings']:,} meanings")
    print(f"Word lists: {APP_BASE}\nMeanings:   {meanings_root()}")


if __name__ == "__main__":
    main()
