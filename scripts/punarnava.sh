#!/usr/bin/env bash
# Linux / Mac launcher: ./scripts/punarnava.sh  (add --browser to open in your browser instead)
cd "$(dirname "$0")/.." && exec .venv/bin/python -m punarnava.app "$@"
