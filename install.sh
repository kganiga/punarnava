#!/usr/bin/env bash
# One-shot installer for Ubuntu (WSL2 on Windows, or plain Linux). Run from the project folder:
#   bash install.sh
# Safe to rerun. IndicOCR itself needs your Hugging Face login: see SETUP.md step 4.
set -euo pipefail
cd "$(dirname "$0")"

echo "== 1/5 System packages (asks for your Ubuntu password)"
sudo apt-get update -qq
sudo apt-get install -y python3-venv python3-pip git curl unzip pandoc \
     python3-gi gir1.2-webkit2-4.1 fonts-noto-core

echo "== 2/5 Python environment (.venv)"
[ -d .venv ] || python3 -m venv --system-site-packages .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -q -r requirements.txt

echo "== 3/5 Word lists + dictionaries (Hunspell, Subtitles, C.P. Brown, Janapada, Wiktionary)"
PATH="$PWD/.venv/bin:$PATH" bash scripts/fetch_wordlists.sh

echo "== 4/5 Tests"
.venv/bin/python -m pytest -q

echo "== 5/5 Done."
echo "Next: SETUP.md step 4 (unlock + install IndicOCR), then: .venv/bin/python -m punarnava.app"
