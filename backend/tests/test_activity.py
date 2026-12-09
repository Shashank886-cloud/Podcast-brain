"""The activity panel: what Podcast Brain is doing on an episode, in plain sentences, with a progress bar."""
import re

EP = "EP_0001"
CODE = re.compile(r"\b(?:TSK|REL|CAR|CMP|QTV|OPP|CLM|SFL|SPK|SEG|TRV|AST)_\d{4}\b")


def _run(**kw):
    r = {"run_id": "r1", "episode_id": EP, "status": "running", "started_at": "2026-12-09T13:29:26+05:30",
         "step": {"kind": "TI", "title": "Build the working transcript and speakers"}, "turns_sent": 5, "turns_total": 20,
         "message": "Message 6 of 20: waiting for Claude…",
         "log": [{"at": "2026-12-09T13:29:29+05:30", "text": "TSK_0026 reserved, checkpointed and transferred."},
                 {"at": "2026-12-09T13:29:36+05:30", "text": "Claude confirmed the instructions: I've read them."}],
         "replies": [{"after_message": n, "at": f"2026-12-09T13:3{n}:00+05:30"} for n in range(2, 6)]}
    r.update(kw)
    return r


def _patch(monkeypatch, runs=(), tjobs=(), djobs=()):
    from app import activity
    monkeypatch.setattr(activity.runner, "runs_for", lambda ep: list(runs))
    monkeypatch.setattr(activity.transcribe, "jobs_for", lambda ep: list(tjobs))
    monkeypatch.setattr(activity.drive, "jobs_for", lambda ep: list(djobs))


def test_a_running_step_has_a_progress_bar_and_plain_lines(client, monkeypatch):
    _patch(monkeypatch, runs=[_run()])
    a = client.get(f"/api/episodes/{EP}/activity").json()
    now = a["now"]
    assert now["title"] == "Claude is reading the transcript and working out who is speaking"
    assert now["detail"] == "Waiting for Claude's answer to message 6 of 20."
    assert (now["done"], now["total"], now["percent"], now["unit"]) == (5, 20, 25, "messages")
    texts = [l["text"] for l in a["lines"]]
    assert texts[:3] == ["Started reading the transcript and working out who is speaking.",
                         "Prepared the files for Claude and saved a checkpoint.", "Claude has read its instructions."]
    assert "Claude answered message 5 of 20." in texts
    assert [l["at"] for l in a["lines"]] == sorted(l["at"] for l in a["lines"])
    assert not any(CODE.search(t) for t in texts)
    assert a["episode"]["total"] == 12


def test_a_paused_run_says_what_to_do(client, monkeypatch):
    _patch(monkeypatch, runs=[_run(status="paused_limit", paused_at="2026-12-09T14:00:00+05:30")])
    a = client.get(f"/api/episodes/{EP}/activity").json()
    assert a["now"]["paused"] is True and a["now"]["title"].startswith("Paused while")
    assert a["lines"][-1]["tone"] == "warn" and "Resume" in a["lines"][-1]["text"]


def test_transcription_and_drive_downloads_show_progress(client, monkeypatch):
    _patch(monkeypatch, tjobs=[{"status": "running", "started_at": "2026-12-09T12:00:00+05:30", "done": 600.2, "total": 2400.0,
                                "eta_seconds": 1800, "message": "Listening: 10 of 40 minutes."}])
    now = client.get(f"/api/episodes/{EP}/activity").json()["now"]
    assert now["title"] == "Writing the transcript from the recording"
    assert now["percent"] == 25 and "about 30 minutes left" in now["detail"]

    _patch(monkeypatch, djobs=[{"status": "downloading", "started_at": "2026-12-09T12:00:00+05:30", "bytes": 50_000_000,
                                "total": 200_000_000, "message": "Downloading…"}])
    now = client.get(f"/api/episodes/{EP}/activity").json()["now"]
    assert (now["title"], now["percent"], now["unit"]) == ("Downloading from Google Drive", 25, "MB")


def test_nothing_running(client, monkeypatch):
    _patch(monkeypatch)
    a = client.get(f"/api/episodes/{EP}/activity").json()
    assert a["now"] is None and a["lines"] == []


def test_a_run_stopped_by_closing_the_console_asks_for_resume(client, monkeypatch):
    _patch(monkeypatch, runs=[_run(status="interrupted")])
    from app import todo
    monkeypatch.setattr(todo.runner, "runs_for", lambda ep: [_run(status="interrupted")])
    now = client.get(f"/api/episodes/{EP}/activity").json()["now"]
    assert now["paused"] is True and now["title"].startswith("Stopped while")
    jobs = {j["id"]: j for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
    assert jobs["run-r1"]["title"] == "Resume Claude where it stopped"


def test_a_finished_run_asks_you_to_review_and_merge(client, monkeypatch):
    from app import todo
    monkeypatch.setattr(todo.runner, "runs_for", lambda ep: [_run(status="replied")])
    jobs = {j["id"]: j for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
    job = jobs["run-r1"]
    assert job["title"] == "Claude's work hasn't gone into the episode yet"
    assert job["action"]["type"] == "expert_link"  # Simple mode shows no merge-screen button
    assert "merge screen" in job["why"] and job["action"]["to"] == "run"
