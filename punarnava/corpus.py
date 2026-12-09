"""Telugu Wikipedia word forms, as a compact lookup (data/lexicon/te_wiki.u64).

Dictionaries list headwords; running Telugu text is mostly inflected forms (వేస్తున్న,
తెలుసుకుంటే) that no dictionary holds. The Wikipedia word list (5.3 million forms) has them,
but it has no counts, so it also holds typos. It is therefore used only as weak evidence:
  * Review does not list a word as "Not in dictionary" when Wikipedia has it, but every
    stronger check (1 letter from a common word in this book, debris, mixed script ...) still runs;
  * auto-clean may join a word split across two lines when Wikipedia has the joined form.

Stored as sorted 64-bit hashes (about 42 MB on disk) and loaded once, on first use: a Python set
of the words would take over half a gigabyte of memory.

Build it with:  python scripts/fetch_wordlists.py --wiki
"""
import hashlib
import threading
import unicodedata
from pathlib import Path

from .telugu import key

INDEX = Path(__file__).resolve().parent.parent / "data" / "lexicon" / "te_wiki.u64"
_lock = threading.Lock()
_arr = None


def word_hash(word: str) -> int:
    k = key(unicodedata.normalize("NFC", word))
    return int.from_bytes(hashlib.blake2b(k.encode("utf-8"), digest_size=8).digest(), "little")


def available(path: Path = INDEX) -> bool:
    return path.exists()


def _load(path: Path = INDEX):
    global _arr
    if _arr is None:
        with _lock:
            if _arr is None:
                import numpy as np
                _arr = np.fromfile(str(path), dtype="<u8") if path.exists() else np.zeros(0, "<u8")
    return _arr


def has(word: str) -> bool:
    """True if Telugu Wikipedia uses this exact form (joiners ignored)."""
    arr = _load()
    if not len(arr):
        return False
    import numpy as np
    h = np.uint64(word_hash(word))
    i = int(np.searchsorted(arr, h))
    return bool(i < len(arr) and arr[i] == h)


def build(words, out: Path = INDEX) -> int:
    """Write the index from an iterable of words. Returns how many distinct forms."""
    import numpy as np
    hs = np.fromiter((word_hash(w) for w in words if w.strip()), dtype="<u8")
    hs = np.unique(hs)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    hs.tofile(str(tmp))
    tmp.replace(out)
    global _arr
    _arr = None
    return len(hs)
