"""Run one task with Claude (Milestone 4 step 3), against a fake Claude Code and a scratch workspace."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import REAL_WS

FAKE = Path(__file__).with_name("fake_claude.py")
EP2 = "Podcast Brain/Episode Workspaces/EP_0002"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    ws = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, ws, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(ws))
    monkeypatch.setenv("PB_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("PB_CLAUDE_BIN", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(tmp_path / "calls.jsonl"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-never-reach-claude")
    from app.engine import runner
    runner._runs.clear()
    from app.main import app
    c = TestClient(app)
    pv = c.post("/api/new-episode/preview", json={"title": "Runner test"}).json()
    assert c.post("/api/new-episode/confirm", json={"preview_id": pv["preview_id"]}).json()["ok"]
    (ws / EP2 / "Original Transcript/ep2.txt").write_text("तो फाइनली 2027 इज ऑलमोस्ट हियर।\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ws / "operator/operator_kit.py"), "checkpoint", str(ws), "--note", "test transcript"], check=True)
    return {"ws": ws, "c": c, "log": tmp_path / "calls.jsonl", "runner": runner}


def calls(env):
    return [json.loads(l) for l in env["log"].read_text().splitlines()]


def run_sync(env, **kw):
    r = env["runner"]
    return r.get(r.start("EP_0002", background=False, **kw)["run_id"])


def test_input_manager_runs_end_to_end(env):
    r = run_sync(env)
    assert r["status"] == "replied", r["message"]
    tid = r["task_id"]
    d = env["ws"] / EP2 / "Component Outputs/Input Manager"
    # shaped like EP_0001's TSK_0001: starter beside the folder, OUT package, IN reply + output + receipt
    assert (d / f"{tid}_starter.txt").exists()
    assert (d / tid / "OUT/TRANSFER_MANIFEST.json").exists()
    assert sorted(p.name for p in (d / tid / "IN").iterdir()) == ["reply_01.md", "reply_01_RECEIPT.json", "reply_01_output.json"]
    rec = json.loads((d / tid / "IN/reply_01_RECEIPT.json").read_text())
    assert rec["json_found"] and not rec["stale"] and rec["received_at"].endswith("+05:30")
    cs = calls(env)
    assert len(cs) == 2                                   # instructions, then the starter
    assert cs[0]["head"].startswith("# Project Instructions") and cs[1]["has_task"] == [tid]
    assert "--resume" not in cs[0]["args"] and "--resume" in cs[1]["args"]
    for c in cs:
        assert not c["api_key"], "an API key must never reach Claude Code"
        assert c["tz"] == "Asia/Kolkata"
        tools = c["args"][c["args"].index("--tools") + 1]
        assert tools == "Read,Grep,Glob"                  # read-only worker
        assert Path(c["cwd"]).name == "agent" and str(env["ws"]) not in c["cwd"]
        assert any(f.startswith("knowledge/") for f in c["files"]) and any(f.startswith("package/") for f in c["files"])
    assert r["usage"]["calls"] == 2 and r["usage"]["input_tokens"] == 2000
    # the same step can't be started twice while this task is open
    with pytest.raises(env["runner"].RunProblem, match="still open"):
        env["runner"].start("EP_0002", background=False)


def test_plan_limit_pauses_and_resume_continues(env, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "limit_on_2")
    r = run_sync(env)
    assert r["status"] == "paused_limit" and r["reset_hint"].startswith("2026-12-") is False or r["reset_hint"]
    assert "usage limit" in r["message"] and r["turns_sent"] == 1 and not r["replies"]
    r = env["runner"].resume(r["run_id"], background=False)
    r = env["runner"].get(r["run_id"])
    assert r["status"] == "replied" and len(r["replies"]) == 1
    cs = calls(env)
    assert len(cs) == 3 and cs[2]["args"][cs[2]["args"].index("--resume") + 1] == cs[1]["args"][cs[1]["args"].index("--resume") + 1]


def test_reply_without_json_is_flagged_not_rebuilt(env, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "no_json")
    r = run_sync(env)
    assert r["status"] == "no_json" and "Don't rebuild it" in r["message"]


def test_claude_error_stops_the_run(env, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "error")
    r = run_sync(env)
    assert r["status"] == "failed_turn" and "Something broke" in r["message"]


def test_missing_claude_is_explained(env, monkeypatch):
    monkeypatch.setenv("PB_CLAUDE_BIN", "/nowhere/claude")
    res = env["c"].post("/api/episodes/EP_0002/engine/run", json={})
    assert res.status_code == 400 and "isn't installed" in res.json()["detail"]
    st = env["c"].get("/api/engine/claude").json()
    assert st["installed"] is False and st["api_key_in_environment"] is True


def test_wrapped_up_episode_has_nothing_to_run(env):
    res = env["c"].post("/api/episodes/EP_0001/engine/run", json={})
    assert res.status_code == 400 and "no agent task" in res.json()["detail"]


def test_step3_batches_repeat_until_the_worker_says_done(env, monkeypatch):
    r = env["runner"]
    replies = iter(["ok", "starter reply", "step 2", "batch 1 of 3", "batch 2 of 3", "Batch 3 done. No batches remain.", "assembly ```json\n{}\n```"])
    sent = []

    def fake_call(run_id, text):
        sent.append(text)
        return {"result": next(replies), "session_id": "s1", "usage": {"input_tokens": 1}}
    monkeypatch.setattr(r, "_call", fake_call)
    monkeypatch.setattr(r, "_receive", lambda run_id, reply, final: {"ok": True, "json_found": "```json" in reply, "stale": False, "output": ""})
    monkeypatch.setattr(r, "_messages", lambda run_id: [("instructions", "m1", False), ("starter", "m2", True), ("turn", "Now do Step 2.", True),
                                                        ("turn", "<continue Step 3>", True), ("turn", "Now do Step 4 ASSEMBLY.", True)])
    with r._lock:
        r._runs["x"] = {"run_id": "x", "episode_id": "EP_0002", "status": "running", "started_at": "t", "turns_sent": 0,
                        "replies": [], "usage": r._zero_usage(), "log": [], "task_id": "TSK_0099"}
    r._talk("x")
    x = r.get("x")
    assert x["status"] == "replied", x["message"]
    assert sent == ["m1", "m2", "Now do Step 2.", "Continue Step 3 with the next batch.", "Continue Step 3 with the next batch.",
                    "Continue Step 3 with the next batch.", "Now do Step 4 ASSEMBLY."]
    assert len(x["replies"]) == 6


def test_relay_worker_mode(env, monkeypatch):
    """PB_WORKER=relay: the message goes to a file and a Claude helper's answer comes back as a file."""
    import time
    monkeypatch.setenv("PB_WORKER", "relay")
    r = env["runner"].start("EP_0002")
    d = Path(env["runner"].runs_dir()) / r["run_id"] / "relay"
    for _ in range(100):
        if (d / "message_01.md").exists():
            break
        time.sleep(0.1)
    msg = (d / "message_01.md").read_text()
    assert msg.startswith("# Project Instructions") and "# Message 2" in msg and "TSK_" in msg
    (d / "reply_01.md").write_text('Handoff\n\n```json\n{"task_id": "%s"}\n```\n' % env["runner"].get(r["run_id"])["task_id"])
    (d / "reply_01.done").write_text("")
    for _ in range(100):
        if env["runner"].get(r["run_id"])["status"] == "replied":
            break
        time.sleep(0.1)
    assert env["runner"].get(r["run_id"])["status"] == "replied"
    assert not env["log"].exists()  # Claude Code itself was never called


