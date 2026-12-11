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


def test_a_compilation_waits_for_its_format_then_gets_the_same_prep(monkeypatch):
    from app import reel_prep
    from app.engine import settings as cfg
    eid = {"compilations": [{"compilation_id": "CMP_1", "object_version": 3}], "qc_records": [
        {"object_id": "CMP_1", "qc_type": "EVALUATION_SUMMARY", "evaluation_stage": "PRE_PRODUCTION", "object_version": 3,
         "qc_outcome": "REVISION_REQUIRED", "issues": ["aspect ratio undefined"]}]}
    base = cfg.load()
    monkeypatch.setattr(cfg, "load", lambda: {**base, "compilation_format": None})
    assert reel_prep.pending(eid) == []
    fmt = {**base["reel_format"], "aspect_ratio": "16:9", "resolution": "1920x1080"}
    monkeypatch.setattr(cfg, "load", lambda: {**base, "compilation_format": fmt})
    assert [r["compilation_id"] for r, _ in reel_prep.pending(eid)] == ["CMP_1"]
    assert "compilation format" in reel_prep.request_text(["x"], "compilations") and "16:9" in reel_prep.request_text(["x"], "compilations")


def test_a_stop_reads_in_plain_words():
    from app import todo
    assert todo.plain_words("Pre-production QC of Compilation 1 returned REVISION_REQUIRED") == \
        "The check before cutting of Compilation 1 asked for changes"


def test_new_reels_and_compilations_are_developed_in_the_shows_format():
    # Shashank, 2026-12-11: Dean is a test run; fix things permanently. Every Dean reel and the compilation were stopped
    # before cutting for having no format; new ones get it from the start.
    from app.engine import packages
    assert "Aspect ratio: 9:16" in packages._operator_config("REEL") and "1080x1920" in packages._operator_config("REEL")
    assert "Aspect ratio: 16:9" in packages._operator_config("COMPILATION")
    assert "Aspect ratio: NONE" in packages._operator_config("CAROUSEL")
