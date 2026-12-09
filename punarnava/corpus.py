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
# Common Telugu word forms: seen at least 3 times in the Leipzig Telugu corpora AND at least 10
# times in CC-100 Telugu, and not a likely OCR letter-swap of a far more common word.
# Built by scripts/build_common_words.py. Used only when the user turns it on (Review settings).
COMMON = INDEX.with_name("te_common.u64")
_lock = threading.Lock()
_arrs: dict = {}


def word_hash(word: str) -> int:
    k = key(unicodedata.normalize("NFC", word))
    return int.from_bytes(hashlib.blake2b(k.encode("utf-8"), digest_size=8).digest(), "little")


def available(path: Path = INDEX) -> bool:
    return path.exists()


def _load(path: Path = INDEX):
    arr = _arrs.get(path)
    if arr is None:
        with _lock:
            arr = _arrs.get(path)
            if arr is None:
                import numpy as np
                arr = np.fromfile(str(path), dtype="<u8") if path.exists() else np.zeros(0, "<u8")
                _arrs[path] = arr
    return arr


def has(word: str, path: Path = INDEX) -> bool:
    """True if the list at path (default: Telugu Wikipedia) has this exact form (joiners ignored)."""
    arr = _load(path)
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
    _arrs.pop(out, None)
    return len(hs)
