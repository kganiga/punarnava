"""Book-level lexicon: learn this book's own vocabulary and its recurring OCR letter confusions,
then repair what the evidence makes near-certain and leave the rest to review.

An OCR model reads each line on its own; it does not know that the book spells the detective's
name వాలిగారు forty times. A word read once as వారిగారు, while వాలిగారు is all over the book,
is almost certainly a misread. This module uses that book-wide evidence in two places:

1. Line-break splits (used by autofix._line_join). Narrow-column books break words across lines
   with no hyphen: ఈశ్వ / రమ్మకు. The halves are rejoined when the joined word is attested
   (a dictionary, the book itself mid-line, or a book word + a case ending) and the two halves
   are not both real words. Two real words side by side always stay two words.

2. Letter confusions (fix_book). A word seen once, in no dictionary and not common Telugu, that
   differs by one consonant from a word used often in this book is a candidate. The pair of
   letters (ర for ల, చ for వ...) is a *confusion*. It is fixed automatically only when:
     * the letter pair is a confusion already confirmed: it recurs in at least two different
       word pairs of this book, or you corrected it by hand in an earlier book (corrections.tsv);
     * there is exactly one such frequent word, used at least FIX_MIN_COUNT times;
     * both letters are consonants (vowel signs change grammar: వచ్చాను / వచ్చేను are both real);
     * neither side touches the 1900s letters ఱ or ఁ, or the ల/ళ and ర/ఱ spelling pairs, which
       books really do mix.
   Every automatic fix is logged with its evidence and shown in Review as "Fixed automatically",
   with the printed reading one key away. Everything weaker stays a suggestion in Review.

The whole thing is offline and deterministic; nothing here calls a model.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import regex

from . import telugu

TEL = r"ఀ-౿‌‍"
WORD = regex.compile(rf"[{TEL}]+")

FIX_MIN_COUNT = 4        # the right word must be used at least this often in the book
RECUR_PAIRS = 2          # a letter confusion must show up in this many different word pairs
CONSONANTS = {chr(c) for c in range(0x0C15, 0x0C3A)}
# Spelling pairs that real books mix (వెళ్లాడు / వెళ్ళాడు, old ఱ): never "fixed".
PROTECTED = {frozenset("లళ"), frozenset("రఱ")}
ARCHAIC = set("ఱఁ")


# ---------------------------------------------------------------- evidence

@dataclass
class BookWords:
    """Word counts for one book. interior: tokens that are not the first or last word of an OCR
    line, so a line-break fragment (ఈశ్వ, రమ్మకు) never counts as evidence for itself.
    pairs: two words side by side inside a line (proof that "w1 w2" is written as two words)."""
    all: Counter = field(default_factory=Counter)
    interior: Counter = field(default_factory=Counter)
    pairs: Counter = field(default_factory=Counter)

    @classmethod
    def from_raw(cls, pages: list[str]) -> "BookWords":
        bw = cls()
        for page in pages:
            for line in page.split("\n"):
                ws = [telugu.key(w) for w in WORD.findall(line)]
                bw.all.update(ws)
                bw.interior.update(ws[1:-1])
                bw.pairs.update(zip(ws, ws[1:]))
        return bw


@dataclass
class Evidence:
    """What we know about words, from strongest to weakest. Every field is optional.
    strong: in a curated dictionary as written (Brown, Janapada, Hunspell, your lexicon);
    known: a dictionary word or a known stem + ending; common: common in Telugu corpora (these
    lists also hold line-break fragments such as తుంది, so they never prove a word stands alone);
    seen: Telugu Wikipedia forms (weakest: typos and fragments too)."""
    book: BookWords
    known: object = None
    strong: object = None
    common: object = None
    seen: object = None

    def _f(self, fn, w):
        return bool(fn and fn(w))

    def attested(self, w: str, wiki: bool = True) -> bool:
        """Good evidence that w is a real word: a dictionary (or stem + ending), used inside a
        line in this book, a book word used twice + an ending, common Telugu, or (with wiki)
        Telugu Wikipedia."""
        k = telugu.key(w)
        if self._f(self.known, k) or self.book.interior[k] >= 1:
            return True
        if any(self.book.interior[st] >= 2 for st in telugu.stems(k)):
            return True
        return self._f(self.common, k) or (wiki and self._f(self.seen, k))

    def word(self, w: str, first: bool) -> bool:
        """w stands on its own: a dictionary has it (as written, or a dictionary stem + a case
        ending: దూరం + లో), or this book uses it twice or more inside a line. Not the corpus
        lists, which hold fragments. A one-akshara second half (కి, ని, లో) is an ending."""
        k = telugu.key(w)
        if not first and len(telugu.graphemes(k)) < 2:
            return False
        return self._f(self.strong, k) or self._f(self.known, k) or self.book.interior[k] >= 2


GEMINATE = regex.compile(r"^([\u0c15-\u0c39])\u0c4d\1")


def should_join(w1: str, w2: str, ev: Evidence) -> bool:
    """A line ended with w1 and the next began with w2: was one word broken by the line end?"""
    if telugu.starts_with_mark(w2):
        return True                       # no word starts with a vowel sign
    joined = w1 + w2
    if GEMINATE.match(telugu.key(w2)):
        return True                       # no word starts with a doubled letter (న్నారు)
    if ev.book.pairs[(telugu.key(w1), telugu.key(w2))]:
        return False                      # the book writes these two words apart mid-line
    if not ev.word(w2, first=False):
        if ev.word(w1, first=True):
            # a real word, then something unlisted (మూడు / రోజుల్లోనే): Wikipedia holds such
            # run-together pairs too, so it takes a dictionary, the book or common Telugu
            return ev.attested(joined, wiki=False)
        return ev.attested(joined)
    # both halves are words (వాలి + గారు): join only if the book itself writes them together
    # (as one token, twice or more) and never apart inside a line
    k = telugu.key(joined)
    return ev.book.all[k] >= 2 or (ev.book.all[k] >= 1 and ev._f(ev.strong, k))


# ---------------------------------------------------------------- confusions

def one_substitution(a: str, b: str):
    """(x, y) if a and b (same length, joiners ignored) differ in exactly one code point."""
    a, b = telugu.key(a), telugu.key(b)
    if len(a) != len(b) or a == b:
        return None
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return diff[0] if len(diff) == 1 else None


def allowed_pair(x: str, y: str) -> bool:
    return (x in CONSONANTS and y in CONSONANTS and frozenset((x, y)) not in PROTECTED
            and x not in ARCHAIC and y not in ARCHAIC)


def learned_pairs(corrections: dict) -> Counter:
    """Letter confusions you fixed by hand before (corrections.tsv): wrong letter -> right letter."""
    out = Counter()
    for wrong, right in (corrections or {}).items():
        p = one_substitution(wrong, right)
        if p and allowed_pair(*p):
            out[frozenset(p)] += 1
    return out


@dataclass
class Candidate:
    word: str            # as read
    fix: str             # the book's frequent word (with the same ending)
    pair: tuple          # (letter read, letter meant)
    count: int           # how often the fixed form (or its stem) is used in the book


def candidates(book: Counter, known, common=None, rare: int = 1, min_count: int = 3) -> dict:
    """word -> [Candidate]: rare unknown words one consonant away from a frequent book word.
    Also matches through a case ending: వారిగారికి against frequent వాలిగారు's stem."""
    freq = {w: n for w, n in book.items() if n >= min_count and len(telugu.graphemes(w)) >= 3}
    # index frequent words by (length, position-masked form) for a fast one-substitution lookup
    masks = defaultdict(list)
    for w in freq:
        for i in range(len(w)):
            masks[w[:i] + "\0" + w[i + 1:]].append(w)

    def near(k):
        out = set()
        for i in range(len(k)):
            out.update(masks.get(k[:i] + "\0" + k[i + 1:], ()))
        out.discard(k)
        return out

    found = {}
    for w, n in book.items():
        if n > rare or len(telugu.graphemes(w)) < 3:
            continue
        if (known and known(w)) or (common and common(w)):
            continue
        cands = []
        for c in near(w):
            p = one_substitution(w, c)
            if p and allowed_pair(*p):
                cands.append(Candidate(w, c, p, freq[c]))
        if not cands:                      # through an ending: stem of w ~ a frequent word
            for st in telugu.stems(w):
                ending = w[len(st):]
                for c in near(st):
                    p = one_substitution(st, c)
                    if p and allowed_pair(*p):
                        cands.append(Candidate(w, c + ending, p, freq[c]))
                if cands:
                    break
        if cands:
            found[w] = cands
    return found


