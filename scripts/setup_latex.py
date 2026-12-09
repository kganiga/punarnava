#!/usr/bin/env python3
"""Install LuaLaTeX for the print PDF: TinyTeX (a small TeX Live, ~75 MB download, ~300 MB on
disk) into data/TinyTeX/, plus the few LaTeX packages the book template uses. After this the
PDF is made fully offline. Without it, the app falls back to Typst (also offline).

  python scripts/setup_latex.py           # download, verify (SHA-256), extract, add packages
  python scripts/setup_latex.py --check   # compile a one-page Telugu test only

Windows only (TinyTeX's self-extracting archive). On Linux/macOS install TeX Live or TinyTeX
yourself so that `lualatex` is on PATH.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

VERSION = "v2026.12.04"
ASSET = f"TinyTeX-1-windows-{VERSION}.exe"
URL = f"https://github.com/rstudio/tinytex-releases/releases/download/{VERSION}/{ASSET}"
SHA256 = "2b2293bfbdf03557b5a680f32a6aaee7f35ec9653a776c4e215522b83155e8c0"
PACKAGES = ["luatex", "luaotfload", "fontspec", "geometry", "graphics", "tools", "l3kernel",
            "l3packages", "lm", "unicode-data", "etoolbox"]
TEX = ROOT / "data" / "TinyTeX"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def check() -> None:
    from punarnava import publish
    exe = publish.lualatex()
    if not exe:
        sys.exit("lualatex not found")
    with tempfile.TemporaryDirectory() as t:
        md = Path(t) / "book.md"
        md.write_text('---\ntitle: "పరీక్ష"\n---\n\n# ఒకటి\n\nవాఁడు ఱంపము తెచ్చెను. క్ష్మ శ్రీ ద్వా\n', encoding="utf-8")
        r = publish.to_pdf(md, Path(t) / "book.pdf", engine="lualatex")
        print(f"LuaLaTeX ok ({exe}); missing glyphs: {r['missing_glyphs'] or 'none'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check()
    if os.name != "nt":
        sys.exit("On Linux/macOS install TeX Live or TinyTeX so that lualatex is on PATH.")
    from setup_indicocr import fetch
    bindir = TEX / "bin" / "windows"
    if not (bindir / "lualatex.exe").exists():
        dl = ROOT / "data" / "downloads" / ASSET
        if not (dl.exists() and sha256(dl) == SHA256):
            fetch(URL, dl, ASSET)
            if sha256(dl) != SHA256:
                dl.unlink()
                sys.exit("TinyTeX download failed its SHA-256 check; deleted. Rerun to retry.")
        print("  extracting TinyTeX ...")
        subprocess.run([str(dl), "-y", f"-o{TEX.parent}"], check=True, creationflags=NO_WINDOW)
    tlmgr = bindir / "tlmgr.bat"
    print("  adding LaTeX packages (tlmgr) ...")
    subprocess.run([str(tlmgr), "install", *PACKAGES], check=False)
    subprocess.run([str(bindir / "luaotfload-tool.exe"), "--update"], check=False, creationflags=NO_WINDOW)
    check()


if __name__ == "__main__":
    main()
