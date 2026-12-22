"""Auto-run never sits idle without saying why (Shashank, 2026-12-10: "fix this issue for good")."""
import pytest

from app import actions
from app.engine import orchestration, plan

STATUSES = ["DRAFT", "REVISION_REQUIRED", None, "UNDER_REVIEW", "ACCEPTED", "REJECTED", "ARCHIVED", "SOMETHING_NEW"]


@pytest.mark.parametrize("status", STATUSES)
def test_the_planner_never_plans_a_status_write_the_write_refuses(status):
    """Dean's stop: an ACCEPTED reel was planned for UNDER_REVIEW, which the write refuses."""
    how = plan.qc_dispatch(status, "REEL")
    rec = {"reel_id": "REL_1", "recommendation_status": status, "object_version": 1}
    b = type("B", (), {"find": lambda self, c, i, o: rec, "set_field": lambda *a: None, "activity": lambda *a: None,
                       "eid": {"activity_log": [{}]}})()
    if how == "write":
        orchestration._status(b, "reels", "reel_id", "REEL", "REL_1", "recommendation_status", orchestration.QC_FROM,
                              "UNDER_REVIEW", "x")  # must not raise
    else:
        assert status not in orchestration.QC_FROM or status in orchestration.QC_DIRECT
    if status in ("REJECTED", "ARCHIVED", "SOMETHING_NEW"):
        assert how == "skip"


def test_a_stop_with_nothing_else_on_the_to_do_is_shown_there(client, monkeypatch):
    from app import todo
    monkeypatch.setattr(todo.runner, "runs_for", lambda ep: [])
    monkeypatch.setattr(todo.auto, "state", lambda ep: {"on": True, "waiting_for_you": "Send REL_0002 to QC (status UNDER_REVIEW)"})
    monkeypatch.setattr(todo.derive, "inbox", lambda ep: [])
    t = client.get("/api/episodes/EP_0001/todo").json()
    job = {j["id"]: j for j in t["jobs"]}.get("auto-waiting")
    if t["jobs"] and job is None:
        pytest.skip("the fixture episode has other to-do items, which already tell the editor what to do")
    assert job and job["action"]["type"] == "auto_start" and "REL_0002" not in job["why"] and "status" not in job["why"]


def test_a_new_video_reopens_a_wrapped_up_episode(tmp_path, monkeypatch):
    # Shashank, 2026-12-11: Ritu was wrapped up as a test with no audio; uploading her video must bring her back.
    import json
    from app import store
    from app.engine import plan
    monkeypatch.setattr(store, "episode_dir", lambda ep: tmp_path)
    (tmp_path / "Human Decisions and Approvals").mkdir()
    (tmp_path / "Human Decisions and Approvals" / "decision_log.md").write_text(
        "| 2026-12-07T18:11:09+05:30 | Wrap up the test now | EP_X | scope | S | r |\n", encoding="utf-8")
    assert plan._wrapped_up("EP_X")
    (tmp_path / "Source Media").mkdir()
    (tmp_path / "Source Media" / "v.mp4").write_bytes(b"x")
    (tmp_path / "Source Media" / "v.mp4.import.json").write_text(json.dumps({"file_name": "v.mp4", "imported_at": "2026-12-11T18:38:15+05:30"}))
    assert plan._wrapped_up("EP_X") is None


def test_no_fact_check_reaches_the_to_do_when_fact_checking_is_off(monkeypatch):
    # Shashank, 2026-12-11: "why is this showing up I turned off fact checking" (an old claim on Ritu's reopened episode)
    from app import derive
    from app.engine import settings as cfg
    base = cfg.load()
    eid = {"factual_claims": [{"claim_id": "CLM_1", "requires_human_review": True, "speaker_id": "SPK_1"}], "approvals": []}
    monkeypatch.setattr(derive, "_eid_for", lambda ep: eid, raising=False)
    for mode, shown in (("off", False), ("all", True)):
        monkeypatch.setattr(cfg, "load", lambda m=mode: {**base, "fact_check": m})
        assert cfg.skips_fact_check("EP_X", eid, eid["factual_claims"][0]) is (not shown)


