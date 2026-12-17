"""Stage 5: find the words a human should look at. Never changes text.

Reasons, strongest first:
  known_error    the word was corrected in an earlier book (corrections.tsv)
  bad_start      word begins with a vowel sign/virama: impossible in Telugu
  mixed_script   Telugu glued to Latin letters or ASCII digits
  near_frequent  rare in this book, but 1 akshara away from a frequent word
  near_common    like near_frequent, but the word itself is common in Telugu text (low)
  junk_char      brackets/bars glued to Telugu or 4+ repeated aksharas (OCR debris)
  other_script   letters of another Indic script (e.g. a stylised title read as Kannada)
  weak_spelling  only in the noisy subtitles list, a dictionary word is 1 akshara away (low)
  unknown_rare   not in any word list (nor a known stem + common ending), rare in the book
  unpaired_quote a paragraph with an opening quotation mark and no closing one, or the reverse
                 (OCR often misses the small opening mark); low priority, never changed by itself
  ocr_loop       the recognizer got stuck repeating itself here; auto-clean cut the repeats off
  made_up_line   a line made up from half a neighbouring line at a box edge was removed here
  extra_line     this line may not be on the scan (more lines read than the box holds)
                 (or they are still in the text): the rest of that paragraph was never read, so
                 compare with the scan or read the page again
  auto_fixed     auto-clean changed this word from the book's own evidence (booklex): the
                 suggestion is the word as OCR read it, so undoing is one key

Words that are approved, in a base list, or frequent in this book are trusted.
Frequent-in-book is what keeps 1900s spellings from flooding the review queue.
"""
from collections import Counter
from dataclasses import asdict, dataclass

import regex

from . import loops, telugu
from .lexicon import Lexicon

FREQUENT = 3        # a word seen this often in one book is probably read correctly
RARE = 2            # a word seen at most this often is suspicious if unknown
CONTEXT = 30        # characters of context on each side


HIGH = {"ocr_loop", "made_up_line", "extra_line", "auto_fixed", "known_error", "bad_start", "mixed_script", "near_frequent", "junk_char", "other_script"}
# Other Indic scripts (Devanagari .. Malayalam, minus Telugu): stylised titles are sometimes
# read as Kannada etc. Such words have no Telugu letter, so without this they were never shown.
OTHER_INDIC = regex.compile(r"[ऀ-௿ಀ-ൿ]")


@dataclass
class Flag:
    id: str
    priority: str   # "high": very likely an OCR error; "low": unknown word, glance at it
    page: int
    para: int
    start: int
    end: int
    word: str
    reason: str
    suggestions: list
    context: str


def _context(text: str, start: int, end: int) -> str:
    a, b = max(0, start - CONTEXT), min(len(text), end + CONTEXT)
    return ("…" if a else "") + text[a:start] + "【" + text[start:end] + "】" + text[end:b] + ("…" if b < len(text) else "")


def _near(word: str, frequent: list[str]) -> list[str]:
    g = len(telugu.graphemes(word))
    if g < 3:            # very short words collide with everything
        return []
    k = telugu.key(word)
    hits = []
    for w in frequent:
        wk = telugu.key(w)
        if wk == k or telugu.is_inflection_of(k, wk) or telugu.is_inflection_of(wk, k):
            continue     # same word with/without an ending (హక్ / హక్‌కి): not a typo
        if telugu.grapheme_distance(k, wk, 1) <= 1:
            hits.append(w)
    return hits[:3]


def _known(word: str, lex: Lexicon, counts: Counter) -> bool:
    """In a word list, frequent in this book, or a known stem + common ending."""
    if lex.known(word) or counts[telugu.key(word)] >= FREQUENT:
        return True
    return any(lex.known(st) or counts[st] >= 1 for st in telugu.stems(word))


def _repair(candidate: str, lex: Lexicon, counts: Counter, frequent: list[str]) -> list[str]:
    """Suggest the cleaned-up word if it is real, else its nearest frequent neighbours."""
    if candidate and (lex.known(candidate) or counts[candidate] > 0):
        return [candidate]
    return _near(candidate, frequent)


