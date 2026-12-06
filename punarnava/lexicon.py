"""Stage 7: the personal word list that learns from your proofreading.

Your lexicon lives with your library, not inside the app, so updating the app
never touches it (default ~/Punarnava/lexicon, follows PUNARNAVA_HOME):
  approved.txt      words you have confirmed are correct (incl. old spellings)
  corrections.tsv   wrong<TAB>right pairs you have fixed before
Base word lists (scripts/fetch_wordlists.sh) are read from <app>/data/lexicon/base/.
Plain UTF-8, one entry per line: safe to edit by hand and to back up.
"""
import os
import unicodedata
from pathlib import Path

from .telugu import key

APP_BASE = Path(__file__).resolve().parent.parent / "data" / "lexicon" / "base"


def default_root() -> Path:
    return Path(os.environ.get("PUNARNAVA_HOME", Path.home() / "Punarnava")) / "lexicon"


class Lexicon:
    def __init__(self, root: Path | None = None, base_dirs=(APP_BASE,)):
        self.root = Path(root) if root else default_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self.approved_path = self.root / "approved.txt"
        self.corrections_path = self.root / "corrections.tsv"
        self.approved: set[str] = self._read_words(self.approved_path)
        self.base: set[str] = set()
        for d in (*base_dirs, self.root / "base"):
            for f in sorted(Path(d).glob("*.txt")):
                self.base |= self._read_words(f)
        self._keys = {key(w) for w in self.approved | self.base}
        self.corrections: dict[str, str] = {}
        if self.corrections_path.exists():
            for line in self.corrections_path.read_text(encoding="utf-8").splitlines():
                if "\t" in line:
                    wrong, right = line.split("\t", 1)
                    self.corrections[wrong] = right

    @staticmethod
    def _read_words(path: Path) -> set[str]:
        if not path.exists():
            return set()
        return {unicodedata.normalize("NFC", w.strip())
                for w in path.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.startswith("#")}

    def known(self, word: str) -> bool:
        return key(word) in self._keys

    def approve(self, words):
        new = sorted(set(words) - self.approved)
        if new:
            self.approved |= set(new)
            self._keys |= {key(w) for w in new}
            with self.approved_path.open("a", encoding="utf-8") as f:
                f.writelines(w + "\n" for w in new)
        return new

    def add_correction(self, wrong: str, right: str):
        if self.corrections.get(wrong) == right:
            return
        self.corrections[wrong] = right
        with self.corrections_path.open("a", encoding="utf-8") as f:
            f.write(f"{wrong}\t{right}\n")
        self.approve([w for w in right.split() if w])

    def stats(self) -> dict:
        return {"approved": len(self.approved), "base": len(self.base),
                "corrections": len(self.corrections)}
