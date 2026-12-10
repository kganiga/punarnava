#!/usr/bin/env bash
# Word lists + dictionaries. The real work is in fetch_wordlists.py (same on Windows/Linux/Mac).
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scripts/fetch_wordlists.py "$@"
