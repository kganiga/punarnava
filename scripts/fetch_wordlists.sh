#!/usr/bin/env bash
# Download open Telugu word lists into data/lexicon/base/ (not committed: separate licenses).
#   te_IN.txt     Hunspell Telugu word list (LibreOffice), GPL-2.0+, ~125k words incl. older -ము forms
#   te_subs.txt   Telugu words from OpenSubtitles frequency list (hermitdave/FrequencyWords), CC-BY-SA-4.0
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/lexicon/base

curl -sSfL https://raw.githubusercontent.com/LibreOffice/dictionaries/master/te_IN/te_IN.dic \
  | tail -n +2 | cut -d/ -f1 > data/lexicon/base/te_IN.txt

curl -sSfL https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/te/te_full.txt \
  | cut -d' ' -f1 | LC_ALL=C.UTF-8 grep -P '^\p{Telugu}+$' > data/lexicon/base/te_subs.txt

wc -l data/lexicon/base/*.txt

# Optional, bigger and much better for verb forms: word forms from Telugu Wikipedia text
# (github.com/wipfli/word-corpus, CC BY-SA 4.0, ~27 MB download). Skipped if unreachable.
WIKI_URL="https://pub-726b01260c98468a9387cc0dfcb7386b.r2.dev/wikipedia-telugu-corpus.txt.zip"
TMP=$(mktemp -d)
if curl -sSfL -o "$TMP/wiki.zip" "$WIKI_URL"; then
  python3 -m zipfile -e "$TMP/wiki.zip" "$TMP"
  python3 scripts/build_wordlist.py "$TMP"/*.txt data/lexicon/base/te_wiki.txt --min-count 3
else
  echo "Wikipedia word list skipped (download failed). The two lists above still work."
fi
rm -rf "$TMP"
wc -l data/lexicon/base/*.txt

# Dictionaries with meanings: C.P. Brown, Janapada, Telugu Wiktionary (~115 MB download, once).
python3 scripts/fetch_dictionaries.py || echo "Dictionaries skipped (download failed). Rerun: python scripts/fetch_dictionaries.py"
