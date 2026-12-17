#!/usr/bin/env python3
"""Install the ORIGINAL IndicOCR weights (bodhan-ai/indic-ocr, ~1.9 GB) into data/indicocr/original/,
without logging this computer in to Hugging Face.

  python scripts/setup_original.py                 # get the files, verify every one
  python scripts/setup_original.py --from D:\\copy  # take them from a folder someone gave you
  python scripts/setup_original.py --check         # only verify what is installed

Where the files come from, first match wins:
  1. --from FOLDER, or an "indic-ocr-original" folder next to install.bat: a copy of the model
     folder (data\\indicocr\\original from another install, or a Hugging Face snapshot).
  2. This computer's own Hugging Face cache, if bodhan-ai/indic-ocr was downloaded before.
  3. A download from the official repo with a read token: HF_TOKEN (install.ps1 asks for one and
     passes it this way), or hf_token.txt next to install.bat. The token is sent only to
     huggingface.co for these files. It is never saved, printed or used to log in, and
     hf_token.txt is ignored by git. Exit code 3 means a token is needed, 4 that it was refused.

Every file, wherever it came from, must match the official repo's published hashes at the pinned
revision (git SHA-1 for small files, SHA-256 for the weights) or it is deleted. Afterwards the app
runs fully offline.

IndicOCR is under the Indic Open Model License v1.0 (copy in the folder), which allows passing on
copies with this notice. "Built with IndicOCR from Bodhan AI / AI4Bharat."
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

REPO, REV = "bodhan-ai/indic-ocr", "cd50d301d0e17e8ecb32fc49c8ccbd7914dcfc25"
TOKEN_FILE = ROOT / "hf_token.txt"
HANDOFF_DIR = ROOT / "indic-ocr-original"
SKIP_PREFIX = ("assets/",)
EXIT_NEED_TOKEN, EXIT_TOKEN_REFUSED = 3, 4     # install.ps1 asks for a token on these
SKIP_SUFFIX = (".png", ".jpg", ".gitattributes")
SKIP_NAMES = {"install.sh"}


def wanted(path: str) -> bool:
    return not (path.startswith(SKIP_PREFIX) or path.endswith(SKIP_SUFFIX) or path in SKIP_NAMES)


def read_token() -> str:
    tok = os.environ.get("HF_TOKEN", "").strip()
    if not tok and TOKEN_FILE.is_file():
        tok = TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
    return tok


def _open(url: str, token: str = "", start: int = 0, timeout: int = 600):
    h = {"User-Agent": "punarnava-setup"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if start:
        h["Range"] = f"bytes={start}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)


# SHA-256 of the large files at REV, from an authorized download of the official repo. Without a
# token the public listing of this gated repo masks them ("****..."), and for tokenizer.json even
# the authorized listing gives a hash that is not the file's. Sizes still come from the listing.
PINNED_SHA256 = {
    "weights/layout/model.safetensors": "051fa9741b713f164eef74ef25b88defa87670ab64995cfe431d413685bf0a3f",
    "weights/ocr/model-00001-of-00001.safetensors": "40f6a5ce321d65ce18db429c9e8c8b2d2d22d4ec7d71737d150cc0a6edf9ae5f",
    "weights/ocr/tokenizer.json": "aa502d4d33e68344b0702e5dfd90466bc1e152d36ed906bad34c48dfd3e06d41",
}


def official_files(token: str = "") -> dict:
    """{path: (size, git_sha1, sha256 or None)} for the files we need, from the official listing."""
    url = f"https://huggingface.co/api/models/{REPO}/tree/{REV}?recursive=true"
    with _open(url, token, timeout=60) as r:
        tree = json.load(r)
    out = {}
    for x in tree:
        if x["type"] == "file" and wanted(x["path"]):
            s256 = (x.get("lfs") or {}).get("oid")
            if s256 is not None:
                s256 = PINNED_SHA256.get(x["path"], s256)
                if not (len(s256) == 64 and all(c in "0123456789abcdef" for c in s256)):
                    raise SystemExit(f"  {x['path']}: no published hash to check it against. Update Punarnava.")
            out[x["path"]] = (x["size"], x["oid"], s256)
    return out


def git_blob_sha1(path: Path) -> str:
    h = hashlib.sha1(b"blob %d\0" % path.stat().st_size)
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def matches(path: Path, want) -> bool:
    size, sha1, s256 = want
    if not path.is_file() or path.stat().st_size != size:
        return False
    return sha256(path) == s256 if s256 else git_blob_sha1(path) == sha1


def download(rel: str, dest: Path, size: int, token: str):
    """Download with resume (a .part file is continued on the next run)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have >= size:
        part.unlink()
        have = 0
    url = f"https://huggingface.co/{REPO}/resolve/{REV}/{rel}"
    try:
        r = _open(url, token, have)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(f"  Hugging Face refused the token ({e.code}). The account that made the token must have\n"
                  f"  accepted the conditions at https://huggingface.co/{REPO}, and a fine-grained token\n"
                  f"  needs read access to that repo. The 8-bit model still works without it.")
            raise SystemExit(EXIT_TOKEN_REFUSED)
        raise
    with r:
        if have and r.status != 206:        # server ignored the range: start over
            have = 0
        with open(part, "ab" if have else "wb") as f:
            done = have
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if size > 20 << 20:
                    print(f"\r  {rel}: {done >> 20} / {size >> 20} MB", end="", flush=True)
    if size > 20 << 20:
        print()
    os.replace(part, dest)