def test_claude_is_asked_once_to_fix_records_that_fail_the_checks(monkeypatch):
    from app.engine import runner
    monkeypatch.setattr(runner, "_load_all", lambda: None)
    monkeypatch.setattr(runner, "_save", lambda r: None)
    monkeypatch.setattr(runner, "_log", lambda *a: None)
    monkeypatch.setattr(runner, "_active", lambda: None)
    monkeypatch.setitem(runner._runs, "fx1", {"run_id": "fx1", "status": "replied", "log": [], "out_dir": "/nonexistent/TSK_1/OUT"})
    sent = []
    monkeypatch.setattr(runner, "_safe", lambda fn, rid: sent.append(rid))
    out = runner.ask_to_fix("fx1", ["stories/0/narrative_elements: characters is a list"], background=False)
    assert sent == ["fx1"] and out["status"] == "running" and out["fixes"] == 1
    assert "stories/0/narrative_elements" in out["extra_turns"][-1] and "object_version raised by 1" in out["extra_turns"][-1]
    out["status"] = "replied"
    runner._runs["fx1"].update(status="replied", fixes=runner.MAX_FIXES)
    import pytest
    with pytest.raises(runner.RunProblem):
        runner.ask_to_fix("fx1", ["again"], background=False)
def test_the_five_hour_limit_message_is_a_plan_limit_with_its_reset_time():
    from app.engine import runner
    text = "You've hit your 5-hour limit · resets 5:50pm (Asia/Calcutta)"
    assert runner.LIMIT_RE.search(text)
    assert runner._reset_hint(text).startswith("5:50pm")
    assert runner.LIMIT_RE.search("You've hit your weekly limit")


