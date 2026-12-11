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


def test_after_the_fixes_the_step_is_done_again_and_only_then_waits(harness, monkeypatch):
    asked, logs = harness
    set_aside = []
    monkeypatch.setattr(merge, "info", lambda ep, rid: {"conflicts": [], "unknown": {"odd": 1}, "requests": []})
    monkeypatch.setattr(runner, "discard", lambda rid, why: set_aside.append(why))
    monkeypatch.setattr(runner, "runs_for", lambda ep: [])
    auto._auto_merge("EP_X", dict(RUN, fixes=runner.MAX_FIXES, step={"kind": "DEVELOP"}))
    assert asked == [] and set_aside and set_aside[0].startswith("Auto-run:") and not logs[-1][1]  # redone, not handed over
    done_once = {"status": "discarded", "step": {"kind": "DEVELOP"}, "message": "Set aside by the editor, not merged: Auto-run: x"}
    monkeypatch.setattr(runner, "runs_for", lambda ep: [done_once])
    auto._auto_merge("EP_X", dict(RUN, fixes=runner.MAX_FIXES, step={"kind": "DEVELOP"}))
    assert len(set_aside) == 1 and logs[-1][1]  # it already went wrong twice: now it's a real problem for the editor


def test_a_record_claude_corrects_in_a_fix_replaces_the_earlier_one(tmp_path, monkeypatch):
    import json  # TSK_0082: the corrected carousel was read as "two replies disagree"
    (tmp_path / "IN").mkdir()
    (tmp_path / "IN" / "reply_03_output.json").write_text(json.dumps({"carousels": [{"carousel_id": "CAR_1", "object_version": 3, "x": "a few years"}]}))
    (tmp_path / "IN" / "reply_04_output.json").write_text(json.dumps({"carousels": [{"carousel_id": "CAR_1", "object_version": 3, "x": "5 years"}]}))
    monkeypatch.setattr(merge, "_toolkit", lambda: type("T", (), {"PROPOSAL_KEYS": ("carousels",)}))
    r = {"task_id": "TSK_1", "out_dir": str(tmp_path / "OUT")}
    assert merge.combine(r)["conflicts"]
    c = merge.combine(dict(r, fix_from_reply=2))
    assert c["conflicts"] == [] and c["proposal"]["carousels"] == [{"carousel_id": "CAR_1", "object_version": 3, "x": "5 years"}]


def _tick_with(monkeypatch, run):
    logs, calls = [], []
    monkeypatch.setattr(auto.cfg, "load", lambda: {"auto_run": {"MERGE": True}})
    monkeypatch.setattr(auto, "_open_run", lambda ep: run)
    monkeypatch.setattr(auto, "_log", lambda ep, text, **k: logs.append((text, k.get("waiting"))))
    return logs, calls


def test_a_checked_video_script_is_run_by_itself(monkeypatch):
    from app.engine import production
    run = {"run_id": "R1", "task_id": "TSK_1", "status": "awaiting_execution", "production": {"problems": []}}
    logs, calls = _tick_with(monkeypatch, run)
    monkeypatch.setattr(production, "execute", lambda rid: calls.append(rid))
    auto.tick("EP_X")
    assert calls == ["R1"] and not logs[-1][1]


def test_a_video_script_the_console_wont_run_is_done_again(monkeypatch):
    run = {"run_id": "R1", "task_id": "TSK_1", "status": "awaiting_execution", "production": {"problems": ["curl"]}, "step": {}}
    logs, calls = _tick_with(monkeypatch, run)
    monkeypatch.setattr(runner, "runs_for", lambda ep: [])
    monkeypatch.setattr(runner, "discard", lambda rid, why: calls.append(why))
    auto.tick("EP_X")
    assert calls and not logs[-1][1]


def test_a_task_stopped_by_closing_the_console_carries_on_by_itself(monkeypatch):
    run = {"run_id": "R1", "task_id": "TSK_1", "status": "interrupted"}
    logs, calls = _tick_with(monkeypatch, run)
    monkeypatch.setattr(runner, "resume", lambda rid: calls.append(rid))
    auto.tick("EP_X")
    assert calls == ["R1"] and not logs[-1][1]


def test_stray_parts_of_replies_before_the_fix_are_left_behind(tmp_path, monkeypatch):
    import json
    (tmp_path / "IN").mkdir()
    (tmp_path / "IN" / "reply_01_output.json").write_text(json.dumps({"odd_part": [1, 2]}))
    (tmp_path / "IN" / "reply_02_output.json").write_text(json.dumps({}))
    monkeypatch.setattr(merge, "_toolkit", lambda: type("T", (), {"PROPOSAL_KEYS": ()}))
    r = {"task_id": "TSK_1", "out_dir": str(tmp_path / "OUT")}
    assert merge.combine(r)["unknown"] == {"odd_part": 2}
    assert merge.combine(dict(r, fix_from_reply=2))["unknown"] == {}


