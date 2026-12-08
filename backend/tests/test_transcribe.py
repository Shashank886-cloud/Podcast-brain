"""Automatic transcription (version 2): a video or audio import becomes a machine transcript in Original Transcript,
through a stand-in for Whisper, and then waits for the Input Manager and the editor like any transcript."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from test_runner import env  # noqa: F401  (fixture)

FAKE = Path(__file__).with_name("fake_whisper.py")
EP3 = "Podcast Brain/Episode Workspaces/EP_0003"
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture()
def tx(env, tmp_path, monkeypatch):
    monkeypatch.setenv("PB_TRANSCRIBE_ENGINE", "faster")
    monkeypatch.setenv("PB_TRANSCRIBE_WORKER", str(FAKE))
    monkeypatch.setenv("FAKE_WHISPER_LOG", str(tmp_path / "whisper.jsonl"))
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PB_DOWNLOAD_STAGING", str(tmp_path / "staging"))
    from app import transcribe
    transcribe._jobs.clear()
    c = env["c"]
    pv = c.post("/api/new-episode/preview", json={"title": "Transcribe test"}).json()
    assert c.post("/api/new-episode/confirm", json={"preview_id": pv["preview_id"]}).json()["ok"]
    aud = tmp_path / "talk.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2", str(aud)], check=True)
    return {**env, "t": transcribe, "audio": aud, "log": tmp_path / "whisper.jsonl"}


def wait(c, ep="EP_0003", timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        jobs = c.get(f"/api/episodes/{ep}/transcriptions").json()["jobs"]
        if jobs and all(j["status"] not in ("waiting", "running") for j in jobs):
            return jobs
        time.sleep(0.2)
    raise AssertionError("transcription did not finish")


def test_audio_upload_is_transcribed_and_waits_for_registration(tx):
    c = tx["c"]
    st = c.get("/api/transcription").json()
    assert st["available"] and st["engine"] == "faster" and st["model"] == "large-v3" and st["settings"]["auto"]
    out = c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes()).json()
    assert out["transcription_job"] and "Transcribing it on this computer" in out["message"]
    [j] = wait(c)
    assert j["status"] == "done", j
    assert "1 part sounded unclear" in j["message"] and "you accept it" in j["message"]
    # the worker was told Hindi, and given the Devanagari-Hinglish style prompt
    call = json.loads(tx["log"].read_text().splitlines()[0])
    assert call["language"] == "hi" and "वेलकम" in call["prompt"] and call["model"] == "large-v3"
    d = tx["ws"] / EP3 / "Original Transcript"
    name = "talk - automatic transcript.txt"
    text = (d / name).read_text(encoding="utf-8")
    # timestamped lines; the filled-in silence and the third repeat are left out
    assert text.splitlines() == ["[00:00:00 – 00:00:04] तो फाइनली 2027 इज ऑलमोस्ट हियर।",
                                 "[00:00:04 – 00:00:10] मैंने एक चीज नोटिस करी है।",
                                 "[00:00:20 – 00:00:22] हाँ", "[00:00:22 – 00:00:24] हाँ"]
    rec = json.loads((d / f"{name}.import.json").read_text(encoding="utf-8"))
    t = rec["transcription"]
    assert rec["kind"] == "TRANSCRIPT" and "automatic transcription" in rec["imported_by"]
    assert not t["checked_by_a_person"] and t["dropped_parts"] == 2 and len(t["unsure_parts"]) == 1
    assert t["media_sha256"] == out["sha256"]
    # nothing in the dossier changed; the Input Manager registers both files next
    nxt = c.get("/api/episodes/EP_0003/engine/plan").json()["next"]
    assert nxt["kind"] == "IM" and sorted(nxt["targets"]["files"]) == ["Original Transcript/" + name, "Source Media/talk.m4a"]
    media = c.get("/api/episodes/EP_0003/transcriptions").json()["media"]
    assert media == [{"file_name": "talk.m4a", "transcript": name}]
    # the same file again is refused unless asked for on purpose
    r = c.post("/api/episodes/EP_0003/transcriptions", json={"file_name": "talk.m4a"})
    assert r.status_code == 400 and "already transcribed" in r.json()["detail"]


def test_ti_package_says_it_is_a_machine_transcript(tx):
    from app.engine import packages
    c = tx["c"]
    c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes())
    wait(c)
    note = packages._machine_note("EP_0003", {"file_location": f"{EP3}/Original Transcript/talk - automatic transcript.txt"})
    assert "faster-whisper (large-v3)" in note and "no person has checked" in note and "00:00:04–00:00:10" in note


def test_engine_holds_registration_while_transcribing(tx, monkeypatch):
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "slow")
    c = tx["c"]
    c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes())
    time.sleep(1.5)
    plan = c.get("/api/episodes/EP_0003/engine/plan").json()
    assert plan["next"] is None and plan["gates"][0]["kind"] == "TRANSCRIBING"
    [j] = c.get("/api/episodes/EP_0003/transcriptions").json()["jobs"]
    assert j["status"] == "running" and j["message"].startswith("Writing down what is said: 0 of 2 minutes done")
    s = c.post(f"/api/transcriptions/{j['job_id']}/stop").json()
    assert s["status"] == "stopped"
    [j] = wait(c)
    assert j["status"] == "stopped"
    assert not list((tx["ws"] / EP3 / "Original Transcript").glob("*.txt"))
    assert c.get("/api/episodes/EP_0003/engine/plan").json()["gates"][0]["kind"] == "TRANSCRIPT"


def test_failures_are_explained_plainly(tx, monkeypatch):
    c = tx["c"]
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "offline")
    c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes())
    [j] = wait(c)
    assert j["status"] == "failed" and "couldn't be downloaded" in j["message"] and "huggingface" in j["detail"]
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "silent")
    c.post("/api/episodes/EP_0003/transcriptions", json={"file_name": "talk.m4a"})
    jobs = wait(c)
    assert jobs[-1]["status"] == "failed" and "heard no speech" in jobs[-1]["message"]
    assert c.post("/api/episodes/EP_0003/transcriptions", json={"file_name": "../../x.m4a"}).status_code == 400


def test_settings_switch_auto_off_and_pick_faster(tx):
    c = tx["c"]
    assert c.put("/api/settings", json={"transcription": {"quality": "medium"}}).status_code == 400
    s = c.put("/api/settings", json={"transcription": {"auto": False, "quality": "fast", "names": "Lavi, IMSuccess"}}).json()["settings"]
    assert s["transcription"] == {"auto": False, "quality": "fast", "names": "Lavi, IMSuccess", "episodes": {}}
    out = c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes()).json()
    assert "transcription_job" not in out
    assert c.get("/api/episodes/EP_0003/engine/plan").json()["gates"][0]["kind"] == "TRANSCRIPT"
    c.post("/api/episodes/EP_0003/transcriptions", json={"file_name": "talk.m4a"})
    [j] = wait(c)
    assert j["model"] == "large-v3-turbo"
    call = json.loads(tx["log"].read_text().splitlines()[-1])
    assert call["prompt"].endswith("Lavi, IMSuccess")


def test_not_set_up_says_what_to_do(tx, monkeypatch):
    monkeypatch.setenv("PB_TRANSCRIBE_ENGINE", "")
    monkeypatch.setattr(tx["t"], "engine", lambda: None)
    c = tx["c"]
    st = c.get("/api/transcription").json()
    assert not st["available"] and "isn't installed yet" in st["reason"]
    out = c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes()).json()
    assert "transcription_job" not in out
    g = c.get("/api/episodes/EP_0003/engine/plan").json()["gates"][0]
    assert g["kind"] == "TRANSCRIPT" and "isn't set up" in g["reason"]


def test_episode_choice_own_transcript_means_no_automatic_one(tx):
    c = tx["c"]
    assert c.get("/api/episodes/EP_0003/transcriptions").json()["choice"] == "auto"   # follows Settings
    assert c.put("/api/episodes/EP_0003/transcription-choice", json={"choice": "maybe"}).status_code == 400
    assert c.put("/api/episodes/EP_0003/transcription-choice", json={"choice": "own"}).json()["choice"] == "own"
    out = c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes()).json()
    assert "transcription_job" not in out
    g = c.get("/api/episodes/EP_0003/engine/plan").json()["gates"][0]
    assert g["kind"] == "TRANSCRIPT" and "chose to add" in g["reason"]
    # other episodes still follow Settings
    assert c.get("/api/episodes/EP_0002/transcriptions").json()["choice"] == "auto"
    # changing your mind with the audio already there starts it at once
    r = c.put("/api/episodes/EP_0003/transcription-choice", json={"choice": "auto"}).json()
    assert r["started"]
    [j] = wait(c)
    assert j["status"] == "done"


def test_your_own_transcript_stops_a_running_automatic_one(tx, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "slow")
    c = tx["c"]
    c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes())
    time.sleep(1)
    out = c.post("/api/episodes/EP_0003/media?name=mine.txt&kind=TRANSCRIPT", content="तो फाइनली।\n".encode()).json()
    assert "automatic transcription was stopped" in out["message"]
    [j] = wait(c)
    assert j["status"] == "stopped" and "your own transcript (mine.txt)" in j["message"]
    names = sorted(p.name for p in (tx["ws"] / EP3 / "Original Transcript").glob("*.txt"))
    assert names == ["mine.txt"]


def test_choosing_own_stops_a_running_one(tx, monkeypatch):
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "slow")
    c = tx["c"]
    c.post("/api/episodes/EP_0003/media?name=talk.m4a&kind=AUDIO", content=tx["audio"].read_bytes())
    time.sleep(1)
    assert c.put("/api/episodes/EP_0003/transcription-choice", json={"choice": "own"}).json()["stopped"]
    [j] = wait(c)
    assert j["status"] == "stopped" and "chose to add your own" in j["message"]
