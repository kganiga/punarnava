"""The book's parts: cover, front matter (preface, dedication, contents...), where the story starts,
chapters, and end matter. OCR reads every page as plain text, so without this the cover, the
ముందుమాట and the first chapter run together.

What is detected, and how sure it is:
  cover        a first page kept as a picture                                   reliable
  front        a heading named like front matter (ముందుమాట, పీఠిక, అంకితం...)      reliable
  body_start   the first heading that is not front matter, if it comes early     good guess
               (pages before it with no heading at all are taken as front matter: a guess,
               because a blurb or a preface without a title looks like story text)
  chapters     headings in the story (#/## from the layout model), numbered or named
  back_start   a heading named like end matter (రచయిత గురించి, అనుబంధం...)        reliable
Novels without chapter headings and untitled front pages cannot be told apart from text: the
Structure view shows the guess and one click fixes it. The user's choices are stored in book.json
"structure" and win over the guess.
"""
import regex

from . import telugu

FRONT_NAMES = ["ముందుమాట", "ముందు మాట", "పీఠిక", "ఉపోద్ఘాతం", "అంకితం", "విషయసూచిక", "విషయ సూచిక",
               "కృతజ్ఞతలు", "నా మాట", "నామాట", "రచయిత మాట", "ప్రస్తావన", "అభినందన", "ఆశీస్సులు",
               "ఆశీర్వాదం", "ప్రకాశకుల మాట", "ప్రచురణకర్తల మాట", "సమర్పణ", "పరిచయం", "మున్నుడి", "అవతారిక"]
BACK_NAMES = ["రచయిత గురించి", "రచయిత పరిచయం", "అనుబంధం", "పదకోశం", "పదసూచిక", "ఉపయుక్త గ్రంథాలు"]
CHAPTER = regex.compile(r"^(?:\d+|[౦-౯]+|[IVXLC]+\.?|అధ్యాయం|అధ్యాయము|భాగం|భాగము|ప్రకరణం|ప్రకరణము)\b")
HEADING = regex.compile(r"^(#{1,6})\s+(.+)$")
PICTURE = regex.compile(r"^!\[[^\]]*\]\(figures/p\d+_page\.png\)$")
EARLY = 25          # the story starts within this many pages, or we do not guess

ROLES = ("cover", "front", "body", "back")


def _norm(s: str) -> str:
    return regex.sub(r"[\s\p{P}]+", "", telugu.normalize(s))


def _named(title: str, names) -> bool:
    t = _norm(title)
    return any(t.startswith(_norm(n)) for n in names)


def headings(paras: list[str]) -> list[tuple[int, int, str]]:
    """(paragraph index, level, text) of the headings on a page."""
    out = []
    for i, p in enumerate(paras):
        m = HEADING.match(p.strip())
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out


def guess(pages: list[list[str]]) -> dict:
    """Automatic structure. pages: paragraphs per book page (index = page - 1).
    Returns {"cover": page|None, "front": [pages], "body_start": page, "back_start": page|None,
             "chapters": [{"page", "para", "title"}], "sure": {...}}"""
    cover = None
    first = next((i for i, p in enumerate(pages) if p), None)
    if first is not None and len(pages[first]) == 1 and PICTURE.match(pages[first][0].strip()):
        cover = first + 1
    body_start, sure = None, False
    front, named_front = [], False
    for n, paras in enumerate(pages, 1):
        if n == cover or not paras:
            continue
        hs = headings(paras)
        if hs and _named(hs[0][2], FRONT_NAMES):
            front.append(n)
            named_front = True
            continue
        if hs and not _named(hs[0][2], BACK_NAMES):
            if n <= EARLY:
                body_start, sure = n, True
            break
        if n > EARLY:
            break
        if named_front:                       # untitled text right after named front matter
            body_start = n
            break
        front.append(n)                       # untitled: front matter until a heading shows up
    if body_start is None:
        # no early heading: after named front matter the next page starts the story, else page 1
        if named_front:
            body_start = max(front) + 1
            front = [p for p in front if p < body_start]
        else:
            body_start = (cover + 1) if cover else (first + 1 if first is not None else 1)
            front = []
    front = [p for p in front if p < body_start]
    back_start, chapters = None, []
    for n in range(body_start, len(pages) + 1):
        for i, level, title in headings(pages[n - 1]):
            if back_start is None and _named(title, BACK_NAMES):
                back_start = n
            elif back_start is None:
                chapters.append({"page": n, "para": i, "title": title})
    return {"cover": cover, "front": front, "body_start": body_start, "back_start": back_start,
            "chapters": chapters,
            "sure": {"body_start": sure or named_front, "front": named_front and not any(
                not headings(pages[p - 1]) for p in front)}}


