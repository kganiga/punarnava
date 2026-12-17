import json

import numpy as np
from PIL import Image, ImageDraw

from punarnava import edgelines, flagging

# a page of five text lines (bars of ink), 30 px tall, 50 px apart
LINES = [50, 100, 150, 200, 250]
REAL = ["ఎర్రచందనపు చెట్టు నరికి వుంది. కొమ్మలన్నిట్నీ వేరుచేసి",
        "వదిలేశారు. చెక్క పేళ్లు ఆ ప్రాంతమంతా చెల్లాచెదరుగా పడివున్నాయి.",
        "నిన్న మొన్న జరిగిన పనే అది. పేళ్లు ఇంకా పచ్చిగానే వున్నాయి.",
        "మరికొంత దూరంలో ఇంకో చెట్టు.",
        "జాగ్రత్తగా గమనించి చూస్తే అక్కడక్కడా ఇంకా కొన్ని నరికిన చెట్లు..."]


def _page(path):
    im = Image.new("L", (800, 340), 255)
    d = ImageDraw.Draw(im)
    for y in LINES:
        d.rectangle((50, y, 750, y + 30), fill=0)
    im.save(path)
    return path


def _blocks(a_text):
    # paragraph A holds lines 1-3, but its box runs 15 px into line 4 (paragraph B's first)
    return [{"order": 0, "type": "Text", "bbox_xyxy": [40, 45, 760, 215], "text": a_text},
            {"order": 1, "type": "Text", "bbox_xyxy": [40, 195, 760, 285], "text": "\n".join(REAL[3:])}]


def test_a_line_made_up_from_half_the_next_paragraphs_line_is_removed(tmp_path):
    img = _page(tmp_path / "p.png")
    blocks = _blocks("\n".join(REAL[:3] + ["కొన్న దూరంలో ఇంకో చెట్టు"]))
    found = edgelines.remove(blocks, img)
    assert [(f["block"], f["side"], f["sure"]) for f in found] == [(0, "last", True)]
    assert blocks[0]["text"] == "\n".join(REAL[:3])
    assert blocks[1]["text"] == "\n".join(REAL[3:])            # the neighbour keeps its own line
    assert edgelines.entries(5, found) == [{"page": 5, "action": "made_up_line", "text": REAL[2][-40:],
                                            "at": "end", "removed": "కొన్న దూరంలో ఇంకో చెట్టు"}]


def test_text_with_as_many_lines_as_the_scan_is_left_alone(tmp_path):
    img = _page(tmp_path / "p.png")
    blocks = _blocks("\n".join(REAL[:3]))
    assert edgelines.remove(blocks, img) == []
    assert blocks[0]["text"] == "\n".join(REAL[:3])


def test_an_extra_line_that_copies_nothing_is_only_flagged(tmp_path):
    img = _page(tmp_path / "p.png")
    blocks = _blocks("\n".join(REAL[:3] + ["విశేషం... (అని తెలుగులో చెప్పగలుగుచున్నది)"]))
    found = edgelines.remove(blocks, img)
    assert [(f["side"], f["sure"]) for f in found] == [("last", False)]
    assert blocks[0]["text"].endswith("చెప్పగలుగుచున్నది)")       # kept: Review decides


def test_review_flags_point_at_the_place():
    paras = [["ఎర్రచందనపు చెట్టు నరికి వుంది. నిన్న మొన్న జరిగిన పనే అది. పేళ్లు ఇంకా పచ్చిగానే వున్నాయి.",
              "విశేషం... (అని తెలుగులో)"]]
    got = flagging.edge_flags(paras, [
        {"page": 1, "action": "made_up_line", "text": "పేళ్లు ఇంకా\nపచ్చిగానే వున్నాయి.", "at": "end"},
        {"page": 1, "action": "extra_line", "text": "విశేషం... (అని తెలుగులో)"}])
    assert [(f.para, f.word, f.reason, f.priority) for f in got] == [
        (0, "వున్నాయి.", "made_up_line", "high"), (1, "విశేషం... (అని తెలుగులో)", "extra_line", "high")]


def test_book_fix_removes_the_line_and_keeps_review_decisions(tmp_path):
    from punarnava.app import api as A
    d = tmp_path / "book"
    for sub in ("json", "images", "text", "clean"):
        (d / sub).mkdir(parents=True)
    _page(d / "images" / "p0001.png")
    fake = "కొన్న దూరంలో ఇంకో చెట్టు"
    blocks = _blocks("\n".join(REAL[:3] + [fake]))
    (d / "json" / "p0001.json").write_text(json.dumps({"image": "p0001.png", "blocks": blocks}, ensure_ascii=False),
                                         encoding="utf-8")
    # auto-clean joined A's lines into one paragraph and kept B's
    para = " ".join(REAL[:3] + [fake]) + " " + REAL[3]
    (d / "clean" / "p0001.md").write_text(para + "\n\n" + REAL[4] + "\n", encoding="utf-8")
    after = para.index(REAL[3])
    flags = {"summary": {}, "flags": [
        {"id": f"p1-0-{after}", "priority": "low", "page": 1, "para": 0, "start": after, "end": after + 8,
         "word": REAL[3][:8], "reason": "unknown_rare", "suggestions": [], "context": ""},
        {"id": f"p1-0-{para.index(fake)}", "priority": "low", "page": 1, "para": 0, "start": para.index(fake),
         "end": para.index(fake) + 5, "word": fake[:5], "reason": "unknown_rare", "suggestions": [], "context": ""}]}
    (d / "flags.json").write_text(json.dumps(flags, ensure_ascii=False), encoding="utf-8")
    (d / "review.json").write_text(json.dumps({f"p1-0-{after}": {"action": "keep"},
                                               f"p1-0-{para.index(fake)}": {"action": "keep"}}), encoding="utf-8")

    class Fake:
        _clean_pages = A.Api._clean_pages
        _write_clean = A.Api._write_clean

    got = A._fix_edge_lines(Fake(), d)
    assert got == {"removed": 1, "doubtful": 0, "pages": [1]}
    text = (d / "clean" / "p0001.md").read_text(encoding="utf-8")
    assert fake not in text and REAL[2] + " " + REAL[3] in text
    new_flags = json.loads((d / "flags.json").read_text(encoding="utf-8"))["flags"]
    review = json.loads((d / "review.json").read_text(encoding="utf-8"))
    moved = text.split("\n\n")[0].index(REAL[3])
    assert review == {f"p1-0-{moved}": {"action": "keep"}}           # moved with its word; the other went
    assert {f["reason"] for f in new_flags} == {"unknown_rare", "made_up_line"}
    page = json.loads((d / "json" / "p0001.json").read_text(encoding="utf-8"))
    assert page["edge_checked"] and page["blocks"][0]["text"] == "\n".join(REAL[:3])
    assert A._fix_edge_lines(Fake(), d)["pages"] == []                # once per page
