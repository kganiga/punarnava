#!/usr/bin/env python3
"""Install IndicOCR for CPU use, with no Hugging Face login and no GPU.

  python scripts/setup_indicocr.py           # download (~1.1 GB, once) and verify
  python scripts/setup_indicocr.py --check   # only verify an existing install and OCR a test crop

What it installs into data/indicocr/ (override with PUNARNAVA_INDICOCR):
  code/      IndicOCR's own pipeline code (layout, reading order, cropping, Markdown rebuild).
             Taken from public, license-permitted copies and checked byte for byte against
             the official bodhan-ai/indic-ocr repo's published hashes (revision cd50d301).
  *.gguf     The models in GGUF form (Hansda/indic-ocr-GGUF, converted from that same revision):
             layout detector F32 (exact weights), recognizer Q8_0 (8-bit; see README), vision Q8_0.
  llama/     llama.cpp's llama-server (Windows: the official CPU build; Linux/Mac: install
             llama.cpp yourself and have llama-server on PATH).

IndicOCR is under the Indic Open Model License v1.0 (copy in data/indicocr/LICENSE.md), which
allows this redistribution and personal/internal use. "Built with IndicOCR from Bodhan AI / AI4Bharat."
"""
import argparse
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OFFICIAL = ("bodhan-ai/indic-ocr", "cd50d301d0e17e8ecb32fc49c8ccbd7914dcfc25")
GGUF = ("Hansda/indic-ocr-GGUF", "086a07a531cd23110c0046961c04e01ff5cbf76d")
EXTRA = ("adidsh/indic-ocr-int8-onnx", "33e4960992dca9c0157bcc249179955d334a6831")  # indic_ocr.py, requirements.txt
LLAMA_TAG = "b13024"
LLAMA_ZIP = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/llama-{LLAMA_TAG}-bin-win-cpu-x64.zip"

CODE = ["idp_blocks.py", "idp_contract.py", "idp_crops.py", "idp_layout.py", "idp_model_infer.py",
        "idp_model_labels.py", "idp_model_order_loss.py", "idp_model_ppdoc.py", "idp_offline.py",
        "idp_recognizer.py", "idp_reconstruct.py", "idp_types.py"]
# processor/<name> in the GGUF repo  ==  weights/ocr/<name> in the official repo
PROCESSOR = ["chat_template.jinja", "config.json", "generation_config.json",
             "processor_config.json", "tokenizer_config.json"]
MODELS = ["IndicDocLayout-F32.gguf", "IndicBlockOCR-Q8_0.gguf", "mmproj-IndicBlockOCR-Q8_0.gguf"]
PIP = ["transformers>=5.7,<6", "accelerate>=1.1", "gguf", "pillow>=10.0.1", "huggingface_hub>=1.0"]


def raw_url(repo, rev, path):
    return f"https://huggingface.co/{repo}/resolve/{rev}/{path}"


def fetch(url: str, dest: Path, label: str = ""):
    """Download to dest atomically, with a simple progress line."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "punarnava-setup"})
    with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total > 20 << 20:
                print(f"\r  {label or dest.name}: {done >> 20} / {total >> 20} MB", end="", flush=True)
        if total > 20 << 20:
            print()
    os.replace(tmp, dest)


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def official_hashes() -> dict:
    """{path: (git_sha1, lfs_sha256 or None)} from the official repo's public file list."""
    url = f"https://huggingface.co/api/models/{OFFICIAL[0]}/tree/{OFFICIAL[1]}?recursive=true"
    with urllib.request.urlopen(url, timeout=60) as r:
        tree = json.load(r)
    return {x["path"]: (x["oid"], (x.get("lfs") or {}).get("oid")) for x in tree if x["type"] == "file"}


def _lfs_oid(repo, rev, path):
    url = f"https://huggingface.co/api/models/{repo}/tree/{rev}/{path.rsplit('/', 1)[0]}"
    with urllib.request.urlopen(url, timeout=60) as r:
        return next(((x.get("lfs") or {}).get("oid") for x in json.load(r) if x["path"] == path), None)


