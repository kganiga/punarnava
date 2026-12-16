"""Stage 4: safe, logged cleanup of raw OCR pages.

Every change is recorded in a log so nothing disappears silently.
What it does:
  * Unicode normalization (NFC, stray zero-width chars, spaces)
  * Removes page-number lines
  * Removes running headers/footers (lines repeated at page top/bottom across the book)
  * Removes stamp/catalogue lines (no Telugu, mostly digits), e.g. library stamps
  * Joins hard line breaks inside paragraphs; joins paragraphs split across pages
  * A word broken at a line end (అనుభవి / స్తున్నారు) is joined back without a space, and
    two words run together (నందుకున్నఅమెరికన్) are split, but only when a word list says so
  * Punctuation spacing: no space before , . ; : ! ?  and none inside quotation marks
"""
from collections import Counter
from dataclasses import dataclass, field

import regex

from . import booklex, footnotes, loops, telugu
from .figures import is_figure_line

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
        if is_figure_line(line):           # a cropped picture (figures.py): always kept
            kept.append(line)
            continue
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


TEL = r"\u0c00-\u0c7f\u200c\u200d"
LAST_WORD = regex.compile(rf"([{TEL}]+)$")
FIRST_WORD = regex.compile(rf"^([{TEL}]+)")
# An independent vowel letter right after a Telugu letter inside one token: Telugu words only
# have these at the start, so this is where a space went missing (నందుకున్నఅమెరికన్).
GLUED = regex.compile(r"(?<=[\u0c15-\u0c39\u0c3e-\u0c4d\u0c02\u0c03])(?=[\u0c05-\u0c14])")


class Words:
    """Is this a real word? known(): the dictionaries (optional); seen(): weaker evidence such as
    the Wikipedia word forms, which also hold fragments and typos (optional); counts: this book.
    book (booklex.BookWords, optional): this book's own vocabulary, counted away from line ends;
    with it, line-break splits are judged on the book's evidence (booklex.should_join)."""

    def __init__(self, known=None, counts=None, seen=None, book=None, common=None, strong=None):
        self.known, self.seen, self.counts = known, seen, counts or Counter()
        self.book, self.common = book, common
        self.evidence = booklex.Evidence(book, known, strong, common, seen) if book is not None else None

    def real(self, w: str) -> bool:
        """A word on its own: in a dictionary, or used elsewhere in this book too."""
        return self.counts[w] > 1 or bool(self.known and self.known(w))

    def strong(self, w: str) -> bool:
        """Good enough to be the result of a join or a split."""
        return bool(self.known and self.known(w)) or bool(self.seen and self.seen(w))


def _line_join(out: str, nxt: str, words: "Words | None", fixes: list) -> str:
    """Join two lines of one paragraph: a space, unless the line break split a word."""
    a, b = LAST_WORD.search(out), FIRST_WORD.match(nxt)
    if a and b:
        w1, w2 = a.group(1), b.group(1)
        if telugu.starts_with_mark(w2):            # a word cannot start with a vowel sign
            fixes.append(("joined_broken_word", f"{w1} {w2} -> {w1}{w2}"))
            return out + nxt
        if words and words.evidence is not None and booklex.should_join(w1, w2, words.evidence):
            fixes.append(("joined_broken_word", f"{w1} {w2} -> {w1}{w2} (book evidence)"))
            return out + nxt
        # the second half must not be a word of its own anywhere (dictionary, this book or
        # Wikipedia): two real words side by side stay two words
        if (words and words.strong(w1 + w2) and not words.real(w2)
                and not (words.seen and words.seen(w2))):
            fixes.append(("joined_broken_word", f"{w1} {w2} -> {w1}{w2}"))
            return out + nxt
    return out + " " + nxt


def split_glued(text: str, words: "Words | None", fixes: list) -> str:
    """Put back a missing space between two words, when both halves are known words and the
    glued form is not."""
    if not words or not words.known:
        return text

    def one(m):
        tok = m.group()
        cuts = [c.start() for c in GLUED.finditer(tok)]
        for c in cuts:
            left, right = tok[:c], tok[c:]
            if (len(telugu.graphemes(left)) >= 2 and len(telugu.graphemes(right)) >= 2
                    and not words.real(tok) and words.strong(left) and words.strong(right)):
                fixes.append(("split_glued_words", f"{tok} -> {left} {right}"))
                return left + " " + right
        return tok
    return regex.sub(rf"[{TEL}]+", one, text)


def tidy_punctuation(text: str) -> str:
    """No space before , . ; : ! ? and none just inside quotation marks; one space after , ; : ! ?
    when a Telugu letter follows. Ellipses, dashes and initials (ఇ.డి.మోరెల్) are left alone."""
    t = regex.sub(r"(?<=[\p{L}\p{M}\d)\]”’])[ \t]+([,;:!?]|\.(?!\.))", r"\1", text)
    t = regex.sub(r"([“‘])[ \t]+", r"\1", t)
    t = regex.sub(r"\([ \t]+", "(", t)
    t = regex.sub(r"[ \t]+\)", ")", t)
    t = regex.sub(r"[ \t]+([”’])(?=\s|$|[,.;:!?)])", r"\1", t)
    t = regex.sub(rf"([,;:!?])(?=[{TEL}])", r"\1 ", t)
    return t


