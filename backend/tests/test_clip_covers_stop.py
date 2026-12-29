"""The Stop button. Shashank, 2026-12-29: "claude stop whatever thimbnail bot is doing"."""
import subprocess
import sys
import threading
import time

import pytest

from test_clip_covers import FakeClaude, _clip, _people, _plan, cc  # noqa: F401 - cc is the fixture

SLEEPER = [sys.executable, "-c", "import time; print('here', flush=True); time.sleep(60)"]


@pytest.fixture()
def clips(cc):  # noqa: F811
    from app import stopping
    stopping.clear()
    _people(cc)
    _clip(cc)
    _clip(cc, "Second.mp4")
    cc.check_inbox()
    cc.scan_photos()
    yield [c["id"] for c in cc.load()["clips"]]
    stopping.clear()


def _until(what, seconds=20):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.05)


def _over(cc):  # noqa: F811
    cc._job["thread"].join(20)
    assert not cc._job["thread"].is_alive() and not cc._running and not cc.busy()


def _claude_that_hangs(cc, begun):  # noqa: F811
    """Claude's program, really running, as cc._ask starts it."""
    from app import stopping

    def ask(folder, text):
        begun.set()
        stopping.run(SLEEPER, capture_output=True)
        raise AssertionError("it went on after Stop")
    return ask


def test_stop_ends_claude_at_once_and_the_clips_after_it_dont_start(cc, clips, monkeypatch):  # noqa: F811
    from app import stopping
    begun = threading.Event()
    monkeypatch.setattr(cc, "_ask", _claude_that_hangs(cc, begun))
    cc.make_these(clips)
    assert begun.wait(20)
    t = time.monotonic()
    cc.stop()
    _over(cc)
    assert time.monotonic() - t < 10 and not stopping.asked() and not stopping._programs
    got = {c: cc.get(c) for c in clips}
    assert [x["status"] for x in got.values()] == ["new", "new"] and got[clips[0]]["message"].startswith("Stopped. Press Write texts")
    assert "before it started" in got[clips[1]]["message"]
    with pytest.raises(cc.CoverProblem, match="Nothing is running"):
        cc.stop()
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_plan(cc)]))                              # and it can be started again
    cc.make(clips[0], background=False)
    assert cc.get(clips[0])["status"] == "ready"


def test_stop_ends_the_transcriber(cc, clips, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, []))
    real = subprocess.Popen
    monkeypatch.setattr(cc.subprocess, "Popen", lambda cmd, **kw: real(SLEEPER if "--media" in cmd else cmd, **kw))
    from app import stopping
    cc.make(clips[0])
    _until(lambda: stopping._programs)
    cc.stop()
    _over(cc)
    c = cc.get(clips[0])
    assert c["status"] == "new" and "transcribed" not in c["message"] and not c.get("transcript")


def test_finished_covers_stay_when_new_ones_are_stopped(cc, clips, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_plan(cc)]))
    cc.make(clips[0], background=False)
    before = cc.get(clips[0])
    begun = threading.Event()
    monkeypatch.setattr(cc, "_ask", _claude_that_hangs(cc, begun))
    from app import clip_covers_directions as dr
    for go in (lambda: cc.make(clips[0]), lambda: dr.ask(clips[0], 1, "Use the word mindset")):
        begun.clear()
        go()
        assert begun.wait(20)
        cc.stop()
        _over(cc)
        c = cc.get(clips[0])
        assert c["options"] == before["options"] and c["status"] == "ready" and "as it was before" in c["message"] and not c["editing"]


def test_covers_that_are_drawn_stay_when_the_last_check_is_stopped(cc, clips, monkeypatch):  # noqa: F811
    from app import stopping
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_plan(cc)]))

    def stopped(*a):
        raise stopping.Stopped
    monkeypatch.setattr(cc, "_fit_phones", stopped)
    cc.make(clips[0], background=False)
    c = cc.get(clips[0])
    assert c["status"] == "ready" and len(c["options"]) == 3 and "look them over yourself" in c["message"]


def test_a_stopped_picture_is_no_failure_of_flow(monkeypatch, tmp_path):
    from app import flow_broll, stopping
    said = []

    def call(method, body=None, timeout=0):
        said.append((method, (body or {}).get("timeout_seconds")))
        if method == "generate":
            return {"jobs": [{"id": "j1", "status": "queued"}]}
        if method == "wait":
            stopping.ask()
            return {"jobs": [{"id": "j1", "status": "running"}]}
        return {}
    stopping.clear()
    stopping.listen()
    try:
        with pytest.raises(stopping.Stopped):
            flow_broll.picture("a cake", tmp_path / "x.png", call=call)
        assert said == [("generate", None), ("wait", 5), ("cancel", None)]
    finally:
        stopping.listen(False)
        stopping.clear()


def test_only_the_job_itself_listens():
    from concurrent.futures import ThreadPoolExecutor
    from app import stopping
    stopping.clear()
    stopping.listen()
    try:
        stopping.ask()
        with ThreadPoolExecutor(1, **stopping.helpers()) as pool, pytest.raises(stopping.Stopped):
            pool.submit(stopping.check).result()
        with ThreadPoolExecutor(1) as other:                                                 # an episode at work at the same time
            assert other.submit(stopping.check).result() is None
            assert other.submit(stopping.run, [sys.executable, "-c", "print(5)"], capture_output=True, text=True).result().stdout.strip() == "5"
    finally:
        stopping.listen(False)
        stopping.clear()


def test_the_button_is_on_the_page(cc, clips):  # noqa: F811
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).post("/api/clip-covers/stop")
    assert r.status_code == 400 and "Nothing is running" in r.text and TestClient(app).get("/api/clip-covers").json()["stopping"] is False