def hf_cache_snapshot():
    try:
        from huggingface_hub import snapshot_download
        return Path(snapshot_download(REPO, revision=REV, local_files_only=True))
    except Exception:
        try:
            from huggingface_hub import snapshot_download
            return Path(snapshot_download(REPO, local_files_only=True))
        except Exception:
            return None


def install(dest: Path, source: Path | None, token: str, files: dict) -> int:
    sources = [s for s in (source, HANDOFF_DIR if HANDOFF_DIR.is_dir() else None, hf_cache_snapshot()) if s]
    fetched = 0
    for rel, want in sorted(files.items()):
        p = dest / rel
        if matches(p, want):
            continue
        for s in sources:
            if matches(s / rel, want):
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(s / rel, p)
                print(f"  {rel}: copied from {s}")
                break
        else:
            if not token:
                print("  No copy of the original weights found and no Hugging Face token given.")
                raise SystemExit(EXIT_NEED_TOKEN)
            download(rel, p, want[0], token)
            fetched += 1
        if not matches(p, want):
            p.unlink(missing_ok=True)
            raise SystemExit(f"  {rel}: does not match the official file; deleted. Rerun to try again.")
    (dest / "REVISION").write_text(f"{REPO}@{REV}\n", encoding="utf-8")
    return fetched


def main():
    from punarnava import indicocr
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", type=Path, help="folder holding a copy of the model files")
    ap.add_argument("--check", action="store_true", help="only verify the installed files")
    a = ap.parse_args()
    dest = indicocr.original_dir()
    token = read_token()
    try:
        files = official_files(token)
    except urllib.error.HTTPError as e:
        if token and e.code in (401, 403):
            print(f"  Hugging Face refused the token ({e.code}): check that it was copied whole and not revoked.")
            raise SystemExit(EXIT_TOKEN_REFUSED)
        raise SystemExit(f"  Could not read the official file list from huggingface.co ({e}). Rerun when online.")
    except Exception as e:
        raise SystemExit(f"  Could not read the official file list from huggingface.co ({e}). Rerun when online.")
    if a.check:
        bad = [rel for rel, w in files.items() if not matches(dest / rel, w)]
        if bad:
            raise SystemExit(f"  {len(bad)} file(s) missing or damaged, e.g. {bad[0]}. Run without --check.")
        print(f"  Original IndicOCR: all {len(files)} files match the official {REPO}@{REV[:8]}")
        return
    if a.source and not a.source.is_dir():
        raise SystemExit(f"  --from {a.source}: not a folder")
    print(f"  into {dest}")
    n = install(dest, a.source, token, files)
    print(f"  Original IndicOCR ready: {len(files)} files identical to official {REPO}@{REV[:8]}"
          + (f" ({n} downloaded)" if n else "") + ". Built with IndicOCR from Bodhan AI / AI4Bharat.")


if __name__ == "__main__":
    main()
