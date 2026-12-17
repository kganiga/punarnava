"""OCR repetition loops: the recognizer sometimes gets stuck and writes the same few tokens until
it hits its length limit ("... ... ..." or "నాటకమునకు, నాటకమునకు, ..." for a whole page).

Two signals, both far from anything real text does:
  * one unit (1 to 40 characters, e.g. a word, "...", a phrase) repeated back to back at least
    MIN_REPEATS times and covering at least MIN_SPAN characters. A poem refrain repeats a line a
    few times with other lines between; an ellipsis is a handful of dots. Neither comes close.
  * the text is long and compresses (zlib) to under RATIO of its size. Real Telugu prose sits at
    0.26-0.30 (a whole book measured); loops at 0.006-0.05.

find() says where the loop starts; trim() keeps the text before it plus one copy of the unit.
"""
import zlib

import regex

MIN_REPEATS = 10
MIN_SPAN = 60
MIN_SPAN_MARKS = 200     # a unit of only dots/dashes/marks: table-of-contents leaders, rules
RATIO = 0.08
RATIO_MIN_LEN = 1000

# a unit of 1-40 characters starting a word (so never mid-akshara), then itself again 9+ times, spaces allowed between
_RUN = regex.compile(r"(?<!\S)(\S.{0,39}?)(?:\s*\1){%d,}" % (MIN_REPEATS - 1), regex.DOTALL)


def find(text: str):
    """(start, unit) of the first repetition loop in text, or None."""
    if not text or len(text) < MIN_SPAN:
        return None
    for m in _RUN.finditer(text, timeout=5):
        unit = m.group(1)
        if _in_table(text, m.start()):
            continue                     # markdown table rows repeat "| --- |" by design
        need = MIN_SPAN if regex.search(r"[\p{L}\p{N}]", unit) else MIN_SPAN_MARKS
        if m.end() - m.start() >= need:
            # back up to the first copy of the unit (the match may start mid-unit)
            s = m.start()
            while s >= len(unit) and text[s - len(unit):s] == unit:
                s -= len(unit)
            return s, unit
    if len(text) >= RATIO_MIN_LEN and not text.lstrip().startswith("|") and ratio(text) < RATIO:
        # compresses like a loop but no exact repeat: cut where the rest compresses badly
        step = max(20, len(text) // 50)
        for s in range(0, len(text) - RATIO_MIN_LEN // 2, step):
            if ratio(text[s:]) < RATIO:
                return s, ""
        return 0, ""
    return None


def _in_table(text: str, at: int) -> bool:
    line = text[text.rfind("\n", 0, at) + 1:].lstrip()
    return line.startswith("|")


def where(text: str):
    """find(), but a pattern that runs too long counts as a loop at the start."""
    try:
        return find(text)
    except TimeoutError:
        return 0, ""


def ratio(text: str) -> float:
    b = text.encode("utf-8")
    return len(zlib.compress(b)) / len(b) if b else 1.0


def is_loop(text: str) -> bool:
    return where(text) is not None


def trim(text: str) -> str:
    """The text before the loop, plus one copy of the repeated unit."""
    hit = where(text)
    if hit is None:
        return text
    s, unit = hit
    return text[:s + len(unit)].strip()


def page_loops(page: dict) -> list[int]:
    """Block orders of a saved page JSON whose text still loops."""
    return [b.get("order", i) for i, b in enumerate(page.get("blocks", [])) if is_loop(b.get("text") or "")]
