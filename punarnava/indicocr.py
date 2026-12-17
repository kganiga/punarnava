"""IndicOCR on CPU: the official pipeline code with GGUF models served by llama.cpp.

Built with IndicOCR from Bodhan AI / AI4Bharat (Indic Open Model License v1.0).

Two backends, picked by load() / PUNARNAVA_OCR_BACKEND:
  1. "original" (default when downloaded): the official bodhan-ai/indic-ocr weights (PyTorch, fp32
     on CPU), from data/indicocr/original (scripts/setup_original.py), PUNARNAVA_INDICOCR_ORIGINAL
     or the local Hugging Face cache. Most accurate;
     ~200-320 s/page on an i7-10510U. Chosen as default for rare/old books.
  2. "gguf": data/indicocr/ from scripts/setup_indicocr.py. Layout detector with the exact F32
     weights in PyTorch; recognizer Q8_0 in llama-server. No login, ~2.5-3.7x faster, slightly
     less accurate. Used automatically if the original is not downloaded.
The layout/recognizer glue below follows Hansda/indic-ocr-GGUF's indic_ocr_gguf.py.
"""
import atexit
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from io import BytesIO
from pathlib import Path

from . import loops

APP_DIR = Path(__file__).resolve().parent.parent
RECOGNIZER = "IndicBlockOCR-Q8_0.gguf"
MMPROJ = "mmproj-IndicBlockOCR-Q8_0.gguf"
LAYOUT = "IndicDocLayout-F32.gguf"


def bundle_dir() -> Path:
    return Path(os.environ.get("PUNARNAVA_INDICOCR", APP_DIR / "data" / "indicocr"))


def is_installed() -> bool:
    d = bundle_dir()
    return all((d / f).exists() for f in (RECOGNIZER, MMPROJ, LAYOUT, "code/indic_ocr.py")) \
        and _llama_server() is not None


def _llama_server():
    exe = bundle_dir() / "llama" / ("llama-server.exe" if os.name == "nt" else "llama-server")
    return str(exe) if exe.exists() else shutil.which("llama-server")


def _device() -> str:
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def original_dir() -> Path:
    """Where scripts/setup_original.py puts the official weights (no Hugging Face login needed)."""
    return Path(os.environ.get("PUNARNAVA_INDICOCR_ORIGINAL", bundle_dir() / "original"))


def _original_snapshot():
    d = original_dir()
    if (d / "indic_ocr.py").is_file() and any((d / "weights" / "ocr").glob("*.safetensors")):
        return str(d)
    if os.environ.get("PUNARNAVA_INDICOCR_ORIGINAL"):
        return str(d)
    try:                                    # older installs: the Hugging Face cache
        from huggingface_hub import snapshot_download
        return snapshot_download("bodhan-ai/indic-ocr", local_files_only=True)
    except Exception:
        return None


def _add_path(p) -> None:
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def load(backend: str = ""):
    """Return a parser with .parse(image_path) -> dict, .close() and .backend.

    Default: the original weights if downloaded, else the GGUF build. PUNARNAVA_OCR_BACKEND=gguf
    or =original forces one (original then fails loudly if it is not downloaded)."""
    backend = backend or os.environ.get("PUNARNAVA_OCR_BACKEND", "")
    if backend in ("", "original"):
        snap = _original_snapshot()
        if snap:
            return _OriginalParser(snap)
        if backend == "original":
            raise RuntimeError("Original IndicOCR weights not downloaded. See SETUP.md, 'Original weights'.")
    if not is_installed():
        raise RuntimeError(r"IndicOCR is not installed. Run:  .venv\Scripts\python scripts\setup_indicocr.py"
                           if os.name == "nt" else "IndicOCR is not installed. Run: python scripts/setup_indicocr.py")
    return GGUFParser(bundle_dir())


