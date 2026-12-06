# Install Punarnava on Windows (native, no WSL)

Tested on Windows 11, Lenovo Flex 5 (i7-10510U, 16 GB RAM, no usable GPU). Needs ~6 GB free disk
and internet for the install only. After that everything runs offline.

## Step 1. Install — 15–30 min, mostly downloads

1. Put the project folder somewhere permanent (for example `E:\cross_platform\punarnava`).
2. Double-click **`install.bat`** in that folder.

It does, in order (safe to rerun; finished steps are skipped):

| Step | What |
|---|---|
| 1 | Finds Python 3.10–3.13 (installs Python 3.12 for your user with winget if there is none) |
| 2 | `.venv` with CPU-only PyTorch and the app's packages (pandoc comes bundled via `pypandoc_binary`) |
| 3 | Word lists (Hunspell, Subtitles) and dictionaries (C.P. Brown, Janapada, Wiktionary) |
| 4 | Runs the tests |
| 5 | IndicOCR: the 8-bit build (~1.1 GB, no account needed), plus the original weights (~1.9 GB) if you are logged in to Hugging Face. See below |
| 6 | **Punarnava** shortcuts on the Desktop and in the Start menu |

**Check:** the output says `47 passed` and `IndicOCR ready`.

Options: `install.bat -SkipOCR`, `install.bat -SkipShortcut`.

## Step 2. Start the app

Double-click **Punarnava** on the Desktop (or Start menu). No console window opens; if something
goes wrong, the error is in `%USERPROFILE%\Punarnava\app.log`.

With a console instead: `scripts\Punarnava.bat`, or `scripts\Punarnava.bat --browser` to use the
same app in your browser.

In the app: **Add book** → pick the PDF → run the six steps:
Read scans → Auto-clean → Find errors → Review → Finish & learn → Publish.

**Test OCR speed from the command line first** (prints seconds per page and a whole-book estimate):

```powershell
cd E:\cross_platform\punarnava
.venv\Scripts\python.exe -m punarnava ocr "C:\path\to\book.pdf" out\test1 --pages 1-5
```

Runs resume: rerun the same command (or press Read scans again in the app) and it skips finished
pages. Interrupting loses at most the page in progress. The first log line says which model is running.

## Two-page spreads

Scans that are wider than tall are treated as two-page spreads. Each one is cut at the fold
(the dark shadow of the gutter, or the emptiest column if there is no shadow), and each half is
straightened and read on its own, left page first. So a PDF of 89 scans where 86 are spreads
becomes a book of 175 pages.

- `--pages` always means PDF pages (scans). `--pages 5` reads both halves of scan 5.
- Book page numbers count halves, so they differ from the PDF numbers and from the numbers printed
  in the book. The log says which scan each page came from: `Page 7 (scan 5 left)`.
- The split is saved once per book in `pages.json`, so numbering never shifts on a resumed run. A
  book that was already OCR'd before this feature keeps one scan = one page.
- To force it: `$env:PUNARNAVA_SPREADS = "off"` (never split) or `"on"` (split every scan). Default is `auto`.

