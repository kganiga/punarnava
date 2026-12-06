"""IndicOCR on CPU: the official pipeline code with GGUF models served by llama.cpp.

Built with IndicOCR from Bodhan AI / AI4Bharat (Indic Open Model License v1.0).

Two backends, picked by load() / PUNARNAVA_OCR_BACKEND:
  1. "original" (default when downloaded): the official bodhan-ai/indic-ocr weights (PyTorch, fp32
     on CPU), from the local Hugging Face cache or PUNARNAVA_INDICOCR_ORIGINAL. Most accurate;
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


def _original_snapshot():
    p = os.environ.get("PUNARNAVA_INDICOCR_ORIGINAL")
    if p:
        return p
    try:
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


def _detect_and_read(layout, ocr, image_path: str) -> dict:
    """IndicOCR's two stages, then lines read twice by overlapping paragraph boxes removed."""
    from .overlap import clean
    page = ocr.run(image_path, layout.detect(image_path))
    record = {**page.as_record(), "markdown": page.markdown}
    clean(record["blocks"])
    return record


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

    def parse(self, image_path: str) -> dict:
        page = _detect_and_read(self._p.layout, self._p.recognizer, image_path)
        # With current transformers, decoding this tokenizer leaves SentencePiece's word marker
        # (U+2581) in place of spaces. Telugu text never contains it, so map it back.
        for b in page.get("blocks", []):
            if b.get("text"):
                b["text"] = b["text"].replace("▁", " ")
        page["markdown"] = page.get("markdown", "").replace("▁", " ")
        return page

    def close(self):
        pass


class _LlamaServer:
    def __init__(self, d: Path, threads: int):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.log = open(d / "llama-server.log", "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            [_llama_server(), "-m", str(d / os.environ.get("PUNARNAVA_GGUF_MODEL", RECOGNIZER)),
             "--mmproj", str(d / os.environ.get("PUNARNAVA_GGUF_MMPROJ", MMPROJ)),
             "--host", "127.0.0.1", "--port", str(self.port), "--ctx-size", "8192", "--parallel", "1",
             "--image-min-tokens", "64", "--image-max-tokens", "2025", "-t", str(threads)],
            stdout=self.log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        atexit.register(self.close)
        deadline = time.time() + 300
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited ({self.proc.returncode}); see {d / 'llama-server.log'}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                pass
            if time.time() > deadline:
                self.close()
                raise RuntimeError(f"llama-server did not start; see {d / 'llama-server.log'}")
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
            def _complete(self, item):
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
                        "cache_prompt": False}
                req = urllib.request.Request(server.url + "/completion", json.dumps(data).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=900) as r:
                    return json.load(r)["content"].strip()

            def transcribe(self, requests):
                return [self._complete(it) for it in requests]

            def close(self):
                pass

        self._server = server
        self._layout = IndicDocLayout(backend=GGUFLayout(d / LAYOUT))
        self._ocr = IndicBlockOCR(backend=ServerRecognizer(), config=rec_cfg,
                                  dedup=DedupConfig(), crop=CropConfig())

    def parse(self, image_path: str) -> dict:
        return _detect_and_read(self._layout, self._ocr, image_path)

    def close(self):
        self._server.close()
