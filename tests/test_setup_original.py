"""scripts/setup_original.py: files are taken only when they match the official hashes."""
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import setup_original as so  # noqa: E402


def _want(data: bytes, lfs: bool):
    sha1 = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    return (len(data), sha1, hashlib.sha256(data).hexdigest() if lfs else None)


@pytest.fixture
def files():
    return {"indic_ocr.py": (b"print('x')\n", False),
            "weights/ocr/model-00001-of-00001.safetensors": (b"\0weights" * 50, True)}


def _setup(tmp_path, monkeypatch, files):
    monkeypatch.setattr(so, "HANDOFF_DIR", tmp_path / "none")
    monkeypatch.setattr(so, "hf_cache_snapshot", lambda: None)
    return {k: _want(v, lfs) for k, (v, lfs) in files.items()}


def test_copies_matching_folder(tmp_path, monkeypatch, files):
    want = _setup(tmp_path, monkeypatch, files)
    src = tmp_path / "copy"
    for rel, (data, _) in files.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(data)
    dest = tmp_path / "dest"
    assert so.install(dest, src, "", want) == 0
    assert all(so.matches(dest / rel, w) for rel, w in want.items())


def test_tampered_copy_is_not_used(tmp_path, monkeypatch, files):
    want = _setup(tmp_path, monkeypatch, files)
    src = tmp_path / "copy"
    for rel, (data, _) in files.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(data + b"evil")
    with pytest.raises(SystemExit) as e:
        so.install(tmp_path / "dest", src, "", want)
    assert e.value.code == so.EXIT_NEED_TOKEN


def test_bad_download_is_deleted(tmp_path, monkeypatch, files):
    want = _setup(tmp_path, monkeypatch, files)
    seen = []

    def fake_download(rel, dest, size, token):
        seen.append(token)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x" * size)

    monkeypatch.setattr(so, "download", fake_download)
    dest = tmp_path / "dest"
    with pytest.raises(SystemExit):
        so.install(dest, None, "hf_secret", want)
    assert seen == ["hf_secret"]
    assert not any(p.is_file() for p in dest.rglob("*"))


def test_wanted_skips_pictures():
    assert so.wanted("weights/ocr/tokenizer.json")
    assert not so.wanted("assets/diagram.png")
    assert not so.wanted("indic-ocr-banner.png")
    assert not so.wanted("install.sh")
