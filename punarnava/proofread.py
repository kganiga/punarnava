"""Optional proofreading stage: a small local vision-language model (Gemma 4 E2B, GGUF on the
bundled llama.cpp) looks at each text block's image and its OCR text and proposes fixes.

OFF by default. It runs fully offline (llama-server on 127.0.0.1). The model only *proposes*;
this module decides, with rules in code, which edits are applied:

  * only one-word-for-one-word replacements (no inserted, dropped, merged or split words)
  * at most MAX_CHARS (2) characters changed in a word (Unicode code points)
  * ఱ and ఁ are never removed, added or modernised (ఱ->ర, ఁ->న/ం), nor -ము -> -ం
  * no Latin letters or digits introduced into a Telugu word
  * a block where the model rewrote too much (> MAX_SHARE of words) is rejected whole

Every proposal, accepted or rejected (with the reason), goes to <book>/proofread/pNNNN.json,
which the Review screen shows. The OCR text is kept in block["ocr_text"].

Model files (scripts/setup_proofread.py, no login): data/proofread/
  gemma-4-E2B_q4_0-it.gguf   (google/gemma-4-E2B-it-qat-q4_0-gguf, Apache-2.0)
  gemma-4-E2B-it-mmproj.gguf (the vision projector from the same repo)
"""
import base64
import difflib
import json
import os
import time
import urllib.request
from pathlib import Path

from . import telugu

APP_DIR = Path(__file__).resolve().parent.parent
MODEL = "gemma-4-E2B_q4_0-it.gguf"
MMPROJ = "gemma-4-E2B-it-mmproj.gguf"
MAX_CHARS = 2
MAX_SHARE = 0.3
OLD_LETTERS = ("ఱ", "ఁ")
TEXT_LABELS = {"Paragraph", "Title", "Chapter-title", "Section-title", "Sub-section-title",
               "Sub-sub-section-title", "List", "Footnote", "Image-caption", "Answer", "Question"}

PROMPT = """This image is one block of a printed Telugu book. Below is the text an OCR program read from it.
Compare the OCR text with the image letter by letter. Find only words the OCR clearly misread.
Rules:
- Keep old spellings exactly as printed, including ఱ and ఁ. Do not modernise anything.
- Never add, remove, merge or split words.
Answer with one line per misread word, in the form:  OCR word -> word in the image
If every word is correct, answer exactly: NONE
No explanations.

OCR text:
{text}"""
PAIR = r"^\s*[-*\d.)\s]*(\S+)\s*(?:->|→|=>)\s*(\S+)\s*$"


def bundle_dir() -> Path:
    return Path(os.environ.get("PUNARNAVA_PROOFREAD_DIR", APP_DIR / "data" / "proofread"))


def is_installed() -> bool:
    from .indicocr import _llama_server
    d = bundle_dir()
    return (d / MODEL).exists() and (d / MMPROJ).exists() and _llama_server() is not None


def enabled() -> bool:
    """Off unless PUNARNAVA_PROOFREAD=1 (or the app's option) asks for it."""
    return os.environ.get("PUNARNAVA_PROOFREAD", "0") == "1"


# ---------------- guardrails (pure functions, tested without the model) ----------------

def _cp_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def check_word(old: str, new: str) -> str:
    """'' if the edit old -> new is allowed, else the reason it is rejected."""
    if old == new:
        return "unchanged"
    for ch in OLD_LETTERS:
        if old.count(ch) != new.count(ch):
            return f"changes {ch}"
    if old.count("ము") > new.count("ము") and new.count("ం") > old.count("ం"):
        return "modernises ము to ం"
    if any(c.isascii() and c.isalnum() for c in new) and not any(c.isascii() and c.isalnum() for c in old):
        return "adds Latin letters/digits"
    d = _cp_distance(old, new)
    if d > MAX_CHARS:
        return f"{d} characters changed (max {MAX_CHARS})"
    return ""


def review_block(ocr_text: str, proposed: str) -> tuple[str, list[dict]]:
    """Apply the allowed word edits of `proposed` to `ocr_text`.

    Returns (new text, log entries {old, new, status, reason}). Spacing and line breaks of the
    OCR text are kept; only the accepted words are swapped in place."""
    import regex
    proposed = telugu.normalize(proposed).strip().strip("`").strip()
    toks = [(m.start(), m.end(), m.group()) for m in regex.finditer(r"\S+", ocr_text)]
    old_words = [t[2] for t in toks]
    new_words = proposed.split()
    log = []
    if not new_words:
        return ocr_text, [{"old": ocr_text, "new": "", "status": "rejected", "reason": "empty answer"}]
    sm = difflib.SequenceMatcher(a=old_words, b=new_words, autojunk=False)
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    changed = sum(max(i2 - i1, j2 - j1) for _, i1, i2, j1, j2 in ops)
    if changed > max(2, MAX_SHARE * len(old_words)):
        return ocr_text, [{"old": " ".join(old_words[i1:i2]), "new": " ".join(new_words[j1:j2]),
                           "status": "rejected", "reason": f"model rewrote {changed} of {len(old_words)} words"}
                          for _, i1, i2, j1, j2 in ops]
    out = list(old_words)
    for op, i1, i2, j1, j2 in ops:
        o, n = " ".join(old_words[i1:i2]), " ".join(new_words[j1:j2])
        if op != "replace" or (i2 - i1) != (j2 - j1):
            log.append({"old": o, "new": n, "status": "rejected",
                        "reason": {"insert": "adds words", "delete": "drops words"}.get(op, "merges/splits words")})
            continue
        for k in range(i2 - i1):
            ow, nw = old_words[i1 + k], new_words[j1 + k]
            reason = check_word(ow, nw)
            if reason == "unchanged":
                continue
            log.append({"old": ow, "new": nw, "status": "rejected" if reason else "accepted", "reason": reason})
            if not reason:
                out[i1 + k] = nw
    # rebuild with the OCR text's own whitespace
    text, last = [], 0
    for (s, e, _), w in zip(toks, out):
        text.append(ocr_text[last:s] + w)
        last = e
    text.append(ocr_text[last:])
    return "".join(text), log


