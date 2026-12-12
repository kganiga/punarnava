"""Per-book quality report: where to proofread first, and what auto-clean changed.

Writes quality.json and quality.html (one self-contained page; opens in any browser) into the
book folder. Built from files the pipeline already writes: clean/, flags.json, review.json,
autofix_log.json. Nothing here is a measured error rate: that needs a hand-checked page
(punarnava score). These are the signals that predict errors, per page, so a day's review can
start with the worst pages.
"""
import html
import json
from collections import Counter
from pathlib import Path

from . import footnotes, telugu


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def build(book: Path, pages: list[list[str]], known=None) -> dict:
    """pages: clean paragraphs per page (index = page - 1). known: optional word -> bool
    (dictionary or common Telugu) for the share of words a word list knows."""
    flags = _read(book / "flags.json", {}).get("flags", [])
    review = _read(book / "review.json", {})
    log = _read(book / "autofix_log.json", [])
    per = []
    total_words = known_words = 0
    for n, paras in enumerate(pages, 1):
        ws = [w for p in paras for w in telugu.words(p)]
        k = sum(1 for w in ws if known and known(w)) if known else 0
        total_words += len(ws)
        known_words += k
        fl = [f for f in flags if f["page"] == n]
        open_ = [f for f in fl if f["id"] not in review]
        hi = sum(f["priority"] == "high" for f in open_)
        lo = len(open_) - hi
        per.append({"page": n, "words": len(ws), "known": k, "flags": len(fl),
                    "high_open": hi, "low_open": lo, "reviewed": len(fl) - len(open_),
                    "footnotes": sum(1 for p in paras if footnotes.is_note(p)),
                    # suspicion per 100 words: an open high flag counts 1, a low one a quarter
                    "suspect": round(100 * (hi + 0.25 * lo) / len(ws), 2) if ws else 0.0})
    actions = Counter(e.get("action") for e in log if isinstance(e, dict))
    reasons = Counter(f["reason"] for f in flags if f["id"] not in review)
    worst = sorted((p for p in per if p["words"]), key=lambda p: -p["suspect"])[:15]
    return {
        "pages": len(pages), "pages_with_text": sum(1 for p in per if p["words"]),
        "words": total_words,
        "known_share": round(known_words / total_words, 4) if (known and total_words) else None,
        "flags": len(flags), "reviewed": sum(1 for f in flags if f["id"] in review),
        "high_open": sum(p["high_open"] for p in per), "low_open": sum(p["low_open"] for p in per),
        "open_by_reason": dict(reasons.most_common()),
        "autoclean": {"page_numbers_headers_stamps": actions["removed_page_number"]
                      + actions["removed_running_header"] + actions["removed_stamp"],
                      "line_break_joins": actions["joined_broken_word"],
                      "cross_page_joins": actions["joined_across_pages"],
                      "letter_fixes_from_book_evidence": actions["book_fix"],
                      "split_glued_words": actions["split_glued_words"],
                      "footnotes": actions["footnote"]},
        "letter_fixes": [{"page": e["page"], "old": e.get("old"), "new": e.get("new"), "why": e.get("text")}
                         for e in log if isinstance(e, dict) and e.get("action") == "book_fix"],
        "proofread_first": [p["page"] for p in worst if p["suspect"] > 0],
        "per_page": per,
    }


def to_html(r: dict, title: str = "") -> str:
    e = html.escape
    ac = r["autoclean"]
    rows = "".join(
        f"<tr class='{'hot' if p['page'] in r['proofread_first'][:5] else ''}'><td>{p['page']}</td>"
        f"<td>{p['words']}</td><td>{p['high_open']}</td><td>{p['low_open']}</td><td>{p['reviewed']}</td>"
        f"<td>{p['footnotes'] or ''}</td><td><span class='bar' style='width:{min(100, p['suspect'] * 8):.0f}px'></span>"
        f" {p['suspect']}</td></tr>" for p in r["per_page"] if p["words"])
    fixes = "".join(f"<li>p{x['page']}: {e(x['old'] or '')} → {e(x['new'] or '')}</li>" for x in r["letter_fixes"])
    reasons = "".join(f"<li>{e(k)}: {v}</li>" for k, v in r["open_by_reason"].items())
    known = f"{r['known_share']:.1%}" if r["known_share"] is not None else "n/a"
    return f"""<!DOCTYPE html><html lang="te"><head><meta charset="utf-8">
<title>Quality report: {e(title)}</title><style>
body{{font:15px/1.5 system-ui,'Nirmala UI',sans-serif;margin:2rem auto;max-width:900px;color:#2b2620;padding:0 1rem}}
h1{{font-size:1.4rem}} .k{{display:grid;grid-template-columns:repeat(4,1fr);gap:.6rem;margin:1rem 0}}
.k div{{background:#f6f1e7;border-radius:8px;padding:.6rem .8rem}} .k b{{display:block;font-size:1.3rem}}
table{{border-collapse:collapse;width:100%;font-size:14px}} td,th{{padding:.25rem .5rem;border-bottom:1px solid #e8e0d0;text-align:right}}
th:first-child,td:first-child{{text-align:left}} tr.hot{{background:#fff1e0}}
.bar{{display:inline-block;height:8px;background:#c76a3a;border-radius:4px;vertical-align:middle}}
.note{{color:#776b5c;font-size:13px}}</style></head><body>
<h1>Quality report{': ' + e(title) if title else ''}</h1>
<p class="note">These are warning signs, not a measured error rate. A true error rate needs a page typed by hand
and compared (python -m punarnava score). Use this to decide which pages to proofread first.</p>
<div class="k"><div><b>{r['pages_with_text']}</b>pages with text</div><div><b>{r['words']:,}</b>words</div>
<div><b>{known}</b>words a word list knows</div><div><b>{r['high_open']}</b>high-priority words open</div></div>
<h2>Proofread these pages first</h2><p>{', '.join(map(str, r['proofread_first'][:15])) or 'Nothing open.'}</p>
<h2>What auto-clean changed</h2><ul>
<li>Page numbers, running headers and stamps removed: {ac['page_numbers_headers_stamps']}</li>
<li>Words rejoined at line ends: {ac['line_break_joins']}</li>
<li>Paragraphs joined across pages: {ac['cross_page_joins']}</li>
<li>Run-together words split: {ac['split_glued_words']}</li>
<li>Footnotes found: {ac['footnotes']}</li>
<li>Letters fixed from this book's evidence: {ac['letter_fixes_from_book_evidence']}</li></ul>
{('<ul>' + fixes + '</ul>') if fixes else ''}
<h2>Still open, by reason</h2><ul>{reasons or '<li>none</li>'}</ul>
<h2>Every page</h2><table><tr><th>Page</th><th>Words</th><th>High open</th><th>Low open</th><th>Reviewed</th>
<th>Notes</th><th>Suspicion per 100 words</th></tr>{rows}</table></body></html>
"""


def write(book: Path, pages: list[list[str]], title: str = "", known=None) -> dict:
    r = build(book, pages, known)
    (book / "quality.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    (book / "quality.html").write_text(to_html(r, title), encoding="utf-8")
    return r
