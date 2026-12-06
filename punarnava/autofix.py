"""Stage 4: safe, logged cleanup of raw OCR pages.

Every change is recorded in a log so nothing disappears silently.
What it does:
  * Unicode normalization (NFC, stray zero-width chars, spaces)
  * Removes page-number lines
  * Removes running headers/footers (lines repeated at page top/bottom across the book)
  * Removes stamp/catalogue lines (no Telugu, mostly digits), e.g. library stamps
  * Joins hard line breaks inside paragraphs; joins paragraphs split across pages
"""
from collections import Counter
from dataclasses import dataclass, field

import regex

from . import telugu

EDGE_LINES = 2           # how many lines at top/bottom of a page count as header/footer zone
HEADER_MIN_SHARE = 0.3   # a line must repeat on >=30% of pages to be a running header


@dataclass
class FixLog:
    entries: list = field(default_factory=list)

    def add(self, page: int, action: str, text: str):
        self.entries.append({"page": page, "action": action, "text": text})


def _key(line: str) -> str:
    """Header comparison key: drop digits/punctuation so 'వీరవల్లడు 17' == 'వీరవల్లడు 18'."""
    return regex.sub(r"[\d౦-౯\s\p{P}]", "", line)


def find_running_headers(pages: list[list[str]]) -> set[str]:
    if len(pages) < 3:
        return set()
    counts = Counter()
    for lines in pages:
        nonblank = [l for l in lines if l.strip()]
        zone = nonblank[:EDGE_LINES] + nonblank[-EDGE_LINES:]
        counts.update({_key(l) for l in zone if _key(l)})
    threshold = max(2, int(len(pages) * HEADER_MIN_SHARE))
    return {k for k, n in counts.items() if n >= threshold and len(k) <= 40}


def is_stamp_line(line: str) -> bool:
    """No Telugu at all and at least half digits: catalogue numbers, stamps, shelf marks."""
    s = line.strip()
    if not s or telugu.telugu_ratio(s) > 0:
        return False
    core = [c for c in s if not c.isspace()]
    digits = sum(c.isdigit() for c in core)
    return digits / len(core) >= 0.5


def _strip_markdown_heading(line: str) -> str:
    return regex.sub(r"^#{1,6}\s*", "", line)


def clean_page(lines: list[str], page_no: int, headers: set[str], log: FixLog) -> list[str]:
    nonblank_idx = [i for i, l in enumerate(lines) if l.strip()]
    edge = set(nonblank_idx[:EDGE_LINES] + nonblank_idx[-EDGE_LINES:])
    kept = []
    for i, line in enumerate(lines):
        bare = _strip_markdown_heading(line)
        if telugu.is_number_line(bare):
            log.add(page_no, "removed_page_number", line)
            continue
        if i in edge and _key(bare) in headers:
            log.add(page_no, "removed_running_header", line)
            continue
        if is_stamp_line(bare):
            log.add(page_no, "removed_stamp", line)
            continue
        kept.append(line)
    return kept


def to_paragraphs(lines: list[str]) -> list[str]:
    """Blank line = paragraph break. Lines inside a paragraph are joined.

    Verse (padyam) is hard to detect reliably, so lines starting with a verse
    marker like 'ఉ.', 'చ.', 'మ.', 'కం.', 'సీ.', 'తే.', 'ఆ.' keep their breaks.
    """
    paras, cur = [], []
    for line in lines + [""]:
        if not line.strip():
            if cur:
                paras.append(_join(cur))
                cur = []
        else:
            cur.append(line.strip())
    return paras


VERSE_MARK = regex.compile(r"^(ఉ|చ|మ|కం|సీ|తే|ఆ|శా|మత్త|గీ|ద్వి)\s*\.")


def _join(lines: list[str]) -> str:
    if any(VERSE_MARK.match(l) for l in lines):
        return "\n".join(lines)  # keep verse line structure
    out = lines[0]
    for nxt in lines[1:]:
        if out.endswith("-") and not out.endswith(" -"):
            out = out[:-1] + nxt          # word split with a hyphen
        else:
            out = out + " " + nxt
    return out


def autofix_book(raw_pages: list[str]) -> tuple[list[list[str]], FixLog]:
    """raw_pages: OCR markdown per page. Returns paragraphs per page + log."""
    log = FixLog()
    split = [telugu.normalize(p).split("\n") for p in raw_pages]
    headers = find_running_headers([[_strip_markdown_heading(l) for l in p] for p in split])
    pages = []
    for n, lines in enumerate(split, 1):
        kept = clean_page(lines, n, headers, log)
        pages.append(to_paragraphs(kept))

    # Join a paragraph that runs over a page break.
    for n in range(len(pages) - 1):
        cur, nxt = pages[n], pages[n + 1]
        if not cur or not nxt:
            continue
        last, first = cur[-1], nxt[0]
        if (not last.rstrip().endswith(telugu.SENTENCE_END)
                and not first.startswith("#")
                and "\n" not in last and "\n" not in first):
            cur[-1] = last.rstrip("-") + ("" if last.endswith("-") else " ") + first
            nxt.pop(0)
            log.add(n + 1, "joined_across_pages", f"{last[-30:]} ⟶ {first[:30]}")
    return pages, log