def resolve(pages: list[list[str]], saved: dict | None) -> dict:
    """The guess with the user's choices (book.json "structure") applied."""
    g = guess(pages)
    s = saved or {}
    if s.get("body_start"):
        g["body_start"] = int(s["body_start"])
        g["front"] = [p for p in range(1, g["body_start"]) if p != g["cover"] and pages[p - 1]]
        g["sure"]["body_start"] = g["sure"]["front"] = True
    if "back_start" in s:
        g["back_start"] = int(s["back_start"]) if s["back_start"] else None
    drop = {(int(p), int(i)) for p, i in s.get("not_chapters", [])}
    g["chapters"] = [c for c in g["chapters"] if (c["page"], c["para"]) not in drop
                     and c["page"] >= g["body_start"] and (not g["back_start"] or c["page"] < g["back_start"])]
    for p in s.get("chapter_pages", []):
        p = int(p)
        if not any(c["page"] == p for c in g["chapters"]) and 1 <= p <= len(pages):
            g["chapters"].append({"page": p, "para": 0, "title": "", "added": True})
    g["chapters"].sort(key=lambda c: (c["page"], c["para"]))
    g["confirmed"] = bool(s.get("confirmed"))
    return g


def mark(pages: list[list[str]], st: dict) -> list[list[str]]:
    """Pages with invisible part markers for the exporters: '<!-- frontmatter -->' before the
    first front page, '<!-- mainmatter -->' where the story starts, '<!-- backmatter -->', and
    '<!-- chapter -->' before a chapter the user marked that has no heading."""
    out = [list(p) for p in pages]
    if st.get("front"):
        f = min(st["front"])
        out[f - 1].insert(0, "<!-- frontmatter -->")
    b = st.get("body_start") or 1
    if 1 <= b <= len(out):
        out[b - 1].insert(0, "<!-- mainmatter -->")
    for c in st.get("chapters", []):
        if c.get("added") and c["page"] != b and 1 <= c["page"] <= len(out):
            out[c["page"] - 1].insert(0, "<!-- chapter -->")
    k = st.get("back_start")
    if k and 1 <= k <= len(out):
        out[k - 1].insert(0, "<!-- backmatter -->")
    return out


def preview(pages: list[list[str]], st: dict, upto: int = 40) -> list[dict]:
    """For the Structure view: each early page's role, its first words, and its headings."""
    rows = []
    for n in range(1, min(len(pages), max(upto, st.get("body_start") or 0) + 5) + 1):
        paras = pages[n - 1]
        role = ("cover" if n == st.get("cover") else "front" if n in st.get("front", [])
                else "back" if st.get("back_start") and n >= st["back_start"] else "body")
        text = next((p for p in paras if not p.startswith("<!--")), "")
        rows.append({"page": n, "role": role, "start": n == st.get("body_start"),
                     "first": regex.sub(r"\s+", " ", HEADING.sub(r"\2", text))[:90],
                     "headings": [h[2] for h in headings(paras)],
                     "chapter": any(c["page"] == n for c in st.get("chapters", []))})
    return rows
