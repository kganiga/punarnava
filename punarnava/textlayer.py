"""Typed (born-digital) PDFs: use the text the PDF already holds instead of OCR, when it is right.

A PDF made from a typed book (Word, InDesign, an e-book export) draws its letters from a font, so
in principle its text is exact and OCR is not needed. In practice Telugu text in PDFs is often
broken: the PDF stores *glyphs* (the drawn shapes: ప, ప్ర's vattu, a vowel-sign variant...) and a
"ToUnicode" table that is supposed to say which letters each glyph means. For Telugu that table is
frequently wrong or missing, so copying the text gives look-alike garbage (నేను comes out as
ధేనఽ, ఆయన as ఆమన). So every page goes through this ladder, and only text that passes the checks
is used:

  1. no usable text (a scan, or a scan with an invisible OCR layer on top) -> OCR, as before;
  2. the PDF's own text, if it is valid Telugu (no impossible characters, and most words are
     common Telugu words) -> used directly, OCR skipped;
  3. otherwise the text is rebuilt from the glyphs: we take the font the PDF embeds, run the
     same shaping engine a typesetter runs (HarfBuzz) over every Telugu akshara, note which
     glyphs each akshara produces, and read the page's glyphs back through that table. If the
     rebuilt text passes the same checks -> used, OCR skipped;
  4. anything else -> OCR, as before.

Headings come from the font size (larger than the body text) and bold short lines; running
headers and page numbers in the top/bottom band are dropped like OCR's 'Folio' blocks.

The page JSON has the same shape as IndicOCR's (blocks with order/label/bbox_xyxy/text) plus
"source": "text-layer" or "text-layer (font repaired)", so Review, auto-clean and export work
unchanged.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from . import telugu

# ---- validity checks ------------------------------------------------------------------------

_ASSIGNED_TELUGU = {c for c in range(0x0C00, 0x0C80) if unicodedata.category(chr(c)) != "Cn"}
_VOWEL_SIGNS = {chr(c) for c in range(0x0C3E, 0x0C57)} | {"్", "ం", "ః", "ఁ"}
MIN_WORDS_FOR_RATE = 15      # below this a page is judged by its characters alone
MIN_COMMON_RATE = 0.60       # real typed pages: 0.84-0.90; the broken Yamadoota text: 0.13
MAX_BAD_CHAR_RATE = 0.002    # impossible characters per Telugu character


@dataclass
class Verdict:
    ok: bool
    telugu_chars: int = 0
    words: int = 0
    common_rate: float | None = None
    bad_chars: int = 0
    reason: str = ""


def _common(word: str) -> bool:
    from . import corpus
    return corpus.has(word, corpus.COMMON)


def _common_available() -> bool:
    from . import corpus
    return corpus.available(corpus.COMMON)


def check(text: str) -> Verdict:
    """Is this real Telugu text? Strict on purpose: a page we wrongly trust skips OCR entirely."""
    te = [c for c in text if 0x0C00 <= ord(c) <= 0x0C7F]
    if len(te) < 20:
        return Verdict(False, len(te), reason="little or no Telugu text")
    bad = sum(1 for c in te if ord(c) not in _ASSIGNED_TELUGU)
    bad += text.count("�") + sum(1 for c in text if 0xE000 <= ord(c) <= 0xF8FF)
    # a vowel sign / virama / anusvara can only follow a letter (consonant, vowel or another sign)
    bad += sum(1 for w in telugu.words(text) if telugu.starts_with_mark(w))
    if bad / len(te) > MAX_BAD_CHAR_RATE:
        return Verdict(False, len(te), bad_chars=bad, reason=f"{bad} impossible characters")
    ws = telugu.words(text)
    if len(ws) >= MIN_WORDS_FOR_RATE and _common_available():
        rate = sum(map(_common, ws)) / len(ws)
        if rate < MIN_COMMON_RATE:
            return Verdict(False, len(te), len(ws), rate, bad, f"only {rate:.0%} common words")
        return Verdict(True, len(te), len(ws), rate, bad)
    return Verdict(True, len(te), len(ws), None, bad)


# ---- reading glyphs back into letters (reverse shaping) ---------------------------------------

_C = [chr(c) for c in range(0x0C15, 0x0C3A) if c in _ASSIGNED_TELUGU]
_V = [chr(c) for c in range(0x0C05, 0x0C15) if c in _ASSIGNED_TELUGU]
_S = [""] + [chr(c) for c in range(0x0C3E, 0x0C4D) if c in _ASSIGNED_TELUGU]
_VIR = "్"
_THIRD = "రయవమనల"            # third members of three-consonant clusters (స్త్ర, న్త్య, ...)


def aksharas() -> list[str]:
    """Every Telugu akshara a book is likely to use: vowels, consonant + vowel sign, two- and
    common three-consonant clusters, each also with ం / ః. Shortest first, then by text, so the
    table is the same on every run."""
    out = set(_V) | set("౦౧౨౩౪౫౬౭౮౯ఽ")
    for c in _C:
        out.add(c + _VIR)
        for s in _S:
            out.add(c + s)
        for c2 in _C:
            out.add(c + _VIR + c2 + _VIR)
            for s in _S:
                out.add(c + _VIR + c2 + s)
            for c3 in _THIRD:
                for s in _S:
                    out.add(c + _VIR + c2 + _VIR + c3 + s)
    out |= {a + t for a in list(out) for t in ("ం", "ః", "ఁ") if not a.endswith(_VIR)}
    return sorted(out, key=lambda s: (len(s), s))


def fill_cmap_gaps(tt) -> dict[int, int]:
    """Give letters back to glyphs the PDF's font subset lost from its character map.

    Word embeds the whole Telugu font (all glyphs, all shaping rules) but keeps only the
    characters the document typed on their own in the character map. A letter that only ever
    appears inside a cluster (ఞ in జ్ఞ, ఱ ...) then has a glyph but no character, so shaping
    can't reach it. Telugu fonts store the letters' glyphs in Unicode order, so a glyph lying
    between two mapped letters, with exactly as many missing letters between those two, is
    that letter. Only Telugu letters are filled, and only ones the map doesn't already have;
    whatever this gets wrong still has to pass the page's word check before it is used.
    Returns {codepoint: glyph id} added."""
    order = tt.getGlyphOrder()
    gid = {n: i for i, n in enumerate(order)}
    cmap = tt.getBestCmap() or {}
    known = sorted((gid[n], u) for u, n in cmap.items() if 0x0C00 <= u <= 0x0C7F)
    have = set(cmap)
    added = {}
    for (g1, u1), (g2, u2) in zip(known, known[1:]):
        if g2 - g1 < 2 or u2 <= u1:
            continue
        missing = [u for u in range(u1 + 1, u2) if u in _ASSIGNED_TELUGU]
        if len(missing) == g2 - g1 - 1 and all(u not in have for u in missing):
            for k, u in enumerate(missing, 1):
                added[u] = g1 + k
    if added:
        for t in tt["cmap"].tables:
            if t.isUnicode():
                for u, g in added.items():
                    t.cmap[u] = order[g]
    return added


class GlyphReader:
    """Glyph ids -> Telugu text for one font, by shaping every akshara with that font."""

    def __init__(self, font_bytes: bytes):
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont
        tt = TTFont(io.BytesIO(font_bytes))
        if "GSUB" not in tt or "cmap" not in tt:
            raise ValueError("font has no shaping tables (subset without GSUB/cmap)")
        cmap = tt.getBestCmap() or {}
        if not any(0x0C00 <= u <= 0x0C7F for u in cmap):
            raise ValueError("font has no Telugu letters")
        added = fill_cmap_gaps(tt)
        if added:
            cmap = tt.getBestCmap()
            out = io.BytesIO()
            tt.save(out)
            font_bytes = out.getvalue()
        self.filled = added
        self.single = {}
        for u, name in sorted(cmap.items()):
            self.single.setdefault(tt.getGlyphID(name), chr(u))
        font = hb.Font(hb.Face(font_bytes))
        self.table: dict[tuple[int, ...], str] = {}
        for a in aksharas():
            buf = hb.Buffer()
            buf.add_str(a)
            buf.guess_segment_properties()
            hb.shape(font, buf, {})
            g = tuple(i.codepoint for i in buf.glyph_infos)
            if g and 0 not in g:
                self.table.setdefault(g, a)
        # Cluster parts (vattulu): the glyphs a second consonant adds to a cluster, e.g. the
        # subscript ట of స్ట, found by comparing క్ట with క. Clusters the table doesn't hold
        # whole (స్ట్ర, క్స్ఛే ...) are then read as their pieces plus these parts.
        plain = {t: g for g, t in self.table.items() if len(t) == 1}
        self.parts: dict[tuple[int, ...], str] = {}
        for g, t in self.table.items():
            if len(t) in (2, 3) and t[1] == _VIR and t[0] in plain:
                b = plain[t[0]]
                if len(g) > len(b) and g[:len(b)] == b:
                    self.parts.setdefault(g[len(b):], t[1:])
        self._add_variants(tt)
        self.longest = max(map(len, self.table), default=1)
        self.parts_longest = max(map(len, self.parts), default=1)

    def _add_variants(self, tt):
        """Glyph variants used only in context (a vattu drawn differently before a vowel sign,
        say) come from 'one glyph -> another' rules the shaping of single aksharas may never
        trigger. Each variant means what its original means."""
        if "GSUB" not in tt or not tt["GSUB"].table.LookupList:
            return
        gid = {n: i for i, n in enumerate(tt.getGlyphOrder())}
        pairs = []
        for lookup in tt["GSUB"].table.LookupList.Lookup:
            for st in lookup.SubTable:
                st = getattr(st, "ExtSubTable", st)
                if hasattr(st, "mapping"):          # single substitution (multiple ones map to lists)
                    pairs += [(gid[a], gid[b]) for a, b in st.mapping.items() if isinstance(b, str)]
                elif hasattr(st, "alternates"):                     # alternate substitution
                    pairs += [(gid[a], gid[b]) for a, bs in st.alternates.items() for b in bs]
        one = {g[0]: t for g, t in self.table.items() if len(g) == 1}
        changed = True
        while changed:
            changed = False
            for a, b in pairs:
                if a == b or (b,) in self.table or (b,) in self.parts or b in self.single:
                    continue
                if (a,) in self.parts:
                    self.parts[(b,)] = self.parts[(a,)]
                elif a in one:
                    self.table[(b,)] = one[a]
                    one[b] = one[a]
                else:
                    continue
                changed = True

    def read(self, glyphs: list[int], fallback: list[str]) -> tuple[str, int]:
        """Text for a run of glyphs (longest match first). fallback[i] is the PDF's own letter
        for glyph i, used for glyphs no akshara explains (spaces, punctuation, digits).
        Returns (text, glyphs left unexplained)."""
        out, i, unknown = [], 0, 0
        while i < len(glyphs):
            for n in range(min(self.longest, len(glyphs) - i), 0, -1):
                k = tuple(glyphs[i:i + n])
                if k in self.table:
                    out.append(self.table[k])
                    i += n
                    break
            else:
                part = self._part(glyphs, i)
                if part:
                    piece, n = part
                    # Unicode puts a cluster's consonants before its vowel sign (స్టే = స ్ ట ే);
                    # the glyphs draw the vowel sign with the first consonant: move it after.
                    prev = out.pop() if out else ""
                    k = len(prev)
                    while k and prev[k - 1] in _VOWEL_SIGNS and prev[k - 1] not in "ంఃఁ":
                        k -= 1                 # a dead cluster's virama goes last too: క్ + ్స = క్స్
                    out.append(prev[:k] + piece + prev[k:])
                    i += n
                    continue
                ch = self.single.get(glyphs[i])
                if ch is None:
                    ch = fallback[i]
                    if not ch or 0x0C00 <= ord(ch[0]) <= 0x0C7F or ch == "�":
                        unknown += 1
                        ch = "�"
                out.append(ch)
                i += 1
        return "".join(out), unknown

    def _part(self, glyphs, i):
        for n in range(min(self.parts_longest, len(glyphs) - i), 0, -1):
            k = tuple(glyphs[i:i + n])
            if k in self.parts:
                return self.parts[k], n
        return None


class MappedReader:
    """A GlyphReader for the full font, used through a map from the PDF's subset glyph ids
    (a PDF usually embeds only the glyphs it uses, without the shaping tables)."""

    def __init__(self, reader: GlyphReader, gid_map: dict[int, int], source: str):
        self.reader, self.map, self.source = reader, gid_map, source

    def read(self, glyphs, fallback):
        return self.reader.read([self.map.get(g, -1) for g in glyphs], fallback)


_READERS: dict = {}
_FULL_FONTS: dict | None = None


def font_dirs() -> list:
    """Where installed fonts live, plus the app's fonts/ and ~/Punarnava/fonts (drop a font
    there if a typed PDF needs one this computer doesn't have)."""
    import os
    from pathlib import Path
    home = Path.home()
    dirs = [Path(__file__).resolve().parent.parent / "fonts",
            Path(os.environ.get("PUNARNAVA_HOME", home / "Punarnava")) / "fonts"]
    if os.name == "nt":
        dirs += [Path(os.environ.get("WINDIR", r"C:\\Windows")) / "Fonts",
                 Path(os.environ.get("LOCALAPPDATA", home)) / "Microsoft" / "Windows" / "Fonts"]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".fonts",
                 home / ".local/share/fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts"),
                 home / "Library/Fonts"]
    return [d for d in dirs if d.is_dir()]


