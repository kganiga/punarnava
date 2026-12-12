"""Footnotes: find them on each page and keep them as real footnotes in every export.

A footnote is kept in the clean text in Markdown (pandoc) form, so review edits it like any
paragraph and every export can turn it into a native footnote:

    body:   ... అన్నాడు[^12-1] ఆ తరువాత ...
    note:   [^12-1]: ఇది 1930 నాటి మాట.

where 12 is the book page and 1 the note's number on that page. DOCX and EPUB get native notes
from pandoc; the PDF gets \\footnote (LuaLaTeX) or #footnote (Typst); plain text gets [n].

A page's paragraph is taken as a footnote when either
  * the layout model labelled its block "Footnote" (ocr.blocks_to_markdown writes it as
    "[^]: text"), or
  * it is one of the last paragraphs of the page, starts with a note mark (*, †, ‡, 1, ౧, ¹ ...)
    and the same mark sits right after a word in the page's body text.
The second rule needs both halves, so an ordinary paragraph that starts with "1." (a numbered
list) is never moved unless the body also has a word marked 1. Nothing is deleted: a note with
no mark in the body is attached to the end of the page's last paragraph.
"""
import regex

LABELLED = "[^]:"                 # how ocr.py writes a block the layout model calls Footnote
REF = regex.compile(r"\[\^(\d+-\d+)\](?!:)")
DEF = regex.compile(r"^\[\^(\d+-\d+)\]:\s*(.*)$", regex.S)
SUPER = "⁰¹²³⁴⁵⁶⁷⁸⁹"
DIGITS = "0-9౦-౯" + SUPER
# a note mark at the start of a note paragraph: *, **, †, ‡, §, or a 1-2 digit number
# (ASCII, Telugu or superscript), optionally followed by . or ) — then the note text
NOTE_START = regex.compile(rf"^(\*{{1,3}}|[†‡§]|[{DIGITS}]{{1,2}})[.)]?\s+(\S.*)$", regex.S)
LAST_PARAS = 3                    # notes sit among the last paragraphs of a page


def _norm(mark: str) -> str:
    """Compare marks across scripts: ¹ == 1 == ౧."""
    out = []
    for c in mark:
        if c in SUPER:
            out.append(str(SUPER.index(c)))
        elif "౦" <= c <= "౯":
            out.append(str(ord(c) - ord("౦")))
        else:
            out.append(c)
    return "".join(out)


def _body_mark(mark: str) -> regex.Pattern:
    """The mark right after a Telugu word (or closing punctuation) in the body, and not part
    of a longer number: అన్నాడు* / అన్నాడు¹ / అన్నాడు1 but not 1967."""
    if mark[0] in "*†‡§":
        core = regex.escape(mark)
    else:
        n = int(_norm(mark))
        alts = {str(n), "".join(SUPER[int(d)] for d in str(n)), "".join(chr(ord("౦") + int(d)) for d in str(n))}
        core = "(?:" + "|".join(regex.escape(a) for a in sorted(alts, key=len, reverse=True)) + ")"
    return regex.compile(rf"(?<=[ఀ-౿\p{{L}}\p{{M}}.,;:!?”’\"'])({core})(?![{DIGITS}*†‡§])")


def extract(paras: list[str], page: int) -> tuple[list[str], list[str]]:
    """Split one page's paragraphs into body and footnote definitions, linking each note to its
    mark in the body. Returns (body, notes) with notes as "[^page-k]: text"."""
    if not paras:
        return paras, []
    body, notes = list(paras), []
    found = []                                     # (index in body, mark or None, text)
    for i, p in enumerate(paras):
        if p.startswith(LABELLED):
            found.append((i, None, p[len(LABELLED):].strip()))
    tail = range(max(0, len(paras) - LAST_PARAS), len(paras))
    for i in tail:
        if any(i == f[0] for f in found):
            continue
        m = NOTE_START.match(paras[i])
        if not m or "\n\n" in paras[i]:
            continue
        mark, text = m.group(1), m.group(2).strip()
        pat = _body_mark(mark)
        if any(pat.search(paras[j]) for j in range(i)):
            found.append((i, mark, text))
    if not found:
        return paras, []
    drop = {i for i, _, _ in found}
    body = [p for i, p in enumerate(paras) if i not in drop]
    if not body:                                   # a page of nothing but notes: leave it be
        return [p[len(LABELLED):].strip() if p.startswith(LABELLED) else p for p in paras], []
    for k, (i, mark, text) in enumerate(sorted(found), 1):
        nid = f"{page}-{k}"
        placed = False
        if mark is None and (m := NOTE_START.match(text)):
            mark, text = m.group(1), m.group(2).strip()   # a labelled note that also has a mark
        if mark is not None:
            pat = _body_mark(mark)
            for j, p in enumerate(body):
                if pat.search(p):
                    body[j] = pat.sub(f"[^{nid}]", p, count=1)
                    placed = True
                    break
        if not placed:                             # no mark found: end of the page's last paragraph
            body[-1] = body[-1].rstrip() + f"[^{nid}]"
        notes.append(f"[^{nid}]: {text}")
    return body, notes


def is_note(p: str) -> bool:
    return bool(DEF.match(p))


def split(paras: list[str]) -> tuple[list[str], dict]:
    """Body paragraphs and {id: note text} (for exporters that place notes themselves)."""
    body, notes = [], {}
    for p in paras:
        m = DEF.match(p)
        if m:
            notes[m.group(1)] = m.group(2).strip()
        else:
            body.append(p)
    return body, notes


def count(pages: list[list[str]]) -> int:
    return sum(1 for paras in pages for p in paras if is_note(p))
