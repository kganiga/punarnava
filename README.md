# Punarnava (పునర్నవ)

*Made new again.* Punarnava is a fully offline tool that turns old scanned Telugu books (PDFs) into clean, proofread text, with outputs for print (PDF) and e-readers (EPUB).

It's a desktop app for Windows (native, see SETUP.md), Linux and Mac, and it runs on an ordinary laptop with no GPU. The target pace is one book per day: OCR runs overnight, and you proofread in the morning.

```bash
python -m punarnava.app        # opens the Punarnava window
```

The app walks you through six steps for each book: **Read scans → Auto-clean → Find errors → Review → Finish & learn → Publish**.

**What's in the app**
- **Overview:** animated pipeline (only the next step is highlighted), book stats, what the checker found, review progress, OCR speed.
- **Live OCR:** progress ring, seconds per page, time left, aksharas read, a page grid colored by speed, the page being read with a scanning line, and each finished page's text typed out as it arrives. You can stop and resume.
- **Review:** the scan crop, the paragraph with spellcheck underlines, and a dictionary card for the suspect word (aksharas, stem + ending, which lists know it, nearest real words, meanings). Keys: `1-3` suggestion, `A` correct, `S` skip, `U` undo, `E` edit the paragraph. Typing a key while the next word loads never touches the wrong word.
- **Read & compare:** any page, scan beside text, every word colored by dictionary status; click a word to check it.
- **Dictionary:** look up any word, see the word lists, what you've learned, and your corrections. Meanings from **C.P. Brown (1903)**, **Janapada** and **Telugu Wiktionary** are installed offline by `scripts/fetch_dictionaries.py`; you can add more `word<TAB>meaning` files to `~/Punarnava/dictionaries/`.

## Pipeline

| Stage | What it does | Status |
|---|---|---|
| 1. Render | PDF → 350 DPI page images (PyMuPDF); single-image scans at their own resolution | ✅ `punarnava ocr` |
| 2. Clean | Grayscale, denoise, deskew (OpenCV projection profile, ±8°) | ✅ |
| 3. OCR | IndicOCR, two stages: IndicDocLayout (blocks, reading order) → IndicBlockOCR (text per block) → per-page JSON + Markdown. Resumable | ✅ `punarnava ocr` |
| 3b. Figures | Pictures/portraits/diagrams found by the layout stage cropped to `figures/`, kept out of the text, placed in every export | ✅ |
| 3c. Proofread | Optional, off by default: local Gemma 4 E2B compares block image and text; code guardrails (≤2 chars/word, ఱ/ఁ never touched), every change logged | ✅ `--proofread` |
| 4. Auto-fix | Unicode normalization, strip running headers/page numbers/stamps, join lines and cross-page paragraphs, keep verse lines. Every change logged | ✅ `punarnava autofix` |
| 5. Flag | High priority: stray vowel sign, Telugu+Latin mix, near-duplicate of a frequent word, previously corrected error. Low priority: unknown rare word | ✅ `punarnava flag` |
| 6. Review | Desktop app: flagged word + scan crop (from IndicOCR block boxes), keyboard-driven, fix once or across the whole book, edit paragraphs | ✅ `punarnava.app` |
| 7. Learn | Approved words and past corrections stored in `data/lexicon/` (handles 1900s spellings: ఱ, ఁ) | ✅ `punarnava approve` |
| 8. Publish | 6×9 print PDF (LuaLaTeX + Mandali, Typst fallback), EPUB, DOCX, Markdown, text; glossary appendix పాత తెలుగు పదకోశం (Brown/Janapada words rare in modern lists, with pages) | ✅ `punarnava publish` |

## Command line (same steps, no window)

```bash
python -m punarnava ocr book.pdf out/book1                    # night: OCR (resumable)
python -m punarnava autofix out/book1                         # clean/ + autofix_log.json
python -m punarnava flag out/book1                            # flags.json (high-priority first)
#   ...review: fix clean/*.md (review UI coming)...
python -m punarnava approve out/book1                         # teach the lexicon
python -m punarnava publish out/book1 --title "..." --author "..."   # book.pdf/.epub/.docx/.md/.txt
```

Try it on the bundled sample: copy `tests/sample_book` to `out/sample` and run the steps above. It has a stamp, headers, page numbers, a verse, and 3 planted OCR errors.

Run tests: `python -m pytest -q`

## Principles

- **Offline first.** No cloud calls in the default path.
- **Never silently change the text.** AI and heuristics only *flag* or *suggest*; a human approves every change. Old spellings are kept as printed.
- **Two output tiers.**
  - **Draft:** raw OCR, searchable and readable.
  - **Clean edition:** proofread, ready to print or put on an e-reader.
- **Measure, don't guess.** Every run logs seconds per page, and accuracy is checked against hand-corrected pages.

## Getting started

See [SETUP.md](SETUP.md), then run the first test:

```bash
python -m punarnava ocr book.pdf out/test1 --pages 1-5
python -m punarnava ocr book.pdf out/test1_raw --pages 1-5 --no-clean
```

Note the average seconds per page, then compare one output `.md` against its scan.

## Measured so far (one real page, `tests/real_page`)

| | Result |
|---|---|
| Tesseract 5 (old-style OCR) on this page | 3.9% akshara errors, 15 of 247 words wrong |
| Flagging: OCR errors caught | 13 of 14 flagged; the 3 debris errors flagged high; the right fix suggested for డగ్లస్, స్వేచ్ఛ, హంతకుడికి, హార్పర్‌తోనూ |
| Flagging: correct text | 0 high-priority false alarms; ~55 low-priority (verb forms not yet in the word list) |
| IndicOCR | Default: original weights, 0.1% akshara error on the real test page, ~160-320 s/page on an i7-10510U. Optional 8-bit GGUF build: 0.4%, ~80-150 s/page |

Low-priority noise drops as the lexicon learns and with the optional Wikipedia word list (`scripts/fetch_wordlists.sh`).

"Common Telugu words" setting (on by default; Overview, under What the checker found): forms seen often in both the Leipzig Corpora Collection (Telugu, CC BY 4.0, https://wortschatz.uni-leipzig.de) and CC-100 Telugu (data.statmt.org/cc-100) are not listed as "Not in dictionary". On a 30-page test book: 33% -> 20% of words to review, likely errors unchanged (84); on 300 planted one-letter misreads, 97% still caught instead of 98%. Stored as hashes in `data/lexicon/te_common.u64` (`scripts/build_common_words.py`).

## Notes

- Kindle store (KDP) does not list Telugu as a supported eBook language. EPUBs are for personal reading; test rendering of conjunct letters on your device.
- Check copyright before distributing any converted book.