On photographed or curved pages the layout model sometimes draws paragraph boxes that run a line
into the next paragraph, so both paragraphs read that line. Punarnava removes such repeated lines
(only between overlapping boxes, only lines that closely match the neighbour's first or last lines).
It cannot fix the source: very low-resolution scans (around 150 dpi, like phone-camera PDFs) still
read worse than 300 dpi flatbed scans.

## Which OCR model runs

**Default: the original IndicOCR weights**, because these are rare, old books and accuracy beats speed.
Expect ~3-5 minutes per page on the Flex 5, so **14-20 hours for a 250-page book**: start it in the
evening, let it run through the next day, or split it over two nights (it resumes).

If the original weights are not downloaded, Punarnava uses the 8-bit build automatically.
To force a model for one run:

```powershell
$env:PUNARNAVA_OCR_BACKEND = "gguf"       # 8-bit: ~2.5-3.7x faster, slightly less accurate
$env:PUNARNAVA_OCR_BACKEND = "original"   # fails with a clear error if not downloaded
```

(In the app, set it in the same PowerShell window and start with `scripts\Punarnava.bat`.)

## How IndicOCR is installed

The official `bodhan-ai/indic-ocr` repo is gated (Hugging Face login + license click) and its
installer expects Linux and an NVIDIA GPU. Its license (Indic Open Model License v1.0) allows
redistribution, so `scripts/setup_indicocr.py` uses public copies instead and **verifies them**:

- **Pipeline code** (layout, reading order, cropping, Markdown rebuild), tokenizer and configs:
  checked byte for byte against the official repo's published hashes at revision `cd50d301`.
  The install refuses any file that differs.
- **Layout detector**: GGUF F32, the exact original weights.
- **Recognizer**: GGUF **Q8_0** (8-bit) from `Hansda/indic-ocr-GGUF`, run by llama.cpp's
  `llama-server` (official Windows CPU build, pinned release). This is the one compromise.

All of it lands in `data\indicocr\` inside the app folder. Built with IndicOCR from Bodhan AI / AI4Bharat.

**Measured on the Flex 5 (2026-12-06), same 3 page images, nothing else running:**

| | 8-bit GGUF | Original (default; official weights, fp32 on CPU) |
|---|---|---|
| Real test page, akshara error | 0.4% (3 edits) | 0.1% (1 edit) |
| Real test page, words to fix | 5 of 247 | 3 of 247 |
| Seconds per page (test page / book p5 / p6) | 151 / 81 / 79 | 320 / 294 / 194 |
| Book pages 5-6: words that differ between the two | 1 per page | |

Both make the same real mistake (హార్పర్ → హార్వర్). The original is ~2.5-3.7x slower for about
2 fewer words to fix per page: roughly 14-20 hours instead of 5-6 for a 250-page book.

**Original weights (one-time setup on a new machine):** accept the license at
https://huggingface.co/bodhan-ai/indic-ocr (fill in the short form), make a Read token at
https://huggingface.co/settings/tokens, run `.venv\Scripts\hf.exe auth login` and paste it, then run
`install.bat` again. They are stored in `%USERPROFILE%\.cache\huggingface\hub\` and work offline after that.

## Where things live

| What | Where |
|---|---|
| App code | the project folder |
| Your books, word list, corrections | `%USERPROFILE%\Punarnava\` — **back this up**; app updates never touch it |
| Dictionary meanings | `%USERPROFILE%\Punarnava\dictionaries\*.tsv` (`word<TAB>meaning`; add your own files here too) |
| Spellcheck word lists | `data\lexicon\base\*.txt` in the app folder |
| IndicOCR 8-bit models + llama.cpp | `data\indicocr\` in the app folder |
| IndicOCR original weights | `%USERPROFILE%\.cache\huggingface\hub\models--bodhan-ai--indic-ocr\` |

## Overnight runs on the Flex 5

- Plugged in, on a hard surface.
- Settings → System → Power → "When plugged in, put my device to sleep after" → **Never**.
- The 8-bit build uses half the logical cores by default (4 on the i7-10510U). Override: `set PUNARNAVA_THREADS=8`.
- A 14-20 hour run with the original weights: keep the laptop plugged in and cool; if it gets
  interrupted (update, power cut), just start the same book again and it picks up where it stopped.

## Demo mode (no OCR model needed)

```powershell
.venv\Scripts\python.exe scripts\make_demo.py
$env:PUNARNAVA_DEMO_OCR = "out\demo\real"; scripts\Punarnava.bat
```

Then Add book → `out\demo\real_scan.pdf`.

## Linux and Mac

- `bash install.sh` (Ubuntu/Debian; installs system packages with apt), then
  `python scripts/setup_indicocr.py` after installing llama.cpp so `llama-server` is on PATH
  (Mac: `brew install llama.cpp`). Start with `./scripts/punarnava.sh`.
- On Apple Silicon a faster MLX build of IndicOCR exists (`HashNuke/indic-ocr-mlx`); Punarnava doesn't use it yet.