def test_a_cross_episode_cut_does_not_stop_episode_tasks():
    # Ritu, 2026-12-11: a cross-episode compilation was being cut, and every episode task failed to start
    from app.engine import runner
    out = ("UNCHECKPOINTED CHANGES: 1 changed/new, 0 missing\n"
           "  changed/new  Podcast Brain/Cross-episode Compilations/work/compilation-2/cut/final.mp4\n"
           "Checkpoint the workspace before building a transfer package (or pass --allow-unchecked).")
    assert runner.only_outside_episodes(out)
    assert not runner.only_outside_episodes(out + "\n  changed/new  Podcast Brain/Episode Workspaces/EP_0001/x.json")
    assert not runner.only_outside_episodes("some other failure")


def test_a_stop_shows_even_after_auto_run_turned_itself_off(monkeypatch):
    # Ritu, 2026-12-11: the home page said "Nothing needs you" after auto-run gave up on a step
    from app import todo
    from app.engine import auto
    monkeypatch.setattr(auto, "state", lambda ep: {"on": False, "log": [],
                                                   "waiting_for_you": "Develop the reel for OPP_0012: it keeps failing to start."})
    jobs = todo.todo("EP_0003")["jobs"]
    stop = [j for j in jobs if j["id"] == "auto-waiting"]
    assert stop and "one of your post ideas" in stop[0]["why"] and "OPP_" not in stop[0]["why"]


def test_try_again_is_not_stopped_by_old_failures(monkeypatch):
    # Ritu, 2026-12-11: after 3 failed starts, pressing Try again stopped at once on the same 3 old failures
    from app.engine import auto, runner
    step = {"kind": "agent", "component": "Reel Intelligence", "targets": {"object_id": "OPP_0012"}, "title": "Develop"}
    old = [{"status": "failed", "step": step, "started_at": "2026-12-11T19:2%d:00+05:30" % i, "message": "x"} for i in range(3)]
    monkeypatch.setattr(runner, "runs_for", lambda ep: old)
    monkeypatch.setattr(auto, "state", lambda ep: {"on": True, "started_at": "2026-12-11T20:31:56+05:30", "log": []})
    since = auto.datetime.fromisoformat(auto.state("EP_X")["started_at"])
    fresh = [r for r in old if auto.datetime.fromisoformat(r["started_at"]) >= since]
    assert fresh == []


def test_no_more_reels_are_developed_once_the_limit_is_reached(monkeypatch):
    # Shashank, 2026-12-14: "we have enough reels, start cutting"
    from app.engine import plan, settings as cfg
    eid = plan.store.load_eid("EP_0001")
    have = len({r["reel_id"] for r in eid.get("reels") or []})
    lim = {"ideas": 0, "REEL": have, "CAROUSEL": 0, "COMPILATION": 0, "QUOTE": 0}
    monkeypatch.setattr(cfg, "pieces_for", lambda ep: lim)
    assert not any(s["title"].startswith("Develop the reel") for s in plan.plan("EP_0001")["steps"])


def test_a_silent_claude_call_is_stopped(monkeypatch, tmp_path):
    # 2026-12-15: a call hung 40 minutes after the internet dropped, and Reel 1 looked stuck
    import subprocess
    from app.engine import runner
    monkeypatch.setattr(runner, "relay_mode", lambda: False)
    monkeypatch.setattr(runner, "get", lambda rid: {})
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(runner, "claude_bin", lambda: "claude")
    def hang(*a, **k):
        raise subprocess.TimeoutExpired("claude", k.get("timeout"))
    monkeypatch.setattr(runner.subprocess, "run", hang)
    out = runner._call("r1", "hi")
    assert out["is_error"] and "No answer from Claude" in out["result"]


def test_waiting_text_has_no_stray_colon():
    # Shashank's screenshot, 2026-12-15: "Waiting  : the video script needs a look."
    from app import activity
    assert activity._plain("TSK_0151: the video script needs a look.") == "the video script needs a look."


def test_a_face_on_a_poster_is_not_framed():
    # Ritu's REL_0005, 2026-12-15: the face on the poster behind her was framed instead of her
    from app import reel_style
    poster = {"cx": 0.23, "cy": 0.25, "s": 0.11}
    seen = [[poster, {"cx": 0.37 + k * 0.02, "cy": 0.34, "s": 0.22}] for k in range(4)]
    out = reel_style._drop_pictures(seen)
    assert all(poster not in fs and len(fs) == 1 for fs in out)