def _edge_flag(e: dict, pg: int, paras: list[str], add) -> None:
    """made_up_line: a line the scan does not hold was removed next to e["text"] (flag the word
    there). extra_line: an edge line that may not be on the scan (flag the whole line).
    Text is matched with its spaces and line breaks ignored (auto-clean may rejoin lines)."""
    want = "".join((e.get("text") or "").split())
    if not want:
        return
    for pi, para in enumerate(paras):
        where = [i for i, c in enumerate(para) if not c.isspace()]     # flat index -> para index
        k = "".join(para[i] for i in where).find(want)
        if k < 0:
            continue
        s, end = where[k], where[k + len(want) - 1] + 1
        if e["action"] == "extra_line":
            add(pg, pi, s, end, para[s:end], "extra_line", [], para)
        elif e.get("at") == "start":
            m = regex.match(r"\S+", para[s:])
            add(pg, pi, s, s + m.end(), m.group(), "made_up_line", [], para)
        else:
            w = list(regex.finditer(r"\S+", para[:end]))[-1]
            add(pg, pi, w.start(), w.end(), w.group(), "made_up_line", [], para)
        return


def edge_flags(pages: list[list[str]], entries: list[dict]) -> list[Flag]:
    """Review flags for made_up_line / extra_line entries alone (no word checks)."""
    out: list[Flag] = []

    def add(pg, pi, s, e, word, reason, sugg, text):
        out.append(Flag(f"p{pg}-{pi}-{s}", "high", pg, pi, s, e, word, reason, sugg, _context(text, s, e)))

    for e in entries:
        pg = e.get("page", 0)
        if 1 <= pg <= len(pages) and pages[pg - 1]:
            _edge_flag(e, pg, pages[pg - 1], add)
    return out


