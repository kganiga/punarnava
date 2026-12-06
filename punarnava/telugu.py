"""Telugu text helpers: normalization, grapheme-aware tokenization, distance."""
import unicodedata

import regex

TELUGU_BLOCK = (0x0C00, 0x0C7F)

# A "word" = a run of Telugu letters/marks, optionally with ZWJ/ZWNJ inside.
WORD_RE = regex.compile(r"[ఀ-౿‌‍]+")
# Any token that mixes Telugu with Latin letters or digits (a common OCR artefact).
MIXED_RE = regex.compile(r"\S*[ఀ-౿]\S*")

TELUGU_DIGITS = "౦౧౨౩౪౫౬౭౮౯"
SENTENCE_END = tuple('.?!।॥"”\')')


def is_telugu_char(ch: str) -> bool:
    return TELUGU_BLOCK[0] <= ord(ch) <= TELUGU_BLOCK[1]


def telugu_ratio(s: str) -> float:
    letters = [c for c in s if not c.isspace()]
    if not letters:
        return 0.0
    return sum(is_telugu_char(c) for c in letters) / len(letters)


def normalize(text: str) -> str:
    """Safe normalization only: NFC, strip BOM/stray control chars, tidy spaces.

    ZWJ/ZWNJ are kept: they change how Telugu conjuncts render.
    """
    text = unicodedata.normalize("NFC", text)
    text = text.replace("﻿", "").replace(" ", " ")
    text = regex.sub(r"[​⁠]", "", text)  # zero-width space / word joiner
    text = regex.sub(r"[ \t]+", " ", text)
    text = regex.sub(r" *\n *", "\n", text)
    return text.strip()


def graphemes(word: str) -> list[str]:
    """Split into user-perceived characters (aksharas, roughly)."""
    return regex.findall(r"\X", word)


def words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def starts_with_mark(word: str) -> bool:
    """A Telugu word cannot begin with a vowel sign or virama: a strong OCR-error signal."""
    return bool(word) and unicodedata.category(word[0]) in ("Mn", "Mc")


def is_mixed_script(token: str) -> bool:
    """Telugu glued to Latin letters or ASCII digits, e.g. 'వచ్చి3' or 'ఆమెl'."""
    has_te = any(is_telugu_char(c) for c in token)
    has_other = any(c.isascii() and c.isalnum() for c in token)
    return has_te and has_other


def is_number_line(line: str) -> bool:
    s = regex.sub(r"[\s\-–—.()\[\]|]", "", line)
    return bool(s) and all(c.isdigit() or c in TELUGU_DIGITS for c in s)


JOINERS_RE = regex.compile(r"[‌‍]")


def key(word: str) -> str:
    """Lookup form: joiners only change rendering (హక్‌కి vs హక్కి-style), not identity."""
    return JOINERS_RE.sub("", word)


# Common case endings / postpositions / clitics, longest first. A word = known stem + one
# of these is treated as known (e.g. టామ్‌పై, హక్‌తోనూ, బెలూన్‌లో, పాత్రల).
SUFFIXES = sorted({
    "లోంచి", "లోనుంచి", "లోనూ", "లోని", "లోకి", "లో", "తోనూ", "తోటి", "తో",
    "లకు", "లకి", "లను", "లతో", "లలో", "లది", "ల", "లు", "లూ",
    "కి", "కు", "కీ", "ని", "ను", "నీ", "నూ", "పై", "మీద", "మీదా", "గా", "దే", "దీ",
    "కోసం", "వరకు", "దాకా", "లాగా", "లా", "కన్నా", "నుంచి", "నుండి", "చేత", "వల్ల",
    "కని",
    # Deliberately NOT included: bare vowel signs (ా ే ో ీ ూ). A wrong final vowel sign
    # is one of the most common OCR errors, so those must stay visible.
}, key=len, reverse=True)


def is_inflection_of(word: str, stem: str) -> bool:
    """word == stem + a real ending (హక్‌కి of హక్), joiners ignored."""
    w, st = key(word), key(stem)
    return w.startswith(st) and w[len(st):] in SUFFIXES


def stems(word: str, min_graphemes: int = 2):
    """Possible stems after removing one common ending (joiner-free)."""
    w = key(word)
    for suf in SUFFIXES:
        if w.endswith(suf) and len(w) > len(suf):
            stem = w[: -len(suf)]
            if len(graphemes(stem)) >= min_graphemes:
                yield stem


JUNK_INSIDE = regex.compile(r"[ఀ-౿][\[\]{}|॥।<>~^_*#@\\=+]+[ఀ-౿]"
                            r"|[\[\]{}|<>~^_*#@\\]+[ఀ-౿]|[ఀ-౿][\[\]{}|<>~^_*#@\\॥]+")
REPEATED = regex.compile(r"(\X)\1{3,}")


def is_junk_token(token: str) -> bool:
    """OCR debris: brackets/bars glued to Telugu (నము[దపు) or 4+ repeated aksharas (౧౧౧౧౧)."""
    return bool(JUNK_INSIDE.search(token) or REPEATED.search(token))


def char_distance(a: str, b: str) -> int:
    """Plain Levenshtein on code points (joiners ignored): finer than aksharas,
    so స్వేచ్చ is 1 from స్వేచ్ఛ but 3 from పచ్చ."""
    a, b = key(a), key(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def grapheme_distance(a: str, b: str, limit: int = 2) -> int:
    """Levenshtein distance counted in graphemes, early-exit above `limit`."""
    ga, gb = graphemes(a), graphemes(b)
    if abs(len(ga) - len(gb)) > limit:
        return limit + 1
    prev = list(range(len(gb) + 1))
    for i, ca in enumerate(ga, 1):
        cur = [i] + [0] * len(gb)
        for j, cb in enumerate(gb, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]
