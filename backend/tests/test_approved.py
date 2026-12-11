"""One shared record of what a piece still needs from the editor. The to-do, the Review page and its Approve button all
read approved.py, so a piece clears from the to-do the moment it is approved, whichever button recorded it
(Shashank, 2026-12-10: reel 2 stayed on the to-do after he approved it)."""
import copy

import pytest

from app import approved, review, store
from app.engine import runner

EP = "EP_0001"


def _piece_eid(approvals, qc="PASS_WITH_NOTES", advisory=True):
    eid = {"reels": [{"reel_id": "REL_9", "object_version": 2, "working_title": "Test reel"}],
           "qc_records": [{"object_id": "REL_9", "qc_type": "EVALUATION_SUMMARY", "object_version": 2, "qc_outcome": qc}],
           "approvals": [{"object_id": "REL_9", "approval_type": k, "approval_status": "APPROVED", "object_version": v}
                         for k, v in approvals]}
    return eid


def test_missing_counts_only_approvals_on_the_current_version():
    assert approved.missing(_piece_eid([]), "REL_9") == ["EDITORIAL", "PRODUCTION", "PUBLICATION"]
    assert approved.missing(_piece_eid([("EDITORIAL", 1)]), "REL_9") == ["EDITORIAL", "PRODUCTION", "PUBLICATION"]
    assert approved.missing(_piece_eid([("EDITORIAL", 2), ("PRODUCTION", 2)]), "REL_9") == ["PUBLICATION"]


def test_nothing_is_asked_before_the_quality_check_passes():
    assert approved.waiting_on_editor(_piece_eid([], qc="BLOCKED"), "REL_9") == []
    assert approved.waiting_on_editor(_piece_eid([]), "REL_9") == ["EDITORIAL", "PRODUCTION", "PUBLICATION"]


# Every way the editor can approve ends in approval records. Whichever recorded them, the to-do and the Review page agree.
PATHS = {
    "approve-all button (simple mode)": [("EDITORIAL", 2), ("PRODUCTION", 2), ("PUBLICATION", 2)],
    "one button at a time (expert mode)": [("PUBLICATION", 2), ("EDITORIAL", 2), ("PRODUCTION", 2)],
    "production OK from the quote pick, then approve": [("PRODUCTION", 2), ("EDITORIAL", 2), ("PUBLICATION", 2)],
}


@pytest.fixture
def ep_with(client, monkeypatch):
    real = store.load_eid(EP)

    def use(approvals):
        eid = copy.deepcopy(real)
        p = _piece_eid(approvals)
        for k in ("reels", "qc_records", "approvals"):
            eid[k] = [x for x in eid.get(k) or [] if not str(x.get("object_id") or x.get("reel_id") or "").startswith(("REL",))] + p[k]
        monkeypatch.setattr(store, "load_eid", lambda ep: eid)
        monkeypatch.setattr(runner, "runs_for", lambda ep: [])
        return eid
    return use