# A second reading for a block that came back as a repetition loop (punarnava/loops.py).
# What makes the model loop (all 7 cases in one book, curved low-resolution scans): the layout box
# also holds slivers of the lines above and below, which it cannot read. Cropping the block 15%
# tighter at top and bottom gave the clean, correct line in 6 of 7 (8-bit test); the full box with
# any sampler setting either looped again or made words up from the slivers. The 8-bit model also
# gets llama.cpp's DRY sampler, which penalises a sequence that starts to repeat itself but leaves
# ordinary text alone (a plain repetition penalty would push it off the vowel signs Telugu reuses).
RETRY_PARAMS = {"dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 4, "dry_penalty_last_n": 4096}
RETRY_SHRINK = 0.15


def _tighter(image, f: float = RETRY_SHRINK):
    """The block's crop without the slivers of other lines at its top and bottom.

    Where the rows of ink show a part line at an edge (a band touching the edge, much shorter
    than the block's own lines), cut in the gap after it: the block's own lines all stay (a flat
    15% off a four-line paragraph cut its first line away). Otherwise cut f of the height, but
    never more than half a line."""
    import numpy as np
    from .edgelines import _bands, dark
    w, h = image.size
    bands = _bands(dark(np.asarray(image.convert("L"))).mean(axis=1)) if h >= 24 else []
    inner = [e - s for s, e in bands if s > 1 and e < h - 1]
    lh = float(np.median(inner)) if inner else 0.0
    top, bottom = 0, h
    if lh and len(bands) > 1:
        s, e = bands[0]
        if s <= 1 and e - s < 0.6 * lh:
            top = (e + bands[1][0]) // 2
        s, e = bands[-1]
        if e >= h - 1 and e - s < 0.6 * lh:
            bottom = (bands[-2][1] + s) // 2
    if top or bottom < h:
        return image.crop((0, top, w, bottom)) if bottom - top >= 24 else image
    cut = int(h * f)
    if lh:
        cut = min(cut, int(lh / 2))
    return image.crop((0, cut, w, h - cut)) if h - 2 * cut >= 24 else image


def _flat(image, f: float = RETRY_SHRINK):
    """The block's crop without the top and bottom f of its height."""
    w, h = image.size
    cut = int(h * f)
    return image.crop((0, cut, w, h - cut)) if h - 2 * cut >= 24 else image


def _again(r, flat: bool = False):
    """The same request with the tighter crop (flat: f off each edge, the last resort)."""
    from types import SimpleNamespace
    if getattr(r, "trimmed", False):
        return r
    return SimpleNamespace(prompt=r.prompt, image=_flat(r.image) if flat else _tighter(r.image), trimmed=True)


def _detect_and_read(layout, ocr, image_path: str, retry=None, stuck=None) -> dict:
    """IndicOCR's two stages, then lines read twice by overlapping paragraph boxes removed.
    retry (optional request -> text) reads a block again when it came back as a loop; stuck
    (optional set) holds readings the backend knows got stuck (stopped by a length cap)."""
    from .overlap import clean
    found = layout.detect(image_path)
    with _LoopGuard(ocr, retry, stuck) as guard, _Preview(ocr, found, image_path):
        page = ocr.run(image_path, found)
    record = {**page.as_record(), "markdown": page.markdown}
    clean(record["blocks"])
    guard.mark(record)
    edges(record, image_path)
    return record


def edges(record: dict, image_path) -> list:
    """Remove lines the recognizer made up from half a neighbouring line at a box edge
    (punarnava/edgelines.py) and note every finding in record["edge_lines"], for Review."""
    from . import edgelines
    try:
        found = edgelines.remove(record["blocks"], image_path)
    except Exception as e:                    # never lose a page over this check
        print(f"edge line check skipped: {e}")
        return []
    record["edge_checked"] = True
    if found:
        record["edge_lines"] = [{**f, "order": record["blocks"][f["block"]].get("order", f["block"])}
                                for f in found]
    return found


class _LoopGuard:
    """Checks every block the recognizer returns for a repetition loop ("... ... ..." or one word
    to the length limit) and has it read again with retry. The second reading is kept only if it
    does not loop. A block that still loops keeps its text (raw OCR stays raw) and is marked
    "loop": auto-clean cuts the garbage off and Review shows the place; the app lists such pages
    so they can be read again."""

    def __init__(self, ocr, retry, stuck=None):
        self.ocr, self.retry, self.log = ocr, retry, []
        self.stuck = stuck if stuck is not None else set()
        self._had = None

    def bad(self, text: str) -> bool:
        return text in self.stuck or loops.is_loop(text)

    def __enter__(self):
        backend = self.ocr.backend
        self._had = backend.__dict__.get("transcribe")       # an instance override (8-bit drafts)
        inner = backend.transcribe

        def transcribe(requests):
            out = list(inner(requests))
            for i, t in enumerate(out):
                if self.bad(t):
                    entry = {"first": len(t), "retried": False}
                    if self.retry:
                        try:
                            again = self.retry(requests[i])
                            entry["retried"] = True
                            if self.bad(again or t) and hasattr(requests[i], "image"):
                                # the part lines were not the trouble: 15% off each edge instead
                                again = self.retry(_again(requests[i], flat=True))
                            if again and not self.bad(again):
                                out[i] = again
                                entry["fixed"] = True
                        except Exception as e:     # a failed retry must never stop the page
                            entry["error"] = f"{type(e).__name__}: {e}"
                    self.log.append((out[i], entry))
            return out
        backend.transcribe = transcribe
        return self

    def __exit__(self, *exc):
        backend = self.ocr.backend
        if self._had is not None:
            backend.transcribe = self._had
        else:
            backend.__dict__.pop("transcribe", None)
        return False

    def mark(self, record: dict) -> None:
        """Note on the page what happened: blocks read again, and blocks that still loop."""
        if self.log:
            record["loop_retries"] = [e for _, e in self.log]
        retried = any(e.get("retried") for _, e in self.log)
        for blk in record.get("blocks", []):
            t = blk.get("text") or ""
            if loops.is_loop(t) or t in self.stuck:
                blk["loop"] = {"retried": retried}


class _Preview:
    """Live preview for the app: saves each block's text to <book>/live/<page>.json the moment the
    recognizer returns it, so the page can be shown filling in while it is read.

    It only watches. The recognizer gets exactly the batches it would get anyway (slices of its own
    batch_size), so the page's text is unchanged; the final text still comes from the full pipeline
    (overlap clean-up, preprocess, figures, proofreading). A failure here never stops the OCR.
    """

    def __init__(self, ocr, found, image_path: str):
        img = Path(image_path)
        self.path = img.parent.parent / "live" / f"{img.stem}.json" if img.parent.name == "images" else None
        self.ocr, self.found, self.orders, self.texts = ocr, found, [], {}
        self._saved = {}

    def __enter__(self):
        if not self.path:
            return self
        try:
            self.path.parent.mkdir(exist_ok=True)
            for old in self.path.parent.glob("*.json"):       # previews of earlier pages
                if old != self.path:
                    old.unlink(missing_ok=True)
            backend = self.ocr.backend
            self._saved["transcribe"] = (backend, backend.transcribe)
            backend.transcribe = self._transcribe
            import idp_recognizer
            self._saved["build"] = (idp_recognizer, idp_recognizer.build_requests)
            idp_recognizer.build_requests = self._build
            self._write()
        except Exception:
            self.__exit__()
        return self

    def __exit__(self, *exc):
        if "transcribe" in self._saved:
            backend, fn = self._saved.pop("transcribe")
            del backend.transcribe                        # back to the class's own method
            if backend.transcribe != fn:
                backend.transcribe = fn
        if "build" in self._saved:
            mod, fn = self._saved.pop("build")
            mod.build_requests = fn
        return False

    def _build(self, *a, **k):
        requests, orders = self._saved["build"][1](*a, **k)
        self.orders = list(orders)
        return requests, orders

    def _transcribe(self, requests):
        fn = self._saved["transcribe"][1]
        step = max(1, int(getattr(self.ocr.backend, "batch_size", 1) or 1))
        out = []
        for i in range(0, len(requests), step):
            got = fn(requests[i:i + step])
            for j, t in enumerate(got):
                if i + j < len(self.orders):
                    self.texts[self.orders[i + j]] = t
            out.extend(got)
            self._write()
        return out

    def _write(self):
        try:
            blocks = [{"order": b.order, "label": b.label, "rect": [round(v, 1) for v in b.bbox_xyxy],
                       "text": self.texts.get(b.order)}
                      for b in getattr(self.found, "blocks", [])]
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"width": getattr(self.found, "width", 0),
                                       "height": getattr(self.found, "height", 0),
                                       "reading": [o for o in self.orders if o not in self.texts],
                                       "blocks": blocks}, ensure_ascii=False), encoding="utf-8")
            for _ in range(5):              # Windows refuses while the app is reading the old file
                try:
                    os.replace(tmp, self.path)
                    break
                except PermissionError:
                    time.sleep(0.05)
        except Exception:
            pass