def _telugu_fonts() -> dict:
    """{path: normalized names} of installed fonts that have Telugu letters and shaping tables."""
    global _FULL_FONTS
    if _FULL_FONTS is None:
        from fontTools.ttLib import TTFont
        found = {}
        for d in font_dirs():
            for f in d.rglob("*"):
                if f.suffix.lower() not in (".ttf", ".otf"):
                    continue
                try:
                    tt = TTFont(str(f), lazy=True)
                    cmap = tt.getBestCmap() or {}
                    if "GSUB" in tt and any(0x0C15 <= u <= 0x0C39 for u in cmap):
                        names = {_norm(r.toUnicode()) for r in tt["name"].names if r.nameID in (1, 4, 6)}
                        found[str(f)] = names
                except Exception:
                    continue
        _FULL_FONTS = found
    return _FULL_FONTS


def _outline_keys(tt, gids=None) -> dict:
    """{outline fingerprint: glyph id}; equal outlines = the same glyph in two copies of a font."""
    import hashlib
    from fontTools.pens.recordingPen import RecordingPen
    order = tt.getGlyphOrder()
    gs = tt.getGlyphSet()
    hm = tt["hmtx"].metrics
    out = {}
    for gid in (gids if gids is not None else range(len(order))):
        if gid >= len(order):
            continue
        name = order[gid]
        pen = RecordingPen()
        try:
            gs[name].draw(pen)
        except Exception:
            continue
        if not pen.value:
            continue                                   # empty glyphs (space) can't be matched
        key = hashlib.blake2b(repr((hm.get(name, (0,))[0], pen.value)).encode(), digest_size=12).digest()
        out.setdefault(key, gid)
    return out


