#!/usr/bin/env python3
"""Download the optional proofreader model (no login): Gemma 4 E2B, Google's QAT Q4_0 GGUF
build plus its vision projector, from google/gemma-4-E2B-it-qat-q4_0-gguf (Apache-2.0,
ungated). ~4.3 GB once, into data/proofread/. Runs on the llama-server that
scripts/setup_indicocr.py already installs. Each file is checked against its published SHA-256.

  python scripts/setup_proofread.py           # download + verify
  python scripts/setup_proofread.py --check   # verify only
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

REPO, REV = "google/gemma-4-E2B-it-qat-q4_0-gguf", "675cff42a74c774d6cb76f76d8eacb49b48c9b93"
FILES = {  # name: (bytes, sha256)
    "gemma-4-E2B_q4_0-it.gguf": (3349516256, "fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634"),
    "gemma-4-E2B-it-mmproj.gguf": (986833664, "021059cce659fe7f9170d5599761d7bbaf644b798dab9503aca30dc43e6beb14"),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def main():
    from setup_indicocr import fetch, raw_url
    from punarnava import proofread
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    d = proofread.bundle_dir()
    d.mkdir(parents=True, exist_ok=True)
    for name, (size, digest) in FILES.items():
        p = d / name
        if p.exists() and p.stat().st_size == size and sha256(p) == digest:
            print(f"  {name}: ok")
            continue
        if a.check:
            sys.exit(f"{name}: missing or damaged. Run without --check to download.")
        fetch(raw_url(REPO, REV, name), p, name)
        if sha256(p) != digest:
            p.unlink()
            sys.exit(f"{name}: SHA-256 mismatch; deleted. Rerun to retry.")
        print(f"  {name}: downloaded and verified")
    if not proofread.is_installed():
        sys.exit("llama-server not found: run scripts/setup_indicocr.py first.")
    print("Proofreader ready (off by default: switch it on in the app, or PUNARNAVA_PROOFREAD=1).")


if __name__ == "__main__":
    main()