def flag_book(pages: list[list[str]], lex: Lexicon, dic=None, common=None, fixed=None,
              cut=None) -> list[Flag]:
    """dic (optional punarnava.dictionary.Dictionary) adds dictionary-based suggestions
    and the 'weak_spelling' check (word only in the noisy subtitles list while a
    dictionary word is one akshara away, e.g. స్వేచ్చ vs స్వేచ్ఛ).
    common (optional word -> bool): forms common in large Telugu corpora; such a word is not
    listed as "not in dictionary", but every stronger check still applies to it.
    fixed (optional): auto-clean's book_fix log entries; each is shown for a glance, with the
    OCR reading as the suggestion.
    cut (optional): auto-clean's ocr_loop log entries: where a repetition loop was cut off."""
    counts = Counter(telugu.key(w) for paras in pages for p in paras for w in telugu.words(p))
    frequent = [w for w, n in counts.most_common() if n >= FREQUENT]
    flags: list[Flag] = []

    def add(pg, pi, s, e, word, reason, sugg, text):
        flags.append(Flag(f"p{pg}-{pi}-{s}", "high" if reason in HIGH else "low",
                          pg, pi, s, e, word, reason, sugg, _context(text, s, e)))

    auto_spans = set()
    for e in fixed or []:
        pg, pi = e.get("page", 0), e.get("para", 0)
        if not (1 <= pg <= len(pages) and 0 <= pi < len(pages[pg - 1])):
            continue
        text, new = pages[pg - 1][pi], e.get("new", "")
        s = e.get("start", -1)
        if text[s:s + len(new)] != new:
            s = text.find(new)          # the paragraph was edited since: find the word again
        if s < 0 or not new:
            continue
        auto_spans.add((pg, pi, s))
        add(pg, pi, s, s + len(new), new, "auto_fixed", [e.get("old", "")], text)

    for e in cut or []:
        pg, tail = e.get("page", 0), (e.get("text") or "").strip()
        if not (1 <= pg <= len(pages)) or not pages[pg - 1]:
            continue
        paras = pages[pg - 1]
        if e.get("action") in ("made_up_line", "extra_line"):
            _edge_flag(e, pg, paras, add)
            continue
        word = tail.split()[-1] if tail.split() else ""
        pi = next((i for i, t in enumerate(paras) if tail and tail in t), None)
        if pi is None:
            pi = next((i for i in range(len(paras) - 1, -1, -1) if word and word in paras[i]), len(paras) - 1)
        text = paras[pi]
        at = text.find(tail) + len(tail) if tail in text else (text.rfind(word) + len(word) if word in text else len(text))
        s = max(0, at - len(word))
        add(pg, pi, s, at, text[s:at], "ocr_loop", [], text)

    for pg, paras in enumerate(pages, 1):
        for pi, text in enumerate(paras):
            # 0) a repetition loop still in the text (cleaned before loops were cut): one flag at
            #    its start, and no word checks on the garbage
            hit = loops.where(text) if len(text) >= loops.MIN_SPAN else None
            if hit:
                s = hit[0]
                add(pg, pi, s, min(len(text), s + max(1, len(hit[1]))), text[s:s + max(1, len(hit[1]))],
                    "ocr_loop", [], text)
                continue
            # 1) OCR debris spanning a whole token: నము[దపు, ప్రపంచయా॥, ౧౧౧౧౧
            junk_spans = []
            for m in regex.finditer(r"\S+", text):
                tok = m.group().strip(".,;:!?\"'‘’“”()")
                if tok and any(telugu.is_telugu_char(c) for c in tok) and telugu.is_junk_token(tok):
                    s = m.start() + m.group().find(tok)
                    junk_spans.append((s, s + len(tok)))
                    cleaned = regex.sub(r"[\[\]{}|॥<>~^_*#@\\=+]", "", tok)
                    add(pg, pi, s, s + len(tok), tok, "junk_char",
                        [cleaned] if cleaned != tok and _known(cleaned, lex, counts) else [], text)

            # 1b) quotation marks that do not pair up within the paragraph
            opens, closes = text.count("“"), text.count("”")
            if opens != closes:
                lone = "”" if closes > opens else "“"
                at = text.find(lone) if lone == "“" else text.rfind(lone)
                add(pg, pi, at, at + 1, lone, "unpaired_quote", [], text)

            # 2) word by word.  \w in the `regex` module covers Telugu letters, signs and digits
            for m in regex.finditer(r"[\w‌‍]+", text):
                word = m.group()
                s, e = m.start(), m.end()
                if any(a <= s < b for a, b in junk_spans) or (pg, pi, s) in auto_spans:
                    continue

                reason, sugg = None, []
                if word in lex.corrections:
                    reason, sugg = "known_error", [lex.corrections[word]]
                elif telugu.is_mixed_script(word):
                    reason = "mixed_script"
                    stripped = regex.sub(r"[A-Za-z0-9]", "", word)
                    sugg = _repair(stripped, lex, counts, frequent)
                elif OTHER_INDIC.search(word):
                    reason = "other_script"
                elif not any(telugu.is_telugu_char(c) for c in word):
                    continue      # pure Latin/digits: not our concern here
                elif telugu.starts_with_mark(word):
                    reason = "bad_start"
                    stripped = regex.sub(r"^\p{M}+", "", word)
                    sugg = _repair(stripped, lex, counts, frequent)
                elif _known(word, lex, counts):
                    if dic is not None and not dic.strong(word) and counts[telugu.key(word)] < FREQUENT \
                            and not any(dic.strong(st) for st in telugu.stems(word)):
                        strong_near = [w for w in dic.nearest(word)
                                       if dic.strong(w) and telugu.char_distance(word, w) <= 2]
                        if strong_near:
                            add(pg, pi, s, e, word, "weak_spelling", strong_near[:3], text)
                    continue
                else:
                    near = _near(word, frequent)
                    if dic is not None:
                        near = near + [w for w in dic.suggest(word) if w not in near]
                    if near and near[0] in frequent:
                        # a common Telugu word (e.g. వెళ్లారు next to వెళ్లాడు) is usually right
                        reason = "near_common" if common is not None and common(word) else "near_frequent"
                        sugg = near[:4]
                    elif common is not None and common(word):
                        continue
                    elif counts[telugu.key(word)] <= RARE and near:
                        reason, sugg = "unknown_rare", near[:4]
                    elif counts[telugu.key(word)] <= RARE:
                        reason = "unknown_rare"
                if reason:
                    add(pg, pi, s, e, word, reason, sugg, text)
    return flags


def summary(flags: list[Flag], pages: list[list[str]]) -> dict:
    total_words = sum(len(telugu.words(p)) for paras in pages for p in paras)
    by_reason = Counter(f.reason for f in flags)
    return {"words": total_words, "flags": len(flags),
            "high": sum(f.priority == "high" for f in flags),
            "flag_rate": round(len(flags) / total_words, 4) if total_words else 0,
            "by_reason": dict(by_reason)}


def to_json(flags: list[Flag]) -> list[dict]:
    return [asdict(f) for f in flags]