def _full_font_reader(subset_bytes: bytes, name: str):
    """Find the installed font whose glyph outlines match the PDF's subset font, and map the
    subset's glyph ids to it. Name matches are tried first; None if nothing matches well."""
    from fontTools.ttLib import TTFont
    try:
        sub = TTFont(io.BytesIO(subset_bytes), lazy=True)
        sub_keys = _outline_keys(sub)
    except Exception:
        return None
    if not sub_keys:
        return None
    n = _norm(name)
    paths = sorted(_telugu_fonts().items(),
                   key=lambda kv: (not any(n and (x.startswith(n) or n.startswith(x)) for x in kv[1]), kv[0]))
    for path, _names in paths:
        try:
            full = TTFont(path, lazy=True)
            full_keys = _outline_keys(full)
        except Exception:
            continue
        gid_map = {sg: full_keys[k] for k, sg in sub_keys.items() if k in full_keys}
        if len(gid_map) >= 0.98 * len(sub_keys):
            from pathlib import Path
            return MappedReader(GlyphReader(Path(path).read_bytes()), gid_map, path)
    return None


def reader_for(doc, xref: int, name: str):
    """Reader for an embedded font (cached per document + font). None if it can't be read."""
    key = (id(doc), xref)
    if key not in _READERS:
        r = None
        try:
            buf = doc.extract_font(xref)[3]
            if buf:
                try:
                    r = GlyphReader(buf)
                except ValueError:
                    r = _full_font_reader(buf, name)
        except Exception:
            r = None
        _READERS[key] = r
    return _READERS[key]