def book_pairs(found: dict) -> Counter:
    """How many different word pairs show each letter confusion in this book (either way round:
    a ర/ల mix-up is one confusion, whichever letter was printed)."""
    seen = defaultdict(set)
    for w, cands in found.items():
        for c in cands:
            seen[frozenset(c.pair)].add((w, c.fix))
    return Counter({p: len(s) for p, s in seen.items()})


@dataclass
class Decision:
    word: str
    fix: str
    pair: tuple
    count: int
    evidence: str
    auto: bool


def decide(pages: list[list[str]], known, common=None, corrections=None, seen=None) -> dict:
    """word -> Decision for every confusion candidate in the book (auto or suggestion only).
    seen (optional, Telugu Wikipedia forms): a word found there is never fixed automatically.
    Real case: రాసాల చేనిలో (in the ragi field) is one letter from the book's frequent
    చేతిలో (in the hand), and no dictionary lists the inflected చేనిలో; Wikipedia does."""
    counts = Counter(telugu.key(w) for paras in pages for p in paras for w in WORD.findall(p))
    found = candidates(counts, known, common)
    pairs = book_pairs(found)
    learned = learned_pairs(corrections)
    out = {}
    for w, cands in found.items():
        best = max(cands, key=lambda c: c.count)
        p = best.pair
        recur, past = pairs[frozenset(p)], learned[frozenset(p)]
        ev = (f"{best.fix} is used {best.count}× in this book; '{p[0]}' read for '{p[1]}' "
              f"in {recur} word pair(s) here" + (f", fixed by you {past}× before" if past else ""))
        auto = (len(cands) == 1 and best.count >= FIX_MIN_COUNT
                and (recur >= RECUR_PAIRS or past >= 1) and not (seen and seen(w)))
        out[w] = Decision(w, best.fix, p, best.count, ev, auto)
    return out


def fix_book(pages: list[list[str]], known, common=None, corrections=None, seen=None):
    """Apply the automatic fixes. Returns (pages, changes, decisions); changes are
    {page, para, start, old, new, evidence} with page numbered from 1."""
    decisions = decide(pages, known, common, corrections, seen)
    auto = {w: d for w, d in decisions.items() if d.auto}
    changes = []
    if not auto:
        return pages, changes, decisions
    out = []
    for pg, paras in enumerate(pages, 1):
        new_paras = []
        for pi, text in enumerate(paras):
            parts, last, shift = [], 0, 0
            for m in WORD.finditer(text):
                d = auto.get(telugu.key(m.group()))
                if not d:
                    continue
                parts.append(text[last:m.start()])
                parts.append(d.fix)
                changes.append({"page": pg, "para": pi, "start": m.start() + shift,
                                "old": m.group(), "new": d.fix, "evidence": d.evidence})
                shift += len(d.fix) - len(m.group())
                last = m.end()
            parts.append(text[last:])
            new_paras.append("".join(parts))
        out.append(new_paras)
    return out, changes, decisions