def parse_pairs(answer: str):
    """'old -> new' lines of a model answer; None if the answer is not in that form
    (then it is treated as a corrected copy of the whole block)."""
    import regex
    answer = answer.strip().strip("`").strip()
    if not answer or answer.upper().startswith("NONE"):
        return []
    lines = [l for l in answer.splitlines() if l.strip()]
    pairs = [regex.match(PAIR, l) for l in lines]
    if not all(pairs):
        return None
    return [(m.group(1), m.group(2)) for m in pairs]


def review_pairs(ocr_text: str, pairs) -> tuple[str, list[dict]]:
    """Apply allowed 'old -> new' word fixes to ocr_text (same rules as review_block).
    The old word must occur exactly once in the block, so the fix lands where the model meant."""
    import regex
    text, log = ocr_text, []
    pairs = [(o, n) for o, n in pairs if telugu.normalize(o) != telugu.normalize(n)]   # echoes
    if len(pairs) > max(2, MAX_SHARE * len(ocr_text.split())):
        return ocr_text, [{"old": o, "new": n, "status": "rejected",
                           "reason": f"model changed {len(pairs)} words"} for o, n in pairs]
    for o, n in pairs:
        o, n = telugu.normalize(o), telugu.normalize(n)
        if o == n:
            continue
        hits = [m for m in regex.finditer(r"\S+", text) if m.group() == o or
                m.group().strip(".,;:!?\"'‘’“”()-") == o]
        reason = check_word(o, n)
        if not hits:
            reason = "not in the OCR text"
        elif len(hits) > 1:
            reason = f"appears {len(hits)} times in the block"
        log.append({"old": o, "new": n, "status": "rejected" if reason else "accepted", "reason": reason})
        if not reason:
            m = hits[0]
            text = text[:m.start()] + m.group().replace(o, n, 1) + text[m.end():]
    return text, log


def review_answer(ocr_text: str, answer: str) -> tuple[str, list[dict]]:
    pairs = parse_pairs(answer)
    return review_pairs(ocr_text, pairs) if pairs is not None else review_block(ocr_text, answer)


# ---------------- the model ----------------

class Proofreader:
    def __init__(self, threads: int = 0):
        from .indicocr import _LlamaServer   # same start/stop/health logic as the OCR server
        d = bundle_dir()
        threads = threads or int(os.environ.get("PUNARNAVA_THREADS", 0)) or max(1, (os.cpu_count() or 2) // 2)
        self.server = _LlamaServer(d, threads, model=d / MODEL, mmproj=d / MMPROJ,
                                   extra=["--ctx-size", "4096", "--jinja", "--reasoning-budget", "0",
                                          "--image-max-tokens", "1024"],
                                   log_name="proofread-server.log")

    def propose(self, image_png: bytes, text: str) -> str:
        data = {"messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,"
                                                        + base64.b64encode(image_png).decode("ascii")}},
                    {"type": "text", "text": PROMPT.format(text=text)}]}],
                "temperature": 0, "max_tokens": 400, "cache_prompt": False,
                "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(self.server.url + "/v1/chat/completions", json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.load(r)["choices"][0]["message"]["content"]

    def proofread_page(self, page: dict, image_path: str) -> list[dict]:
        """Proofread every text block of an OCR'd page in place; returns the change log."""
        import cv2
        from .imageio import imread
        img = imread(image_path)
        h, w = img.shape[:2]
        log = []
        for b in sorted(page.get("blocks", []), key=lambda b: b.get("order", 0)):
            text = (b.get("text") or "").strip()
            if b.get("label") not in TEXT_LABELS or not text or not any(telugu.is_telugu_char(c) for c in text):
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in b["bbox_xyxy"])
            crop = img[max(0, y0 - 4):min(h, y1 + 4), max(0, x0 - 4):min(w, x1 + 4)]
            ok, png = cv2.imencode(".png", crop)
            t = time.time()
            try:
                proposed = self.propose(png.tobytes(), text)
            except Exception as e:                      # a model failure never loses OCR text
                log.append({"block": b.get("order"), "old": "", "new": "", "status": "rejected",
                            "reason": f"model error: {e}"})
                continue
            new_text, entries = review_answer(b["text"], proposed)
            for e in entries:
                e["block"] = b.get("order")
                e["seconds"] = round(time.time() - t, 1)
            log.extend(entries)
            if new_text != b["text"]:
                b.setdefault("ocr_text", b["text"])
                b["text"] = new_text
        return log

    def close(self):
        self.server.close()


def load() -> Proofreader:
    if not is_installed():
        raise RuntimeError("Proofreader model not installed. Run: python scripts/setup_proofread.py")
    return Proofreader()


def write_log(book: Path, name: str, log: list[dict], seconds: float):
    from .ocr import _write_atomic
    (book / "proofread").mkdir(exist_ok=True)
    _write_atomic(book / "proofread" / f"{name}.json",
                  json.dumps({"seconds": round(seconds, 1), "changes": log}, ensure_ascii=False, indent=1))
