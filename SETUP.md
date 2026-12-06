# Install Punarnava on Windows (Lenovo Flex 5, CPU only)

Total time: about 1 hour, mostly downloads. You need Windows 11, ~15 GB free disk, and internet
for the install only. After that everything runs offline.

---

## Step 1. Install Ubuntu (WSL2) — 10 min

1. Start menu → type **PowerShell** → right-click → **Run as administrator**.
2. Run:
   ```powershell
   wsl --install -d Ubuntu
   ```
3. Restart the laptop when asked.
4. Ubuntu opens by itself after restart (or Start menu → **Ubuntu**). Pick a username and password.
   You type this password whenever a command says `sudo`.

**Check:** in PowerShell, `wsl -l -v` shows `Ubuntu ... VERSION 2`.

All commands from here on go in the **Ubuntu** window, not PowerShell.

## Step 2. Put the source in Ubuntu — 2 min

Save `punarnava.zip` to your Windows **Downloads** folder, then in Ubuntu
(replace `YourWindowsName` with your Windows user folder name, see `ls /mnt/c/Users`):

```bash
sudo apt-get update && sudo apt-get install -y unzip
cd ~
unzip /mnt/c/Users/YourWindowsName/Downloads/punarnava.zip
cd ~/punarnava
```

Keep the project inside Ubuntu (`~/punarnava`), not on `C:`. It is much faster there.

## Step 3. Run the installer — 20–30 min

```bash
cd ~/punarnava
bash install.sh
```

It installs the system packages, a Python environment with CPU-only PyTorch, the word lists,
and the three dictionaries (C.P. Brown, Janapada, Telugu Wiktionary), then runs the tests.

**Check:** the end of the output says `45 passed` and lists:

```
  brown: 15,441 headwords, 15,859 meanings
  janapada: 19,003 headwords, 19,606 meanings
  wiktionary: 69,348 headwords, 45,176 meanings
```

If a download fails, just run `bash install.sh` again.

## Step 4. Unlock and install IndicOCR — 15 min

The model is free but gated: you must accept its license with your own account.

1. Make a free account at https://huggingface.co and log in.
2. Open https://huggingface.co/bodhan-ai/indic-ocr and click **Agree / Access repository**.
3. Go to https://huggingface.co/settings/tokens → **Create new token** → type **Read** → copy it.
4. In Ubuntu:
   ```bash
   cd ~/punarnava && source .venv/bin/activate
   hf auth login            # paste the token (older versions: huggingface-cli login)
   IDP=$(python -c "from huggingface_hub import snapshot_download as d; print(d('bodhan-ai/indic-ocr'))")
   echo "$IDP"              # where the model was downloaded (~2 GB)
   cd "$IDP" && ./install.sh; cd ~/punarnava
   ```
5. **Your laptop has no NVIDIA GPU.** IndicOCR's installer expects one. Whether it fails or
   succeeds, put the CPU build of PyTorch back afterwards:
   ```bash
   pip install --force-reinstall torch torchvision --index-url https://download.pytorch.org/whl/cpu
   ```
   If something still errors, check `$IDP/TROUBLESHOOTING.md` and send me the error text.

**Check (the real first test):** copy one book PDF into Ubuntu and OCR 5 hard pages:

```bash
mkdir -p ~/books
cp "/mnt/c/Users/YourWindowsName/Documents/somebook.pdf" ~/books/
python -m punarnava ocr ~/books/somebook.pdf out/test1 --pages 1-5
```

It prints seconds per page and an estimate for a whole book. Open `out/test1/text/p0001.md`
next to the scan and see how good it is. Runs resume: rerun the same command and it skips
finished pages.

## Step 5. Start the app

```bash
cd ~/punarnava && ./scripts/punarnava.sh
```

The Punarnava window opens on your Windows desktop (WSLg). If no window appears, use
`./scripts/punarnava.sh --browser`: it is the same app in your browser, still fully offline.

**Desktop shortcut:** copy `scripts\Punarnava.bat` to your Windows Desktop
(`cp scripts/Punarnava.bat /mnt/c/Users/YourWindowsName/Desktop/`). Double-click to start.

In the app: **Add book** → pick the PDF → run the six steps:
Read scans → Auto-clean → Find errors → Review → Finish & learn → Publish.

**Try it before IndicOCR works (demo mode):**

```bash
python scripts/make_demo.py
PUNARNAVA_DEMO_OCR=out/demo/real ./scripts/punarnava.sh
```

Then Add book → `out/demo/real_scan.pdf`. It uses your real sample page with Tesseract's real mistakes.

---

## Where things live

| What | Where |
|---|---|
| App code | `~/punarnava` |
| Your books, word list, corrections | `~/Punarnava/` — **back this up**; app updates never touch it |
| Dictionary meanings | `~/Punarnava/dictionaries/*.tsv` (`word<TAB>meaning`; add your own files here too) |
| Spellcheck word lists | `~/punarnava/data/lexicon/base/*.txt` |
| From Windows Explorer | `\\wsl$\Ubuntu\home\<ubuntu-user>\` |

## Overnight runs on the Flex 5

- Plugged in, on a hard surface.
- Windows Settings → System → Power → "When plugged in, put my device to sleep after" → **Never**.

## Linux and Mac later

- **Linux (Ubuntu/Debian):** steps 2–5 as above (`bash install.sh` works as is).
- **Mac:** `brew install python pandoc`, then `python3 -m venv .venv && .venv/bin/pip install torch torchvision -r requirements.txt && bash scripts/fetch_wordlists.sh`.
  On Apple Silicon a faster MLX build of IndicOCR exists (`HashNuke/indic-ocr-mlx`); Punarnava doesn't use it yet.