def _norm(name: str) -> str:
    """Font name without the subset tag (ABCDEF+) and spaces/dashes: 'Mandali Regular' -> 'mandaliregular'."""
    return re.sub(r"[\s_-]", "", re.sub(r"^[A-Z]{6}\+", "", name or "")).lower()


def _candidates(fonts: dict[str, list[int]], span_font: str) -> list[int]:
    """Embedded fonts a text-trace span may use (the trace gives a short name, e.g. 'Mandali'
    for 'Mandali Regular'); exact match first, then prefix matches, then every font."""
    n = _norm(span_font)
    exact = fonts.get(n, [])
    near = [x for k, v in fonts.items() if k != n and n and (k.startswith(n) or n.startswith(k)) for x in v]
    rest = [x for v in fonts.values() for x in v if x not in exact and x not in near]
    return exact + near + rest


def reader_for(doc, xref: int, name: str) -> GlyphReader | None:
    """Reader for the embedded font (cached per document + font). None if it can't shape."""
    key = (id(doc), xref)
    if key not in _READERS:
        r = None
        try:
            buf = doc.extract_font(xref)[3]
            if buf:
                r = GlyphReader(buf)
        except Exception:
            r = None
        _READERS[key] = r
    return _READERS[key]


# ---- page layout: glyphs -> lines -> paragraphs -----------------------------------------------