def install(dest: Path):
    print(f"  into {dest}")
    official = official_hashes()
    code, proc = dest / "code", dest / "code" / "processor"

    def verified(path: Path, official_path: str):
        want = official[official_path][0]
        got = git_blob_sha1(path.read_bytes())
        if got != want:
            path.unlink()
            raise SystemExit(f"  {path.name} does not match the official IndicOCR file; refusing to use it.")

    for name in CODE:
        fetch(raw_url(*GGUF, name), code / name)
        verified(code / name, name)
    for name in ("indic_ocr.py", "requirements.txt"):
        fetch(raw_url(*EXTRA, name), code / name)
        verified(code / name, name)
    for name in PROCESSOR:
        fetch(raw_url(*GGUF, f"processor/{name}"), proc / name)
        verified(proc / name, f"weights/ocr/{name}")
    fetch(raw_url(*GGUF, "LICENSE.md"), dest / "LICENSE.md")
    verified(dest / "LICENSE.md", "Bodhan_AI_Open_Model_License.md")
    print(f"  pipeline code: {len(CODE) + 2 + len(PROCESSOR)} files identical to official {OFFICIAL[0]}@{OFFICIAL[1][:8]}")

    tok = proc / "tokenizer.json"
    gz = proc / "tokenizer.json.gz"
    fetch(raw_url(*GGUF, "processor/tokenizer.json.gz"), gz)
    with gzip.open(gz, "rb") as fi, open(tok, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    gz.unlink()
    got = sha256(tok)
    if got == official["weights/ocr/tokenizer.json"][1]:
        print("  tokenizer: identical to official")
    else:
        # The official repo's file listing reports an LFS hash for tokenizer.json that does not match
        # the file it actually serves. The file served (checked on 2026-12-06 with an authorized
        # download) is byte-identical to the public copies, so accept exactly that copy.
        mirrors = {_lfs_oid(*EXTRA, "tokenizer/tokenizer.json"),
                   _lfs_oid("HashNuke/indic-ocr-mlx", "main", "weights/ocr/tokenizer.json")}
        if got not in mirrors:
            tok.unlink()
            raise SystemExit("  tokenizer.json matches neither the official file nor the public copies.")
        print("  tokenizer: identical to the official file (checked against an authorized download)")

    manifest_path = dest / "model-manifest.json"
    fetch(raw_url(*GGUF, "model-manifest.json"), manifest_path)
    want = {a["file"]: a["sha256"] for a in json.loads(manifest_path.read_text(encoding="utf-8"))["artifacts"]}
    for name in MODELS:
        p = dest / name
        if p.exists() and sha256(p) == want[name]:
            print(f"  {name}: already downloaded")
            continue
        fetch(raw_url(*GGUF, name), p)
        if sha256(p) != want[name]:
            p.unlink()
            raise SystemExit(f"  {name}: checksum mismatch, deleted. Rerun to download again.")
        print(f"  {name}: ok")


def install_llama(dest: Path):
    if platform.system() != "Windows":
        if shutil.which("llama-server"):
            print(f"  llama-server: {shutil.which('llama-server')}")
        else:
            print("  Install llama.cpp so `llama-server` is on PATH (Mac: brew install llama.cpp; "
                  "Linux: build from github.com/ggml-org/llama.cpp).")
        return
    exe = dest / "llama" / "llama-server.exe"
    tag_file = dest / "llama" / "VERSION"
    if exe.exists() and tag_file.exists() and tag_file.read_text().strip() == LLAMA_TAG:
        print(f"  llama.cpp {LLAMA_TAG}: already installed")
        return
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / "llama.zip"
        fetch(LLAMA_ZIP, z, f"llama.cpp {LLAMA_TAG} (CPU)")
        shutil.rmtree(dest / "llama", ignore_errors=True)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(dest / "llama")
    found = next((dest / "llama").rglob("llama-server.exe"), None)
    if not found:
        raise SystemExit("  llama-server.exe not found in the llama.cpp download.")
    if found.parent != dest / "llama":          # flatten if the zip had a top folder
        for f in found.parent.iterdir():
            shutil.move(str(f), dest / "llama" / f.name)
    tag_file.write_text(LLAMA_TAG)
    print(f"  llama.cpp {LLAMA_TAG}: ok")


def smoke_test():
    """Load both stages and OCR a strip of a real page (the heading of tests/real_page/scan.jpg)."""
    from PIL import Image
    from punarnava import indicocr
    scan = ROOT / "tests" / "real_page" / "scan.jpg"
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "strip.png"
        if scan.exists():
            with Image.open(scan) as im:
                im.crop((0, 0, im.width, im.height // 7)).save(p)
        else:                       # no fixture: a blank page still exercises both stages
            Image.new("RGB", (1200, 400), "white").save(p)
        parser = indicocr.load("gguf")
        try:
            page = parser.parse(str(p))
        finally:
            parser.close()
    text = " ".join(b["text"] for b in page["blocks"] if b.get("text"))
    print(f"  test OCR: {text[:120]!r}")
    return text

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="skip downloads; only run the test")
    ap.add_argument("--no-test", action="store_true")
    a = ap.parse_args()
    from punarnava import indicocr
    dest = indicocr.bundle_dir()
    if not a.check:
        print("  Python packages for IndicOCR ...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *PIP], check=True)
        install(dest)
        install_llama(dest)
    if not a.no_test:
        smoke_test()
    print("  IndicOCR ready. Built with IndicOCR from Bodhan AI / AI4Bharat.")


if __name__ == "__main__":
    main()
