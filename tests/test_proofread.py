"""Proofreader guardrails: the model only proposes, these rules decide (no model needed)."""
import json

from punarnava import proofread
from punarnava.proofread import check_word, review_block


def test_small_fix_is_accepted_and_spacing_kept():
    ocr = "హార్వర్తోనూ, టామ్\nవచ్చాడు."
    new, log = review_block(ocr, "హార్పర్తోనూ, టామ్ వచ్చాడు.")
    assert new == "హార్పర్తోనూ, టామ్\nవచ్చాడు."                 # line break of the OCR kept
    assert log == [{"old": "హార్వర్తోనూ,", "new": "హార్పర్తోనూ,", "status": "accepted", "reason": ""}]


def test_old_letters_are_never_modernised():
    assert check_word("ఱంపము", "రంపము") == "changes ఱ"
    assert check_word("వాఁడు", "వాడు") == "changes ఁ"
    assert check_word("వాఁడు", "వాండు") == "changes ఁ"
    new, log = review_block("వాఁడు ఱాయి తెచ్చెను", "వాడు రాయి తెచ్చెను")
    assert new == "వాఁడు ఱాయి తెచ్చెను"
    assert [e["status"] for e in log] == ["rejected", "rejected"]


def test_big_word_change_is_rejected():
    assert check_word("పుస్తకము", "పుస్తకం") == "modernises ము to ం"
    assert check_word("పుసతకము", "పుస్తకము") == ""             # 2 code points: allowed
    assert "characters changed" in check_word("రాజ్యమునకు", "రాజ్యానికి")


def test_no_added_dropped_or_split_words():
    new, log = review_block("అతను ఇంటికి వెళ్ళాడు", "అతను తన ఇంటికి వెళ్ళాడు")
    assert new == "అతను ఇంటికి వెళ్ళాడు" and log[0]["reason"] == "adds words"
    new, log = review_block("అతను ఇంటికి వెళ్ళాడు", "అతను వెళ్ళాడు")
    assert new == "అతను ఇంటికి వెళ్ళాడు" and log[0]["reason"] == "drops words"
    new, log = review_block("హోటల్ లో ఉన్నాడు", "హోటల్లో ఉన్నాడు")
    assert new == "హోటల్ లో ఉన్నాడు" and log[0]["status"] == "rejected"


def test_rewrite_of_whole_block_is_rejected():
    ocr = "ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు"
    new, log = review_block(ocr, "ఒకటీ రెండూ మూడూ నాలుగూ ఐదూ ఆరూ")
    assert new == ocr and all(e["status"] == "rejected" for e in log)


def test_latin_letters_are_not_introduced():
    assert check_word("టామ్", "Tom") != ""


def test_empty_or_unchanged_answer():
    assert review_block("టామ్ వచ్చాడు.", "")[0] == "టామ్ వచ్చాడు."
    assert review_block("టామ్ వచ్చాడు.", "టామ్ వచ్చాడు.") == ("టామ్ వచ్చాడు.", [])


class FakeModel(proofread.Proofreader):
    def __init__(self, answers):
        self.answers = answers

    def propose(self, image_png, text):
        return self.answers[text]


def test_proofread_page_logs_and_keeps_ocr_text(tmp_path):
    import cv2
    import numpy as np
    img = tmp_path / "p.png"
    cv2.imwrite(str(img), np.full((200, 300, 3), 255, np.uint8))
    page = {"blocks": [
        {"order": 0, "label": "Paragraph", "bbox_xyxy": [0, 0, 300, 100], "text": "హార్వర్ వాఁడు"},
        {"order": 1, "label": "Page-number", "bbox_xyxy": [0, 150, 30, 190], "text": "5"},
    ]}
    log = FakeModel({"హార్వర్ వాఁడు": "హార్పర్ వాడు"}).proofread_page(page, str(img))
    assert page["blocks"][0]["text"] == "హార్పర్ వాఁడు"
    assert page["blocks"][0]["ocr_text"] == "హార్వర్ వాఁడు"
    assert [(e["old"], e["status"]) for e in log] == [("హార్వర్", "accepted"), ("వాఁడు", "rejected")]
    proofread.write_log(tmp_path, "p0001", log, 3.2)
    saved = json.loads((tmp_path / "proofread" / "p0001.json").read_text(encoding="utf-8"))
    assert saved["seconds"] == 3.2 and len(saved["changes"]) == 2


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("PUNARNAVA_PROOFREAD", raising=False)
    assert proofread.enabled() is False


def test_pair_answers():
    from punarnava.proofread import parse_pairs, review_answer
    assert parse_pairs("NONE") == []
    assert parse_pairs("1. హార్వర్తోనూ, -> హార్పర్తోనూ,") == [("హార్వర్తోనూ,", "హార్పర్తోనూ,")]
    assert parse_pairs("The OCR is fine.\nhere") is None          # not pairs: full-text path
    ocr = "క్లాసుమేటు జో హార్వర్తోనూ, హక్తోనూ\nకలిసి ఓ ద్వీపానికి పారిపోతాడు. కానీ రెండు రోజులకే వాఁడు"
    new, log = review_answer(ocr, "హార్వర్తోనూ -> హార్పర్తోనూ\nవాఁడు -> వాడు\nవీడు -> వాడు")
    assert new == ocr.replace("హార్వర్", "హార్పర్")                 # line break kept
    assert [(e["old"], e["status"], e["reason"]) for e in log] == [
        ("హార్వర్తోనూ", "accepted", ""), ("వాఁడు", "rejected", "changes ఁ"),
        ("వీడు", "rejected", "not in the OCR text")]
    new, log = review_answer(ocr, "కలిసి -> కలసి\nరెండు -> రెండూ\nకానీ -> కాని\nఓ -> ఒ")
    assert new == ocr and all("changed 4 words" in e["reason"] for e in log)
    new, log = review_answer("ఆ ఆట ఆ ఆట", "ఆట -> అట")
    assert new == "ఆ ఆట ఆ ఆట" and "appears 2 times" in log[0]["reason"]