def to_paragraphs(lines: list[str], words: "Words | None" = None, fixes: list | None = None) -> list[str]:
    """Blank line = paragraph break. Lines inside a paragraph are joined.

    Verse (padyam) is hard to detect reliably, so lines starting with a verse
    marker like 'ఉ.', 'చ.', 'మ.', 'కం.', 'సీ.', 'తే.', 'ఆ.' keep their breaks.
    """
    paras, cur = [], []
    for line in lines + [""]:
        if is_figure_line(line):          # a picture is a paragraph of its own
            if cur:
                paras.append(_join(cur, words, fixes))
                cur = []
            paras.append(line.strip())
            continue
        if not line.strip():
            if cur:
                paras.append(_join(cur, words, fixes))
                cur = []
        else:
            cur.append(line.strip())
    return paras


VERSE_MARK = regex.compile(r"^(ఉ|చ|మ|కం|సీ|తే|ఆ|శా|మత్త|గీ|ద్వి)\s*\.")


def _join(lines: list[str], words: "Words | None" = None, fixes: list | None = None) -> str:
    if any(VERSE_MARK.match(l) for l in lines):
        return "\n".join(lines)  # keep verse line structure
    fixes = fixes if fixes is not None else []
    out = lines[0]
    for nxt in lines[1:]:
        if out.endswith("-") and not out.endswith(" -"):
            out = out[:-1] + nxt          # word split with a hyphen
        else:
            out = _line_join(out, nxt, words, fixes)
    return out


def cut_loops(page: str, n: int, log: FixLog) -> str:
    """OCR repetition loops ("... ... ..." or one word to the length limit) cut off after the
    real text, each logged as "ocr_loop" with the words just before the cut, where Review then
    asks for a look at the scan: the text after the loop was never read."""
    if not loops.is_loop(page):
        return page
    out = []
    for chunk in page.split("\n\n"):
        if loops.is_loop(chunk):
            kept = loops.trim(chunk)
            log.entries.append({"page": n, "action": "ocr_loop", "text": kept[-40:],
                                "removed": len(chunk) - len(kept)})
            chunk = kept
        out.append(chunk)
    return "\n\n".join(out)


def autofix_book(raw_pages: list[str], known=None, seen=None, common=None, book_fix: bool = True,
                 corrections=None, strong=None) -> tuple[list[list[str]], FixLog]:
    """raw_pages: OCR markdown per page. Returns paragraphs per page + log.
    known: optional word -> bool (the dictionaries); without it broken words are only joined
    when the second half starts with a vowel sign, and run-together words are not split.
    seen: optional weaker word -> bool (Wikipedia forms), accepted for the joined result only.
    common: optional word -> bool (forms common in Telugu corpora).
    strong: optional word -> bool, in a curated dictionary exactly as written.
    book_fix: use this book's own vocabulary (booklex): rejoin words split at line ends and fix
    one-letter misreads of the book's frequent words when the evidence is overwhelming. Every
    such fix is logged as "book_fix" with its evidence. Needs known.
    corrections: optional wrong -> right (your past fixes), which confirm letter confusions."""
    log = FixLog()
    raw_pages = [cut_loops(p, n, log) for n, p in enumerate(raw_pages, 1)]
    split = [telugu.normalize(p).split("\n") for p in raw_pages]
    headers = find_running_headers([[_strip_markdown_heading(l) for l in p] for p in split])
    book = booklex.BookWords.from_raw(["\n".join(p) for p in split]) if (book_fix and known) else None
    words = Words(known, seen=seen, counts=Counter(w for p in split for line in p for w in regex.findall(rf"[{TEL}]+", line)),
                  book=book, common=common, strong=strong)
    pages, page_notes = [], []
    for n, lines in enumerate(split, 1):
        kept = clean_page(lines, n, headers, log)
        fixes: list = []
        paras = []
        for para in to_paragraphs(kept, words, fixes):
            if not is_figure_line(para) and not para.startswith("|"):   # pictures, tables as they are
                para = split_glued(para, words, fixes)
                tidy = tidy_punctuation(para)
                if tidy != para:
                    fixes.append(("punctuation_spacing", para[:40]))
                para = tidy
            paras.append(para)
        for action, text in fixes:
            log.add(n, action, text)
        paras, notes = footnotes.extract(paras, n)
        for note in notes:
            log.add(n, "footnote", note[:60])
        page_notes.append(notes)
        pages.append(paras)

    # Join a paragraph that runs over a page break.
    for n in range(len(pages) - 1):
        cur, nxt = pages[n], pages[n + 1]
        if not cur or not nxt:
            continue
        last, first = cur[-1], nxt[0]
        if (not last.rstrip().endswith(telugu.SENTENCE_END)
                and not first.startswith("#") and not last.startswith("#")   # never into a heading
                and not is_figure_line(last) and not is_figure_line(first)
                and "\n" not in last and "\n" not in first):
            cur[-1] = last.rstrip("-") + first if last.endswith("-") else _line_join(last, first, words, [])
            nxt.pop(0)
            log.add(n + 1, "joined_across_pages", f"{last[-30:]} ⟶ {first[:30]}")

    for paras, notes in zip(pages, page_notes):
        paras.extend(notes)                 # each page's footnotes after its body text

    if book is not None:
        pages, changes, _ = booklex.fix_book(pages, known, common, corrections, seen)
        for c in changes:
            log.entries.append({"page": c["page"], "action": "book_fix",
                                "text": f"{c['old']} -> {c['new']}: {c['evidence']}",
                                "para": c["para"], "start": c["start"], "old": c["old"], "new": c["new"]})
    return pages, log