def _fix_decoder(tokenizer) -> None:
    """Current transformers loads IndicBlockOCR's tokenizer with a byte-level (GPT-2 style)
    decoder, but its vocabulary is SentencePiece-style: '▁' for spaces and <0xNN> byte tokens.
    Telugu decodes fine either way, but every Latin-1 character the model writes (©, °, ½, é...)
    came out as a stray byte, i.e. '�'. Install the SentencePiece decoder the vocabulary needs."""
    if getattr(tokenizer, "_punarnava_fixed", False):
        return
    from tokenizers import decoders
    tokenizer.backend_tokenizer.decoder = decoders.Sequence(
        [decoders.Replace("▁", " "), decoders.ByteFallback(), decoders.Fuse()])
    tokenizer._punarnava_fixed = True


class _OriginalParser:
    """The official pipeline with the official weights (transformers, fp32 on CPU)."""
    backend = "original (official weights)"

    def __init__(self, snap):
        _add_path(snap)
        from indic_ocr import IndicOCR
        dev = _device()
        self._p = IndicOCR.from_pretrained(snap, device=dev, table_format="markdown")
        if dev == "cpu":    # CPUs without native bf16 (most laptops) run fp32 faster, and exactly
            self._p._rec_cfg = self._p._rec_cfg.merged(dtype="float32")
        # PUNARNAVA_OCR_BATCH=1 reads one block at a time, so the app can show each paragraph as
        # it is read. Same text on the real test page (CER 0.06% both ways) but ~25% slower.
        bs = os.environ.get("PUNARNAVA_OCR_BATCH", "")
        if bs.isdigit() and int(bs) > 0:
            self._p.recognizer.backend.batch_size = int(bs)
        # The 8-bit model drafts each block and the original checks the draft in a few passes
        # instead of writing token by token (punarnava/speculate.py): same text, measured
        # identical on 79 of 79 blocks (6 test pages), 10-17% faster. PUNARNAVA_OCR_SPECULATE=0
        # turns it off; it is off anyway when the 8-bit bundle is not installed.
        self._server = None
        self._complete = None
        self._spec = None
        self._stuck = set()
        self.stats = {"proposed": 0, "accepted": 0, "blocks": 0, "draft_s": 0.0, "check_s": 0.0}
        if os.environ.get("PUNARNAVA_OCR_SPECULATE", "1") != "0" and is_installed():
            self._speculate()

    def _speculate(self):
        d = bundle_dir()
        threads = int(os.environ.get("PUNARNAVA_THREADS", 0)) or max(1, (os.cpu_count() or 2) // 2)
        self._server = _LlamaServer(d, threads)
        complete = self._complete = _server_complete(self._server)
        rec = self._p.recognizer.backend
        from . import speculate
        stats = self.stats
        self.backend = "original (official weights), 8-bit drafts"

        # transformers' converted tokenizer mis-encodes this vocabulary (it only decodes it, with
        # _fix_decoder); the tokenizer.json itself encodes Telugu the way the model writes it
        from tokenizers import Tokenizer
        raw = Tokenizer.from_file(str(Path(rec.ckpt) / "tokenizer.json"))

        from concurrent.futures import ThreadPoolExecutor
        pool = ThreadPoolExecutor(1)       # llama-server drafts the next blocks while torch checks
        ahead = os.environ.get("PUNARNAVA_DRAFT_AHEAD", "1") == "1"
        use_tokens = os.environ.get("PUNARNAVA_DRAFT_TOKENS", "1") == "1"
        chunk = int(os.environ.get("PUNARNAVA_DRAFT_CHUNK", "16"))

        def transcribe(requests):
            out = []
            if ahead:
                futures = [pool.submit(complete, r.prompt, r.image, rec.config.max_tokens, True) for r in requests]
            for i, r in enumerate(requests):
                t0 = time.time()
                draft, toks = futures[i].result() if ahead else complete(r.prompt, r.image, rec.config.max_tokens, True)
                t1 = time.time()
                # the 8-bit model's own tokens (same vocabulary) match the original's far more often
                # than the draft text encoded again
                if not (toks and use_tokens and raw.decode(toks, skip_special_tokens=True).strip() == draft):
                    toks = raw.encode(draft, add_special_tokens=False).ids
                ids = [t for t in toks if t != rec.eos_token_id] + [rec.eos_token_id]
                inputs = rec.processor(text=[rec._prompt(r.prompt)], images=[r.image], padding=True,
                                       return_tensors="pt").to(rec.model.device)
                n = inputs["input_ids"].shape[-1]
                # The original never needs much more than the 8-bit reading of the same block. When
                # it gets stuck repeating itself (seen on 6 of 317 pages of one book) this stops it
                # at 1.5x the draft instead of running at fp32 to the 2048-token limit (~20 min);
                # the loop guard then has the block read again.
                cap = rec.config.max_tokens
                if not loops.is_loop(draft):
                    cap = min(cap, int(len(ids) * 1.5) + 64)
                seq, st = speculate.generate_with_draft(rec.model, inputs, ids, cap,
                                                        rec.eos_token_id, rec.pad_token_id, chunk=chunk)
                gen = seq[:, n:]
                text = rec.processor.batch_decode(gen, skip_special_tokens=True)[0].strip()
                if cap < rec.config.max_tokens and gen.shape[-1] >= cap and int(gen[0, -1]) != rec.eos_token_id:
                    # stopped by the cap, i.e. stuck: the loop guard reads it again (tighter crop).
                    # Not the 8-bit draft: on these blocks it makes words up from line slivers.
                    self._stuck.add(text)
                    stats["capped"] = stats.get("capped", 0) + 1
                out.append(text)
                stats["proposed"] += st["proposed"]
                stats["accepted"] += st["accepted"]
                stats["blocks"] += 1
                stats["draft_s"] += t1 - t0
                stats["check_s"] += time.time() - t1
            return out
        rec.transcribe = transcribe
        self._spec = transcribe

    def _retry(self, r):
        """A looping block read again from a tighter crop: by the original checking an 8-bit draft
        (as every block is read), else the 8-bit model with the DRY sampler, else the original
        alone with a ban on repeating any 12-token sequence."""
        rec = self._p.recognizer.backend
        r = _again(r)
        if self._spec:
            return self._spec([r])[0]
        if is_installed():
            if not self._server:
                threads = int(os.environ.get("PUNARNAVA_THREADS", 0)) or max(1, (os.cpu_count() or 2) // 2)
                self._server = _LlamaServer(bundle_dir(), threads)
            if not self._complete:
                self._complete = _server_complete(self._server)
            return self._complete(r.prompt, r.image, rec.config.max_tokens, extra=RETRY_PARAMS)
        inputs = rec.processor(text=[rec._prompt(r.prompt)], images=[r.image], padding=True,
                               return_tensors="pt").to(rec.model.device)
        n = inputs["input_ids"].shape[-1]
        with rec._torch.inference_mode():
            out = rec.model.generate(**inputs, max_new_tokens=rec.config.max_tokens, do_sample=False,
                                     no_repeat_ngram_size=12, eos_token_id=rec.eos_token_id,
                                     pad_token_id=rec.pad_token_id)
        return rec.processor.batch_decode(out[:, n:], skip_special_tokens=True)[0].strip()

    def parse(self, image_path: str) -> dict:
        _fix_decoder(self._p.recognizer.backend.processor.tokenizer)
        self._stuck.clear()
        page = _detect_and_read(self._p.layout, self._p.recognizer, image_path, self._retry, self._stuck)
        # With current transformers, decoding this tokenizer leaves SentencePiece's word marker
        # (U+2581) in place of spaces. Telugu text never contains it, so map it back.
        for b in page.get("blocks", []):
            if b.get("text"):
                b["text"] = b["text"].replace("▁", " ")
        page["markdown"] = page.get("markdown", "").replace("▁", " ")
        return page

    def close(self):
        if self._server:
            self._server.close()
            self._server = None


def _server_complete(server):
    """A function (prompt, PIL image, max tokens) -> text, reading one block with llama-server."""
    from transformers import AutoProcessor
    processor = AutoProcessor.from_pretrained(str(bundle_dir() / "code" / "processor"))
    with urllib.request.urlopen(server.url + "/props", timeout=60) as r:
        marker = json.load(r)["media_marker"]

    def complete(text, image, max_tokens, tokens=False, extra=None):
        prompt = processor.apply_chat_template(
            [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": text}]}],
            add_generation_prompt=True, tokenize=False)
        tag = "<|vision_start|><|image_pad|><|vision_end|>"
        if prompt.count(tag) != 1:
            raise ValueError("Expected exactly one image in the chat template")
        buf = BytesIO()
        image.save(buf, format="PNG")
        data = {"prompt": {"prompt_string": prompt.replace(tag, marker, 1),
                           "multimodal_data": [base64.b64encode(buf.getvalue()).decode("ascii")]},
                "temperature": 0, "repeat_penalty": 1, "n_predict": max_tokens, "cache_prompt": False,
                "return_tokens": bool(tokens), **(extra or {})}
        req = urllib.request.Request(server.url + "/completion", json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as r:
            res = json.load(r)
        return (res["content"].strip(), res.get("tokens") or []) if tokens else res["content"].strip()
    return complete


class _LlamaServer:
    def __init__(self, d: Path, threads: int, model: Path | None = None, mmproj: Path | None = None,
                 extra: list | None = None, log_name: str = "llama-server.log"):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.log = open(d / log_name, "w", encoding="utf-8", errors="replace")
        if extra is None:          # IndicBlockOCR settings
            extra = ["--ctx-size", "8192", "--image-min-tokens", "64", "--image-max-tokens", "2025"]
        self.proc = subprocess.Popen(
            [_llama_server(), "-m", str(model or d / RECOGNIZER), "--mmproj", str(mmproj or d / MMPROJ),
             "--host", "127.0.0.1", "--port", str(self.port), "--parallel", "1", "-t", str(threads), *extra],
            stdout=self.log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        atexit.register(self.close)
        deadline = time.time() + 300
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited ({self.proc.returncode}); see {d / log_name}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                pass
            if time.time() > deadline:
                self.close()
                raise RuntimeError(f"llama-server did not start; see {d / log_name}")
            time.sleep(0.5)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.log.close()


class GGUFParser:
    backend = "8-bit GGUF"

    def __init__(self, d: Path, threads: int = 0):
        _add_path(d / "code")
        import gguf
        import numpy as np
        import torch
        from transformers import AutoProcessor, PPDocLayoutV3Config
        from idp_layout import IndicDocLayoutBackend
        from idp_model_ppdoc import PPDocLayoutV3Trainable
        from idp_offline import IndicBlockOCR, IndicDocLayout
        from idp_types import CropConfig, DedupConfig, LayoutConfig, RecognizerConfig, TableFormat

        threads = threads or int(os.environ.get("PUNARNAVA_THREADS", 0)) or max(1, (os.cpu_count() or 2) // 2)
        torch.set_num_threads(threads)
        device = _device()

        class GGUFLayout(IndicDocLayoutBackend):
            def __init__(self, path):
                self.config = LayoutConfig(device=device)
                self.dedup = DedupConfig()
                reader = gguf.GGUFReader(str(path))
                config = json.loads(str(reader.fields["indic_doclayout.hf_config"].contents()))
                shapes = json.loads(str(reader.fields["indic_doclayout.tensor_shapes"].contents()))
                state = {}
                for t in reader.tensors:
                    data = (gguf.quants.dequantize(t.data, t.tensor_type)
                            if t.tensor_type == gguf.GGMLQuantizationType.Q8_0 else np.array(t.data))
                    state[t.name] = torch.from_numpy(data.reshape(shapes[t.name]))
                self.model, info = PPDocLayoutV3Trainable.from_pretrained(
                    None, config=PPDocLayoutV3Config.from_dict(config), state_dict=state,
                    output_loading_info=True)
                for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs"):
                    if info.get(k):
                        raise RuntimeError(f"IndicDocLayout {k}: {info[k]}")
                self.model.requires_grad_(False).eval().to(device)

        server = _LlamaServer(d, threads)
        processor = AutoProcessor.from_pretrained(str(d / "code" / "processor"))
        with urllib.request.urlopen(server.url + "/props", timeout=60) as r:
            marker = json.load(r)["media_marker"]
        rec_cfg = RecognizerConfig(table_format=TableFormat("markdown"))

        class ServerRecognizer:
            def _complete(self, item, extra=None):
                prompt = processor.apply_chat_template(
                    [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": item.prompt}]}],
                    add_generation_prompt=True, tokenize=False)
                tag = "<|vision_start|><|image_pad|><|vision_end|>"
                if prompt.count(tag) != 1:
                    raise ValueError("Expected exactly one image in the chat template")
                buf = BytesIO()
                item.image.save(buf, format="PNG")
                data = {"prompt": {"prompt_string": prompt.replace(tag, marker, 1),
                                   "multimodal_data": [base64.b64encode(buf.getvalue()).decode("ascii")]},
                        "temperature": 0, "repeat_penalty": 1, "n_predict": rec_cfg.max_tokens,
                        "cache_prompt": False, **(extra or {})}
                req = urllib.request.Request(server.url + "/completion", json.dumps(data).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=900) as r:
                    return json.load(r)["content"].strip()

            def transcribe(self, requests):
                return [self._complete(it) for it in requests]

            def close(self):
                pass

        self._server = server
        rec = ServerRecognizer()
        self._retry = lambda item: rec._complete(_again(item), RETRY_PARAMS)
        self._layout = IndicDocLayout(backend=GGUFLayout(d / LAYOUT))
        self._ocr = IndicBlockOCR(backend=rec, config=rec_cfg,
                                  dedup=DedupConfig(), crop=CropConfig())

    def parse(self, image_path: str) -> dict:
        return _detect_and_read(self._layout, self._ocr, image_path, self._retry)

    def close(self):
        self._server.close()