@pytest.mark.parametrize("path", list(PATHS))
def test_every_approve_path_clears_the_to_do_and_the_review_page(client, ep_with, path):
    steps = PATHS[path]
    for n in range(len(steps) + 1):
        ep_with(steps[:n])
        jobs = {j["id"]: j for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
        page = review.view(EP, "REL_9")
        still = [k for k in ("EDITORIAL", "PRODUCTION", "PUBLICATION") if k not in {s[0] for s in steps[:n]}]
        assert [x["kind"] for x in page["needs"]] == still
        if still:
            assert "approve-REL_9" in jobs and [b["kind"] for b in jobs["approve-REL_9"]["action"]["buttons"]] == still
        else:
            assert "approve-REL_9" not in jobs, path  # approved: gone from the to-do at once
            assert page["simple"]["state"] == "approved"


def test_advisory_validator_lines_do_not_bring_an_approved_piece_back(client, ep_with, monkeypatch):
    ep_with(PATHS["approve-all button (simple mode)"])
    jobs = {j["id"] for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
    assert "approve-REL_9" not in jobs


def test_a_video_being_cut_shows_on_its_piece_with_a_bar(monkeypatch):
    from app import making
    run = {"component": "Production Engine", "status": "executing", "executing_since": 1000.0,
           "step": {"targets": {"object_id": "REL_9"}}}
    assert making.stage(run, 60, now=1000.0) == {"text": "Cutting the video", "percent": 35}
    assert making.stage(run, 60, now=1150.0)["percent"] == 62
    assert making.stage(run, 60, now=9999.0)["percent"] == 90  # never says done before it is
    monkeypatch.setattr(runner, "runs_for", lambda ep: [run, {**run, "status": "merged", "step": {"targets": {"object_id": "REL_8"}}}])
    assert set(making.for_episode(EP, eid={})) == {"REL_9"}


def test_a_revised_piece_gets_a_video_task_for_its_new_version():
    from app import production_replace
    eid = {"reels": [{"reel_id": "REL_1", "object_version": 2}],
           "production_tasks": [{"production_task_id": "PRD_1", "target_object_id": "REL_1", "target_object_type": "REEL",
                                 "target_object_version": 1, "production_status": None}]}
    assert [t["production_task_id"] for t in production_replace.stale(eid)] == ["PRD_1"]
    eid["production_tasks"].append({"production_task_id": "PRD_2", "target_object_id": "REL_1", "target_object_type": "REEL",
                                    "target_object_version": 2, "production_status": "NOT_READY"})
    assert production_replace.stale(eid) == []


def test_a_cut_video_waits_on_its_piece_page_with_looks_right(client, monkeypatch):
    from app import making
    from app.engine import production
    run = {"run_id": "R7", "component": "Production Engine", "status": "awaiting_viewing", "task_id": "TSK_7",
           "step": {"kind": "PRODUCTION", "targets": {"object_id": "REL_9"}},
           "production": {"evidence": {"exit_code": 0, "outputs": [{"file": "Final Deliverables/PRD_1/reel.mp4", "decode_check": "clean (no decode errors)"}]}}}
    m = making.stage(run, 60)
    assert m["watch"] == ["Final Deliverables/PRD_1/reel.mp4"] and m["clean"] and m["run_id"] == "R7"
    ok = production.verdict_text(run, True)
    assert "looks right" in ok and "decode check clean" in ok
    assert "cuts off the last word" in production.verdict_text(run, False, "it cuts off the last word")


def _versions(monkeypatch, old_fields, new_fields, old_segs=("SEG_1",), new_segs=("SEG_1",)):
    old = {"reel_id": "REL_9", "object_version": 1, "cut_ids": ["CUT_1"], "hook": "h", **old_fields}
    new = {"reel_id": "REL_9", "object_version": 2, "cut_ids": ["CUT_1"], "hook": "h", **new_fields}
    old_eid = {"reels": [old], "cuts": [{"cut_id": "CUT_1", "source_segment_ids": list(old_segs), "source_start_ms": 1}]}
    eid = {"reels": [new], "cuts": [{"cut_id": "CUT_1", "source_segment_ids": list(new_segs), "source_start_ms": 2}],
           "qc_records": [{"object_id": "REL_9", "qc_type": "EVALUATION_SUMMARY", "evaluation_stage": "INITIAL",
                           "object_version": 1, "qc_outcome": "PASS_WITH_NOTES", "qc_evaluation_id": "QCE-1"}]}
    approved._prev_cache.clear()
    monkeypatch.setattr(approved, "_previous", lambda ep, oid, v: (old, old_eid))
    return eid


def test_a_format_or_timing_change_keeps_the_last_full_check(monkeypatch):
    # Shashank, 2026-12-10: format or timing changes only get a quick technical check, never a full quality check
    eid = _versions(monkeypatch, {}, {"aspect_ratio": "9:16", "export_settings": {"resolution": "1080x1920"}})
    assert approved.light_change("EP_X", eid, "REL_9") == []
    assert approved.carried_qc("EP_X", eid, "REL_9")["qc_evaluation_id"] == "QCE-1"
    assert approved.qc_passed(eid, "REL_9", "EP_X")


def test_small_text_fixes_are_named_for_the_quick_check(monkeypatch):
    eid = _versions(monkeypatch, {"caption": "a few years"}, {"caption": "5 years"})
    assert approved.light_change("EP_X", eid, "REL_9") == ["caption"] and approved.carried_qc("EP_X", eid, "REL_9")


def test_a_different_clip_or_headline_gets_a_full_check(monkeypatch):
    assert approved.carried_qc("EP_X", _versions(monkeypatch, {}, {"hook": "new"}), "REL_9") is None
    assert approved.carried_qc("EP_X", _versions(monkeypatch, {}, {}, new_segs=("SEG_2",)), "REL_9") is None


@pytest.mark.parametrize("outcome", ["PASS", "PASS_WITH_NOTES", "HUMAN_REVIEW_REQUIRED", "REVISION_REQUIRED", "FAIL", None])
def test_approve_is_offered_exactly_when_it_goes_through(outcome):
    """Shashank, 2026-12-10: the to-do must never offer an Approve the console then refuses."""
    from app import actions
    rec = {"reel_id": "REL_9", "object_version": 1, "recommendation_status": "UNDER_REVIEW"}
    eid = {"reels": [rec], "approvals": [], "activity_log": [], "decision_log": [], "qc_records": [] if outcome is None else [
        {"object_id": "REL_9", "qc_type": "EVALUATION_SUMMARY", "evaluation_stage": "INITIAL", "object_version": 1,
         "qc_outcome": outcome}]}
    offered = bool(approved.waiting_on_editor(eid, "REL_9"))
    b = actions.Builder("EP_X", eid)
    try:
        actions.build_approval(b, {"object_id": "REL_9", "approval_type": "EDITORIAL"})
        went_through = True
    except actions.ActionError:
        went_through = False
    assert offered == went_through == (outcome in ("PASS", "PASS_WITH_NOTES", "HUMAN_REVIEW_REQUIRED"))


def test_an_approved_reel_shows_on_its_card_until_its_video_is_made(monkeypatch):
    # Shashank, 2026-12-10: "i have approved it, why don't i see a progress bar for cutting"
    from app import making
    monkeypatch.setattr(making.runner, "runs_for", lambda ep: [])
    eid = {"reels": [{"reel_id": "REL_9", "object_version": 2}], "production_tasks": [
        {"target_object_id": "REL_9", "target_object_version": 2, "production_status": "NOT_READY"}],
        "approvals": [{"object_id": "REL_9", "object_version": 2, "approval_type": k, "approval_status": "APPROVED"}
                      for k in ("EDITORIAL", "PRODUCTION", "PUBLICATION")]}
    assert making.for_episode("EP_X", eid=eid)["REL_9"]["text"].startswith("Approved")
    eid["production_tasks"][0]["production_status"] = "COMPLETED"
    assert "REL_9" not in making.for_episode("EP_X", eid=eid)


def test_quote_cards_skip_the_quality_check():
    # Shashank, 2026-12-10: "skip quality checks for the quote cards, we don't need it for those, make it a permanent fix"
    eid = {"quote_versions": [{"quote_version_id": "QTV_9", "object_version": 2}], "qc_records": [
        {"object_id": "QTV_9", "qc_type": "EVALUATION_SUMMARY", "evaluation_stage": "INITIAL", "object_version": 2,
         "qc_outcome": "REVISION_REQUIRED"}]}
    assert approved.ready_for_editor(None, eid, "QTV_9")


def test_a_reel_ready_to_cut_goes_before_other_work():
    from app.engine import orchestration, plan
    s = plan.Step("STATUS_WRITE", "Orchestration", "Mark PRD_1 ready for production (status READY)", "",
                  {"production_task_id": "PRD_1", "format": "REEL"}, needs_agent=False)
    assert plan._is_reel(s)
    assert orchestration.params_for({"kind": "STATUS_WRITE", "targets": s.targets})["kind"] == "PRODUCTION_READY"


def test_a_finished_video_lists_where_each_part_starts():
    # Shashank, 2026-12-11: "make sure the final video provides me with the timestamps as well somewhere in the console"
    from app import making
    eid = {"compilations": [{"compilation_id": "CMP_9", "cut_ids": ["C1", "C2"]}],
           "cuts": [{"cut_id": "C1", "source_start_ms": "516000", "source_end_ms": "579000", "source_segment_ids": ["S1"]},
                    {"cut_id": "C2", "source_start_ms": 989000, "source_end_ms": 1036000, "source_segment_ids": "['S2']"}],
           "transcript_segments": [{"segment_id": "S1", "original_text": "I used this example"},
                                   {"segment_id": "S2", "original_text": "There is a whole middle generation"}]}
    c = making.chapters("EP_X", eid, "CMP_9")
    assert [r["at"] for r in c["rows"]] == ["0:00", "1:03"] and c["rows"][1]["from"] == "16:29–17:16"
    assert c["rows"][0]["title"] == "I used this example" and not c["exact"]
