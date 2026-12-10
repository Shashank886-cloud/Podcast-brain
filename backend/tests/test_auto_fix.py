"""Claude's work goes in by itself: anything that stops a merge goes back to Claude to fix (Shashank, 2026-12-10:
'please find a permanent solution'). One test per way a merge has failed on Dean."""
import pytest

from app import actions
from app.engine import auto, merge, runner


@pytest.fixture
def harness(monkeypatch):
    asked, logs = [], []
    monkeypatch.setattr(auto.cfg, "load", lambda: {"auto_run": {"MERGE": True}})
    monkeypatch.setattr(auto.actions, "convention_of", lambda ep: "v")
    monkeypatch.setattr(auto, "score_gaps", lambda ep, rid: [])
    monkeypatch.setattr(auto, "_log", lambda ep, text, **k: logs.append((text, k.get("waiting"))))
    monkeypatch.setattr(runner, "ask_to_fix", lambda rid, probs: asked.append(probs))
    monkeypatch.setattr(merge, "info", lambda ep, rid: {"conflicts": [], "unknown": {}, "requests": []})
    return asked, logs


RUN = {"run_id": "R1", "task_id": "TSK_1"}


def test_a_part_the_console_cant_place_goes_back_to_claude(harness, monkeypatch):
    asked, logs = harness
    monkeypatch.setattr(merge, "info", lambda ep, rid: {"conflicts": [], "unknown": {"gate_results": 6}, "requests": []})
    assert auto._auto_merge("EP_X", dict(RUN)) is False
    assert "gate_results" in asked[0][0] and not any(w for _, w in logs)


def test_two_replies_that_disagree_go_back_to_claude(harness, monkeypatch):
    asked, _ = harness
    monkeypatch.setattr(merge, "info", lambda ep, rid: {"conflicts": ["SPK_1: reply_02 differs from reply_01"], "unknown": {}, "requests": []})
    auto._auto_merge("EP_X", dict(RUN))
    assert "SPK_1" in asked[0][0]


def test_a_proposal_check_failure_goes_back_to_claude(harness, monkeypatch):
    asked, _ = harness

    def refuse(*a):
        raise actions.ActionError("The proposal check found problems (rules 22, 28 or 44), so it can't be merged.\n"
                                  "- rule 22: FAIL; CLM_1: proposal writes derived field is_high_impact\n- rule 28: PASS")
    monkeypatch.setattr(actions, "preview", refuse)
    auto._auto_merge("EP_X", dict(RUN))
    assert any("is_high_impact" in p for p in asked[0]) and not any("rule 28" in p for p in asked[0])


def test_a_rule_error_without_a_path_goes_back_to_claude(harness, monkeypatch):
    asked, _ = harness  # the KeyError 'path' crash on Dean's first reel
    monkeypatch.setattr(actions, "preview", lambda *a: {"can_confirm": False, "validation": {"new_problems": [
        {"layer": "errors", "rule": 17, "object": "REL_1", "message": "lacks a SENSITIVE_CONTENT approval"},
        {"layer": "base_errors", "path": "reels/0", "message": "'qc_outcome' is a required property", "schema_path": "x"}]}})
    auto._auto_merge("EP_X", dict(RUN))
    assert len(asked[0]) == 2 and "REL_1 (rule 17)" in asked[0][0]


def test_after_two_fixes_it_waits_for_the_editor(harness, monkeypatch):
    asked, logs = harness
    monkeypatch.setattr(merge, "info", lambda ep, rid: {"conflicts": [], "unknown": {"odd": 1}, "requests": []})
    auto._auto_merge("EP_X", dict(RUN, fixes=runner.MAX_FIXES))
    assert asked == [] and logs[-1][1]


def test_stray_parts_of_replies_before_the_fix_are_left_behind(tmp_path, monkeypatch):
    import json
    (tmp_path / "IN").mkdir()
    (tmp_path / "IN" / "reply_01_output.json").write_text(json.dumps({"odd_part": [1, 2]}))
    (tmp_path / "IN" / "reply_02_output.json").write_text(json.dumps({}))
    monkeypatch.setattr(merge, "_toolkit", lambda: type("T", (), {"PROPOSAL_KEYS": ()}))
    r = {"task_id": "TSK_1", "out_dir": str(tmp_path / "OUT")}
    assert merge.combine(r)["unknown"] == {"odd_part": 2}
    assert merge.combine(dict(r, fix_from_reply=2))["unknown"] == {}
