"""Reels stopped before cutting get the show's format and exact cut times by themselves (Shashank, 2026-12-10: "go with A")."""
from app import reel_prep
from app.engine import packages


def _eid(outcome):
    return {"reels": [{"reel_id": "REL_1", "object_version": 1, "cut_ids": ["CUT_1"]}],
            "qc_records": [{"object_id": "REL_1", "qc_type": "EVALUATION_SUMMARY", "evaluation_stage": "PRE_PRODUCTION",
                            "object_version": 1, "qc_outcome": outcome, "issues": ["CRITICAL: aspect ratio undefined"]}]}


def test_a_reel_stopped_before_cutting_is_picked_up():
    assert [r["reel_id"] for r, _ in reel_prep.pending(_eid("HUMAN_REVIEW_REQUIRED"))] == ["REL_1"]
    assert [r["reel_id"] for r, _ in reel_prep.pending(_eid("REVISION_REQUIRED"))] == ["REL_1"]
    assert reel_prep.pending(_eid("PASS")) == []


def test_the_request_carries_format_a_and_the_word_times(monkeypatch):
    t = reel_prep.request_text(["CRITICAL: aspect ratio undefined"])
    assert "9:16" in t and "1080x1920" in t and "blurred" in t and "white bold" in t
    assert "word_times" in t and "aspect ratio undefined" in t and len(t) <= 1500


def test_the_check_before_cutting_asks_for_its_own_checks():
    assert packages.QC_PRE_PRODUCTION == ["TIMESTAMP_INTEGRITY", "PRODUCTION_FEASIBILITY", "APPROVAL_VALIDITY"]
