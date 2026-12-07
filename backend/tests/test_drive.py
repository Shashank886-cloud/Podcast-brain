"""Google Drive import, against a mock Drive server on a fresh scratch copy of the workspace."""
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

import mock_drive
from conftest import REAL_WS

EP = "EP_0001"


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    ff = shutil.which("ffmpeg")
    assert ff, "ffmpeg is needed for these tests"
    v, a = d / "ep.mp4", d / "ep.m4a"
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=25", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=2", "-shortest", "-pix_fmt", "yuv420p", str(v)], check=True)
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(a)], check=True)
    return {"video": v.read_bytes(), "audio": a.read_bytes()}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    ws = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, ws, ignore=shutil.ignore_patterns("__pycache__"))
    srv, base = mock_drive.serve()
    monkeypatch.setenv("PB_WORKSPACE", str(ws))
    monkeypatch.setenv("PB_DRIVE_BASE", base)
    monkeypatch.setenv("PB_DOWNLOAD_STAGING", str(tmp_path / "staging"))
    from app import drive
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    mock_drive.FILES.clear(); mock_drive.SCENARIO.clear(); mock_drive.HITS.clear()
    from app.main import app
    yield {"ws": ws, "client": TestClient(app), "drive": drive}
    srv.shutdown()


def link(fid):
    return f"https://drive.google.com/file/d/{fid}/view?usp=sharing"


def run(env, fid, kind):
    j = env["drive"].start(EP, link(fid), kind, background=False)
    return j


def media_dir(env):
    return env["ws"] / "Podcast Brain/Episode Workspaces" / EP / "Source Media"


@pytest.mark.parametrize("url", [
    "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view",
    "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing",
    "https://drive.google.com/open?id=1AbCdEfGhIjKlMnOp",
    "https://drive.google.com/uc?id=1AbCdEfGhIjKlMnOp&export=download",
    "drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=drive_link",
])
def test_links_accepted(url):
    from app.drive import parse_link
    assert parse_link(url) == "1AbCdEfGhIjKlMnOp"


@pytest.mark.parametrize("url, words", [
    ("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp?usp=sharing", "not the folder"),
    ("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit", "Download it as a file first"),
    ("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOp/edit", "Download it as a file first"),
    ("https://example.com/file.mp4", "isn't a Google Drive link"),
])
def test_links_rejected(url, words):
    from app.drive import ImportProblem, parse_link
    with pytest.raises(ImportProblem, match=words):
        parse_link(url)


def test_normal_video_import_checks_and_checkpoints(env, media):
    mock_drive.FILES["VIDEOFILE001"] = ("Ritu Episode.mp4", media["video"])
    mock_drive.SCENARIO["VIDEOFILE001"] = "normal"
    rev_before = json.loads((env["ws"] / "WORKSPACE_MANIFEST.json").read_text())["revision"]
    j = run(env, "VIDEOFILE001", "VIDEO")
    assert j["status"] == "done", j["message"]
    r = j["result"]
    assert r["file_name"] == "Ritu Episode.mp4"
    assert (media_dir(env) / "Ritu Episode.mp4").read_bytes() == media["video"]
    assert r["technical_metadata"]["video_codec"] and r["technical_metadata"]["width"] == 320
    assert r["technical_metadata"]["frame_rate"] == 25 and 1.5 < r["technical_metadata"]["duration_seconds"] < 2.5
    assert (media_dir(env) / "Ritu Episode.mp4.ffprobe.json").exists()
    rec = json.loads((media_dir(env) / "Ritu Episode.mp4.import.json").read_text())
    assert rec["source_location"] == link("VIDEOFILE001") and len(rec["sha256"]) == 64
    m = json.loads((env["ws"] / "WORKSPACE_MANIFEST.json").read_text())
    assert m["revision"] == rev_before + 1 and "Source Media/Ritu Episode.mp4" in "".join(m["files"])
    # the EID is never written by an import
    assert m["episodes"][EP]["eid_version"] == 21
    # importing the same file again adds nothing
    again = run(env, "VIDEOFILE001", "VIDEO")
    assert again["status"] == "done" and again["result"]["duplicate"]


def test_large_file_confirmation_page(env, media):
    mock_drive.FILES["BIGFILE00001"] = ("big.m4a", media["audio"])
    mock_drive.SCENARIO["BIGFILE00001"] = "confirm"
    j = run(env, "BIGFILE00001", "AUDIO")
    assert j["status"] == "done", j["message"]
    assert j["result"]["technical_metadata"]["audio_codec"]
    assert mock_drive.HITS["BIGFILE00001"] == 2


def test_interrupted_download_resumes(env, media):
    mock_drive.FILES["FLAKYFILE001"] = ("flaky.mp4", media["video"])
    mock_drive.SCENARIO["FLAKYFILE001"] = "flaky"
    j = run(env, "FLAKYFILE001", "VIDEO")
    assert j["status"] == "done", j["message"]
    assert (media_dir(env) / "flaky.mp4").read_bytes() == media["video"]
    assert j["retries"] == 1


@pytest.mark.parametrize("scenario, words", [
    ("not_shared", "Anyone with the link"),
    ("quota", "too many people downloaded"),
    ("html_body", "web page instead of the file"),
    ("missing", "doesn't exist"),
])
def test_failures_explained_and_nothing_stored(env, scenario, words):
    mock_drive.FILES["FAILFILE0001"] = ("x.mp4", b"")
    mock_drive.SCENARIO["FAILFILE0001"] = scenario
    j = run(env, "FAILFILE0001", "VIDEO")
    assert j["status"] == "failed" and words in j["message"]
    assert list(media_dir(env).iterdir()) == []


def test_not_media_rejected(env):
    mock_drive.FILES["NOTMEDIA0001"] = ("episode.mp4", b"just some notes, not a video\n" * 50)
    mock_drive.SCENARIO["NOTMEDIA0001"] = "normal"
    j = run(env, "NOTMEDIA0001", "VIDEO")
    assert j["status"] == "failed" and "doesn't look like a video file" in j["message"]
    assert list(media_dir(env).iterdir()) == []


def test_audio_given_as_video_rejected(env, media):
    mock_drive.FILES["AUDIOASVID01"] = ("talk.m4a", media["audio"])
    mock_drive.SCENARIO["AUDIOASVID01"] = "normal"
    j = run(env, "AUDIOASVID01", "VIDEO")
    assert j["status"] == "failed" and "import it as episode audio" in j["message"]


def test_transcript_import_keeps_devanagari(env):
    text = "तो फाइनली 2027 इज ऑलमोस्ट हियर।\nHimeesh: welcome\n".encode()
    mock_drive.FILES["TRANSCRIPT01"] = ("transcript.txt", text)
    mock_drive.SCENARIO["TRANSCRIPT01"] = "normal"
    j = run(env, "TRANSCRIPT01", "TRANSCRIPT")
    assert j["status"] == "done", j["message"]
    p = env["ws"] / "Podcast Brain/Episode Workspaces" / EP / "Original Transcript/transcript.txt"
    assert p.read_bytes() == text


def test_api_rejects_folder_link(env):
    r = env["client"].post(f"/api/episodes/{EP}/imports", json={"url": "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp", "kind": "VIDEO"})
    assert r.status_code == 400 and "not the folder" in r.json()["detail"]