def test_auto_run_stops_after_three_failed_starts_of_the_same_step(monkeypatch):
    from app.engine import auto, runner
    step = {"kind": "VERIFY", "component": "Verification Function", "targets": ["OPP_1"], "title": "Fact-check"}
    monkeypatch.setattr(auto, "_open_run", lambda ep: None)
    monkeypatch.setattr(runner, "_active", lambda: None)
    monkeypatch.setattr(auto.plan, "plan", lambda ep: {"next": step, "gates": []})
    monkeypatch.setattr(auto.cfg, "load", lambda: {"auto_run": {"VERIFY": True}, "auto_resume_after_limit": True})
    fails = [{"status": "failed", "step": step, "message": "No such file"} for _ in range(3)]
    monkeypatch.setattr(runner, "runs_for", lambda ep: fails)
    started, logged, sets = [], [], []
    monkeypatch.setattr(runner, "start", lambda ep, s: started.append(s))
    monkeypatch.setattr(auto, "_log", lambda ep, text, waiting=None: logged.append((text, waiting)))
    monkeypatch.setattr(auto, "_set", lambda ep, **kw: sets.append(kw))
    auto.tick("EP_X")
    assert started == [] and sets[-1]["on"] is False and "3 times in a row" in logged[-1][0]
    monkeypatch.setattr(runner, "runs_for", lambda ep: fails[:2])
    monkeypatch.setattr(runner, "start", lambda ep, s: started.append(s) or {"task_id": "TSK_1"})
    auto.tick("EP_X")
    assert started == [step]


def test_a_glitch_in_auto_run_is_retried_and_only_stops_after_three(monkeypatch):
    from app.engine import auto
    store_ = {"EP_X": {"on": True, "log": []}}
    monkeypatch.setattr(auto, "_load", lambda: store_)
    monkeypatch.setattr(auto, "_save", lambda d: None)
    monkeypatch.setattr(auto, "TICK", 0)
    calls = []

    def boom(ep):
        calls.append(ep)
        if len(calls) >= 3:
            raise SystemExit  # end the loop for the test
        raise KeyError("path")
    monkeypatch.setattr(auto, "tick", boom)
    monkeypatch.setattr(auto.time, "sleep", lambda s: None)
    import pytest
    with pytest.raises(SystemExit):
        auto._loop()
    assert store_["EP_X"]["on"] is True and store_["EP_X"]["errors"] == 2
    assert "Trying again by itself" in store_["EP_X"]["log"][-1]["text"]