@dataclass
class Line:
    text: str
    bbox: list[float]
    size: float
    bold: bool
    unknown: int = 0


@dataclass
class PageText:
    kind: str                         # "none" | "scan" | "good" | "repaired" | "broken"
    lines: list[Line] = field(default_factory=list)
    verdict: Verdict | None = None
    note: str = ""

    @property
    def usable(self) -> bool:
        return self.kind in ("good", "repaired")

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)


def _is_bold(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "bold" in (span.get("font") or "").lower()


def _covered_by_image(page) -> float:
    """Share of the page covered by images (a scan is one image over the whole page)."""
    area = abs(page.rect)
    if not area:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        import fitz
        r = fitz.Rect(info["bbox"]) & page.rect
        covered = max(covered, abs(r))
    return covered / area


def _segments(sp: dict) -> list[dict]:
    """Split a text-trace span where it wraps to a new line (a span can cover several lines)."""
    segs, cur = [], []
    for ch in sp["chars"]:
        if cur:
            prev = cur[-1]
            if abs(ch[2][1] - prev[2][1]) > 0.3 * sp["size"] or ch[2][0] < prev[2][0] - 0.5 * sp["size"]:
                segs.append(cur)
                cur = []
        cur.append(ch)
    if cur:
        segs.append(cur)
    out = []
    for chars in segs:
        boxes = [c[3] for c in chars]
        out.append({**sp, "chars": chars,
                    "bbox": (min(b[0] for b in boxes), min(b[1] for b in boxes),
                             max(b[2] for b in boxes), max(b[3] for b in boxes))})
    return out


def _build_lines(spans: list[tuple[dict, str, int]]) -> list[Line]:
    """Group text segments into lines (same baseline), left to right, with spaces at gaps."""
    rows: list[list] = []
    for sp, text, unknown in spans:
        if not sp["chars"]:
            continue
        y = sp["chars"][0][2][1]
        size = sp["size"]
        for row in rows:
            if abs(row[0] - y) < 0.4 * max(size, row[1]):
                row[2].append((sp, text, unknown))
                break
        else:
            rows.append([y, size, [(sp, text, unknown)]])
    lines = []
    for y, _, items in sorted(rows, key=lambda r: r[0]):
        items.sort(key=lambda it: it[0]["bbox"][0])
        parts, prev_x1 = [], None
        for sp, text, _u in items:
            x0 = sp["bbox"][0]
            if prev_x1 is not None and x0 - prev_x1 > 0.2 * sp["size"] and parts and not parts[-1].endswith(" ") \
                    and not text.startswith(" "):
                parts.append(" ")
            parts.append(text)
            prev_x1 = sp["bbox"][2]
        text = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
        if not text:
            continue
        x0 = min(it[0]["bbox"][0] for it in items)
        y0 = min(it[0]["bbox"][1] for it in items)
        x1 = max(it[0]["bbox"][2] for it in items)
        y1 = max(it[0]["bbox"][3] for it in items)
        weight = Counter()
        for sp, t, _u in items:
            weight[(round(sp["size"], 1), _is_bold(sp))] += len(t.strip())
        (size, bold), _ = weight.most_common(1)[0]
        lines.append(Line(unicodedata.normalize("NFC", text), [x0, y0, x1, y1], size, bold,
                          sum(it[2] for it in items)))
    return lines


def _span_text(sp: dict) -> str:
    return "".join(chr(c[0]) if c[0] > 0 else "�" for c in sp["chars"])


def read_page(doc, idx: int, repair: bool = True) -> PageText:
    """Decide what a PDF page's own text is worth (see the module docstring)."""
    page = doc[idx]
    try:
        trace = page.get_texttrace()
    except Exception as e:                       # malformed content stream: let OCR handle it
        return PageText("none", note=f"text unreadable: {e}")
    visible = [seg for sp in trace if sp.get("type", 0) != 3 and sp.get("opacity", 1) > 0 and sp["chars"]
               for seg in _segments(sp)]
    if not visible:
        hidden = any(sp["chars"] for sp in trace)
        return PageText("scan" if hidden else "none",
                        note="only an invisible OCR layer" if hidden else "no text")
    if _covered_by_image(page) > 0.8:
        return PageText("scan", note="text drawn over a full-page image")

    own = _build_lines([(sp, _span_text(sp), 0) for sp in visible])
    v = check("\n".join(l.text for l in own))
    if v.ok:
        return PageText("good", own, v)
    if not repair or v.telugu_chars < 20:
        return PageText("broken", own, v, v.reason)

    fonts: dict[str, list[int]] = {}
    for f in page.get_fonts(full=True):
        fonts.setdefault(_norm(f[3]), []).append(f[0])
    spans, unknown = [], 0
    for sp in visible:
        own_text = _span_text(sp)
        best = None
        for xref in _candidates(fonts, sp.get("font", "")):
            r = reader_for(doc, xref, sp.get("font", ""))
            if r is None:
                continue
            # a glyph whose letters are several characters is traced as one char per letter,
            # the extra ones with glyph -1: they belong to the glyph before
            drawn = [c for c in sp["chars"] if c[1] >= 0]
            got = r.read([c[1] for c in drawn], [chr(c[0]) if c[0] > 0 else "" for c in drawn])
            if best is None or got[1] < best[1]:
                best = got
            if got[1] == 0:
                break
        text, u = best if best else (own_text, 0)
        unknown += u
        spans.append((sp, text, u))
    fixed = _build_lines(spans)
    v2 = check("\n".join(l.text for l in fixed))
    if v2.ok and not unknown:
        return PageText("repaired", fixed, v2, f"font repaired (was: {v.reason})")
    why = v2.reason or f"{unknown} glyphs no akshara explains"
    return PageText("broken", own, v, f"{v.reason}; repair failed: {why}")


# ---- lines -> IndicOCR-shaped page ------------------------------------------------------------

HEADING_RATIO = 1.25         # a line this much larger than the body text is a heading
BAND = (0.08, 0.93)          # running headers / page numbers live outside this (page fraction)


def body_size(doc, sample: int = 12) -> float:
    """Most common text size in the book (by characters), from a sample of pages."""
    n = len(doc)
    idxs = sorted({int(i * n / sample) for i in range(sample)}) if n > sample else range(n)
    sizes = Counter()
    for i in idxs:
        try:
            for b in doc[i].get_text("dict")["blocks"]:
                for l in b.get("lines", []):
                    for s in l["spans"]:
                        sizes[round(s["size"], 1)] += len(s["text"].strip())
        except Exception:
            continue
    return sizes.most_common(1)[0][0] if sizes else 0.0


def to_page(pt: PageText, page_rect, img_w: int, img_h: int, body: float) -> dict:
    """Paragraph blocks in image pixels, labelled like IndicOCR's layout model."""
    kx, ky = img_w / page_rect.width, img_h / page_rect.height
    ph = page_rect.height
    body = body or Counter(round(l.size, 1) for l in pt.lines).most_common(1)[0][0]
    groups: list[list[Line]] = []
    for l in pt.lines:
        mid = (l.bbox[1] + l.bbox[3]) / 2 / ph
        in_band = mid < BAND[0] or mid > BAND[1]
        heading = l.size >= body * HEADING_RATIO or (l.bold and len(l.text) <= 60 and not
                                                     (groups and groups[-1][-1].bold and groups[-1][-1].size == l.size
                                                      and len(groups[-1]) > 2))
        kind = "band" if in_band else "head" if heading else "body"
        prev = groups[-1][-1] if groups else None
        if prev is not None and groups[-1][0].kind == kind and kind != "band":
            gap = l.bbox[1] - prev.bbox[3]
            same = abs(l.size - prev.size) < 0.5
            indent = l.bbox[0] - groups[-1][0].bbox[0] > 1.5 * l.size and kind == "body"
            if same and gap < 0.8 * l.size and not indent and not _ends_short(prev, groups[-1]):
                groups[-1].append(l)
                continue
        l.kind = kind
        groups.append([l])
    blocks = []
    for order, g in enumerate(groups):
        kind = g[0].kind
        x0 = min(l.bbox[0] for l in g); y0 = min(l.bbox[1] for l in g)
        x1 = max(l.bbox[2] for l in g); y1 = max(l.bbox[3] for l in g)
        text = "\n".join(l.text for l in g)
        if kind == "band":
            label, typ = "Folio", "Text"
        elif kind == "head":
            big = g[0].size >= body * 1.6
            label, typ = ("Chapter-title" if big else "Section-title"), "Title"
        else:
            label, typ = "Paragraph", "Text"
        blocks.append({"order": order, "label": label, "type": typ,
                       "bbox_xyxy": [int(x0 * kx), int(y0 * ky), int(x1 * kx), int(y1 * ky)],
                       "conf": 1.0, "text": text})
    for g in groups:
        for l in g:
            l.__dict__.pop("kind", None)
    return {"width": img_w, "height": img_h, "blocks": blocks,
            "source": "text-layer" if pt.kind == "good" else "text-layer (font repaired)",
            "text_check": {"words": pt.verdict.words if pt.verdict else 0,
                           "common_rate": round(pt.verdict.common_rate, 3)
                           if pt.verdict and pt.verdict.common_rate is not None else None}}


def _ends_short(prev: Line, group: list[Line]) -> bool:
    """The previous line stops well short of the paragraph's right edge: a paragraph ended."""
    right = max(l.bbox[2] for l in group)
    width = right - min(l.bbox[0] for l in group)
    return len(group) >= 2 and width > 0 and right - prev.bbox[2] > 0.15 * width


def survey(doc, pages: list[int] | None = None, repair: bool = True) -> Counter:
    """How many pages of each kind (for a quick report before a run)."""
    return Counter(read_page(doc, i, repair).kind for i in (pages if pages is not None else range(len(doc))))
