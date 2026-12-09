"""The live preview watches the recognizer without changing what it reads or returns."""
import json

import pytest

from punarnava import indicocr

try:
    indicocr._add_path(indicocr._original_snapshot())
    import idp_recognizer
    from idp_offline import IndicBlockOCR
    from idp_types import Block, CropConfig, DedupConfig, PageResult, RecognizerConfig, TableFormat
except Exception:  # IndicOCR code not installed here
    pytest.skip("IndicOCR pipeline code not available", allow_module_level=True)


class FakeBackend:
    """Records the batches it is given; 'reads' each crop as its size."""
    def __init__(self, batch_size=None):
        if batch_size:
            self.batch_size = batch_size
        self.calls = []

    def transcribe(self, requests):
        self.calls.append(len(requests))
        return [f"text-{r.image.size[0]}x{r.image.size[1]}" for r in requests]

    def close(self):
        pass


def _page(tmp_path):
    from PIL import Image
    book = tmp_path / "book"
    (book / "images").mkdir(parents=True)
    img = book / "images" / "p0003.png"
    Image.new("L", (800, 1200), 255).save(img)
    blocks = [Block(order=i, label="Paragraph", type="Text",
                    bbox_xyxy=[50, 50 + 100 * i, 750 + i, 130 + 100 * i], conf=0.9) for i in range(11)]
    return book, img, PageResult(image=str(img), width=800, height=1200, blocks=blocks)


def _ocr(backend):
    return IndicBlockOCR(backend=backend, config=RecognizerConfig(table_format=TableFormat("markdown")),
                         dedup=DedupConfig(), crop=CropConfig())


class FakeLayout:
    def __init__(self, page):
        self.page = page

    def detect(self, _):
        return self.page


@pytest.mark.parametrize("batch_size", [None, 1, 8])
def test_preview_keeps_output_and_batches(tmp_path, batch_size):
    book, img, page = _page(tmp_path)
    plain_backend = FakeBackend(batch_size)
    plain = _ocr(plain_backend).run(str(img), page)

    seen = []
    backend = FakeBackend(batch_size)
    orig = backend.transcribe

    def spy(requests):
        out = orig(requests)
        f = book / "live" / "p0003.json"
        seen.append(sum(b["text"] is not None for b in json.loads(f.read_text(encoding="utf-8"))["blocks"]))
        return out
    backend.transcribe = spy
    rec = indicocr._detect_and_read(FakeLayout(page), _ocr(backend), str(img))

    assert [b["text"] for b in rec["blocks"]] == [b.text for b in plain.blocks]   # same text
    step = batch_size or 1
    assert backend.calls == [min(step, 11 - i) for i in range(0, 11, step)]       # same batches as HF's own loop
    assert seen == list(range(0, 11, step))                                         # file grows batch by batch
    live = json.loads((book / "live" / "p0003.json").read_text(encoding="utf-8"))
    assert all(b["text"] for b in live["blocks"]) and live["reading"] == []
    # everything put back
    assert "transcribe" not in vars(backend) or backend.transcribe is spy
    assert idp_recognizer.build_requests.__name__ == "build_requests"


def test_preview_skipped_outside_a_book(tmp_path):
    from PIL import Image
    img = tmp_path / "loose.png"
    Image.new("L", (400, 400), 255).save(img)
    page = PageResult(image=str(img), width=400, height=400,
                      blocks=[Block(order=0, label="Paragraph", type="Text", bbox_xyxy=[10, 10, 300, 60], conf=1)])
    rec = indicocr._detect_and_read(FakeLayout(page), _ocr(FakeBackend()), str(img))
    assert rec["blocks"][0]["text"].startswith("text-")
    assert not (tmp_path / "live").exists()