def test_reels_go_first(monkeypatch):
    from app.engine import plan  # Shashank, 2026-12-10: "from now on, the reels go first"
    s = [plan.Step("QC", "Quality Control", "Quality check QTV_0011 (initial)", "", {"object_id": "QTV_0011"}),
         plan.Step("QC", "Quality Control", "Pre-production check of REL_0003 v1", "", {"object_id": "REL_0003"}),
         plan.Step("DEVELOP", "Carousel Intelligence", "Develop the carousel", "", {"format": "CAROUSEL"}),
         plan.Step("DEVELOP", "Reel Intelligence", "Develop the reel", "", {"format": "REEL"})]
    s.sort(key=lambda x: not plan._is_reel(x))
    assert [x.title for x in s][:2] == ["Pre-production check of REL_0003 v1", "Develop the reel"]


def test_a_cut_that_made_no_video_is_done_again_not_handed_to_the_editor(tmp_path):
    from app.engine import auto, packages
    assert auto._cut_failed({"production": {"evidence": {"exit_code": 2, "outputs": []}}})
    assert not auto._cut_failed({"production": {"evidence": {"exit_code": 0, "outputs": [{"file": "a.mp4"}]}}})
    (tmp_path / "execution_log.txt").write_text("STOPPED: ffmpeg lacks the 'ass' filter\n=== execute.sh finished x with exit code 2 ===\n"
                                                "=== validate.sh started ===\n")
    note = packages._last_failure({"work": str(tmp_path)})
    assert "lacks the 'ass' filter" in note and "EARLIER ATTEMPT" in note
    (tmp_path / "execution_log.txt").write_text("ok\n=== execute.sh finished x with exit code 0 ===\n")
    assert packages._last_failure({"work": str(tmp_path)}) == ""


def test_a_failed_cut_can_be_set_aside():
    from app.engine import runner
    assert "awaiting_viewing" in runner.DISCARDABLE  # else the redo of a failed cut is refused and Dean sits idle


def test_an_approved_cut_is_finished_off_not_cut_again(tmp_path, monkeypatch):
    # Dean reel 1 (TSK_0108): the editor said it looks right, Claude left the task IN_PROGRESS, and the reel was cut again
    from app.engine import auto, runner
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path)
    (tmp_path / "R1").mkdir()
    (tmp_path / "R1" / "reply_02.md").write_text('{"production_status": "IN_PROGRESS"}')
    r = {"run_id": "R1", "component": "Production Engine", "evidence_text": "… confirmed it looks right …"}
    assert auto._cut_left_unfinished(r)
    (tmp_path / "R1" / "reply_03.md").write_text('{"production_status": "COMPLETED"}')
    assert not auto._cut_left_unfinished(r)
    assert not auto._cut_left_unfinished({**r, "evidence_text": "found a problem"})


def test_a_finished_video_stays_on_its_card(tmp_path, monkeypatch):
    from app import making, store
    monkeypatch.setattr(making.runner, "runs_for", lambda ep: [])
    monkeypatch.setattr(store, "episode_dir", lambda ep: tmp_path)
    (tmp_path / "Final Deliverables" / "PRD_1" / "work").mkdir(parents=True)
    (tmp_path / "Final Deliverables" / "PRD_1" / "reel.mp4").write_bytes(b"x")
    eid = {"reels": [{"reel_id": "REL_9", "object_version": 2}],
           "production_tasks": [{"production_task_id": "PRD_1", "target_object_id": "REL_9", "target_object_version": 2,
                                 "production_status": "IN_PROGRESS"}]}
    m = making.for_episode("EP_X", eid=eid)["REL_9"]
    assert m["finished"] and m["watch"] == ["Final Deliverables/PRD_1/reel.mp4"] and m["percent"] == 96
    eid["production_tasks"][0]["production_status"] = "COMPLETED"
    assert making.for_episode("EP_X", eid=eid)["REL_9"]["text"] == "Video ready"


def test_derived_fields_restated_by_claude_are_blanked_not_sent_back():
    # Dean reel 1 (TSK_0109): four fix rounds on timestamp_status and sensitivity_flag_ids, then a stop
    from app.engine import merge
    out = {"production_tasks": [{"production_task_id": "PRD_1", "timestamp_status": "VERIFIED", "sensitivity_flag_ids": ["SFL_1"],
                                 "production_status": "COMPLETED"}]}
    assert sorted(merge._clear_derived(out)) == ["PRD_1.sensitivity_flag_ids", "PRD_1.timestamp_status"]
    p = out["production_tasks"][0]
    assert p["timestamp_status"] is None and p["sensitivity_flag_ids"] == [] and p["production_status"] == "COMPLETED"


def test_a_cut_claude_refuses_to_finish_goes_to_the_editor_once(monkeypatch):
    # Dean reel 1 (TSK_0109): the editor said it looks right; Claude kept it FAILED over the episode's own pictures
    from app.engine import merge, production
    r = {"run_id": "R1", "component": "Production Engine", "status": "replied", "evidence_text": "confirmed it looks right"}
    monkeypatch.setattr(merge, "combine", lambda r: {"proposal": {"production_tasks": [{"production_status": "FAILED"}]}})
    assert production.refused(r)
    assert not production.refused({**r, "editor_decided": True})
    monkeypatch.setattr(merge, "combine", lambda r: {"proposal": {"production_tasks": [{"production_status": "COMPLETED"}]}})
    assert not production.refused(r)
