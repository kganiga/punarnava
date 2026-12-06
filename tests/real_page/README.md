# Real page fixture

- `scan.jpg`: page 5 of a Telugu Tom Sawyer translation (modern print), supplied by Khalil.
- `truth.md`: hand-typed answer key, exactly as printed. **Please proofread it.** Scores are only as good as this file.
- `tesseract.txt`: Tesseract 5 output (`tel`, tessdata_best, `--psm 4`): the "old OCR" baseline.

The book is under copyright: keep this fixture out of any public repo.

Score IndicOCR on it once installed:

    python -m punarnava ocr <pdf with this page> out/realpage --pages N
    python -m punarnava score out/realpage/text/p000N.md tests/real_page/truth.md
    python scripts/eval_flags.py out/realpage/text/p000N.md tests/real_page/truth.md
