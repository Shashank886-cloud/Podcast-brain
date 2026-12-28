"""Clips from a Google Drive link (app/clip_drive.py). Shashank, 2026-12-16: a place on the Clip covers page to add a
Google Drive link for new clips. These tests never go online: the folder page and the downloads are canned."""
import time
from pathlib import Path

import mock_drive
import pytest

FOLDER_PAGE = """<div class="flip-entries">
<div class="flip-entry" id="entry-1E8B46gM4xnzgjHFDsdJj" tabindex="0" role="link"><div class="flip-entry-info">
<a href="https://drive.google.com/file/d/1E8B46gM4xnzgjHFDsdJj/view"><div class="flip-entry-thumb"></div>
<div class="flip-entry-title">clip 7 .mp4</div></a></div></div></div>
<div class="flip-entry" id="entry-17CL7rGKYds4O7WmY" tabindex="0" role="link"><div class="flip-entry-info">
<a href="#"><div class="flip-entry-thumb"></div><div class="flip-entry-title">notes &amp; ideas.txt</div></a></div></div></div>
<div class="flip-entry" id="entry-100Nf7KO4Unr6XkR6" tabindex="0" role="link"><div class="flip-entry-info">
<a href="#"><div class="flip-entry-thumb"></div><div class="flip-entry-title">clip 9.mov</div></a></div></div></div>
</div>"""


@pytest.fixture()
def cd(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "Podcast Brain").mkdir(parents=True)
    monkeypatch.setenv("PB_WORKSPACE", str(ws))
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PB_TOOLS", str(tmp_path / "tools.json"))
    monkeypatch.setenv("PB_DOWNLOAD_STAGING", str(tmp_path / "staging"))
    from app import clip_drive, drive

    class Page:
        status_code, url, text = 200, "https://drive.google.com/embeddedfolderview", FOLDER_PAGE
    monkeypatch.setattr(clip_drive.requests, "get", lambda *a, **k: Page())
    fetched = []

    def download(job_id, file_id):
        fetched.append(file_id)
        part = drive.staging_dir() / f"{file_id}.part"
        part.write_bytes(b"video " + file_id.encode())
        return part, f"drive_{file_id}"
    monkeypatch.setattr(drive, "_download", download)
    monkeypatch.setattr(drive, "ffprobe", lambda p: {"streams": [{"codec_type": "video"}]})
    clip_drive._state.update(status="idle", message="")
    clip_drive.fetched = fetched
    yield clip_drive
    clip_drive._cancel.set()                            # no import outlives its test
    for j in drive.jobs_for("clip-covers"):
        drive.cancel(j["job_id"])
    wait_for(lambda: clip_drive._state["status"] != "working")


def test_without_a_workspace_of_its_own_a_test_never_reaches_the_real_one():
    from app import config
    assert config.workspace_root() != (config.ROOT / "workspace" / "Podcast_Brain_Workspace").resolve()


def test_links_to_a_folder_or_a_file_are_understood(cd):
    assert cd.parse("https://drive.google.com/drive/folders/1A_UuM7Zp_7F6fLa3LKRyTRp4IXaaA0us") == ("folder", "1A_UuM7Zp_7F6fLa3LKRyTRp4IXaaA0us")
    assert cd.parse("drive.google.com/file/d/1E8B46gM4xnzgjHFDsdJj-nv/view?usp=sharing") == ("file", "1E8B46gM4xnzgjHFDsdJj-nv")
    for bad in ("", "https://example.com/clip.mp4", "https://docs.google.com/document/d/abcdefghijkl/edit"):
        with pytest.raises(cd.cc.CoverProblem):
            cd.parse(bad)


def test_a_folder_brings_in_only_its_videos_and_only_once(cd):
    assert cd.list_folder("1A_UuM7Zp_7F6fLa3L") == [("1E8B46gM4xnzgjHFDsdJj", "clip 7 .mp4"), ("100Nf7KO4Unr6XkR6", "clip 9.mov")]
    cd.cc.set_settings(makes="youtube")
    cd.start("https://drive.google.com/drive/folders/1A_UuM7Zp_7F6fLa3L", background=False)
    s = cd.state()
    assert s["status"] == "done" and "2 new clips" in s["message"], s
    names = sorted(p.name for p in cd.cc.inbox().iterdir())
    assert names == ["clip 7 .mp4", "clip 9.mov"]
    clips = cd.cc.load()["clips"]
    assert len(clips) == 2 and all(c["makes"] == "youtube" for c in clips)     # the page's choice for new clips
    cd.start("https://drive.google.com/drive/folders/1A_UuM7Zp_7F6fLa3L", background=False)
    assert cd.state()["status"] == "done" and "Nothing new" in cd.state()["message"]
    assert cd.fetched == ["1E8B46gM4xnzgjHFDsdJj", "100Nf7KO4Unr6XkR6"]           # nothing downloaded twice


def test_a_file_that_isnt_a_video_is_left_out(cd, monkeypatch):
    from app import drive
    monkeypatch.setattr(drive, "ffprobe", lambda p: None)
    cd.start("https://drive.google.com/file/d/1E8B46gM4xnzgjHFDsdJj/view", background=False)
    s = cd.state()
    assert s["status"] == "failed" and "isn't a video" in s["message"]
    assert not list(cd.cc.inbox().iterdir())


def test_a_clip_already_on_the_page_is_not_kept_twice(cd):
    """A link to a clip that's already on the page downloads, is recognised by its content, and leaves no copy."""
    cd.start("https://drive.google.com/file/d/1E8B46gM4xnzgjHFDsdJj/view", background=False)
    assert len(cd.cc.load()["clips"]) == 1, cd.state()
    st = cd.cc.load()
    st["settings"]["drive_ids"] = []                    # as if it came from somewhere else first
    cd.cc.save(st)
    cd.start("https://drive.google.com/file/d/1E8B46gM4xnzgjHFDsdJj/view", background=False)
    assert "already on the page" in cd.state()["message"]
    assert len(list(cd.cc.inbox().iterdir())) == 1 and len(cd.cc.load()["clips"]) == 1


# ---- Cancel (Shashank, 2026-12-28: "there should be a cancel button in the sectin where we uploda clips from google drive")

FOLDER = "https://drive.google.com/drive/folders/1A_UuM7Zp_7F6fLa3L"
FIRST, SECOND = "1E8B46gM4xnzgjHFDsdJj", "100Nf7KO4Unr6XkR6"


def wait_for(ok, seconds=20):
    end = time.monotonic() + seconds
    while not ok() and time.monotonic() < end:
        time.sleep(0.02)
    assert ok()


@pytest.fixture()
def live(tmp_path, monkeypatch, request):
    """The real download, from a local stand-in for Drive that sends the second clip slowly."""
    from app import drive
    real = drive._download
    cd = request.getfixturevalue("cd")
    monkeypatch.setattr(drive, "_download", real)
    srv, base = mock_drive.serve()
    monkeypatch.setenv("PB_DRIVE_BASE", base)
    for fid, name, how in ((FIRST, "clip7.mp4", "normal"), (SECOND, "clip9.mov", "slow")):
        monkeypatch.setitem(mock_drive.FILES, fid, (name, fid.encode() + b"0" * (12 << 20)))
        monkeypatch.setitem(mock_drive.SCENARIO, fid, how)
    yield cd
    cd.cancel()
    srv.shutdown()


def test_cancel_stops_the_download_and_keeps_the_clips_already_in(live):
    from app import drive
    live.start(FOLDER)
    wait_for(lambda: live.state()["done"] == 1 and live.state()["bytes"] > 0)
    s = live.cancel()["drive"]
    assert s["status"] == "working" and s["cancelling"] and "Cancelling" in s["message"]
    wait_for(lambda: live.state()["status"] == "cancelled")
    s = live.state()
    assert "1 clip" in s["message"] and "kept" in s["message"] and not s["cancelling"], s
    assert [p.name for p in live.cc.inbox().iterdir()] == ["clip 7 .mp4"] and len(live.cc.load()["clips"]) == 1
    assert not list(drive.staging_dir().iterdir()) and not drive.jobs_for("clip-covers")   # no half clip left behind

    mock_drive.SCENARIO[SECOND] = "normal"              # the same link again brings only the clip that didn't come in
    live.start(FOLDER, background=False)
    assert live.state()["status"] == "done" and len(live.cc.load()["clips"]) == 2, live.state()


def test_cancel_works_while_waiting_to_try_again(live, monkeypatch):
    from app import drive

    def down(*a):
        raise ConnectionError("no internet")
    monkeypatch.setattr(drive, "_open", down)
    live.start(FOLDER)
    wait_for(lambda: drive.jobs_for("clip-covers") and drive.jobs_for("clip-covers")[0]["retries"] >= 2)   # a 4 second wait
    live.cancel()
    wait_for(lambda: live.state()["status"] == "cancelled", 2)
    assert "No clips were added" in live.state()["message"]


def test_cancel_with_nothing_coming_in_changes_nothing(cd):
    assert cd.cancel()["drive"]["status"] == "idle"
    cd.start(FOLDER, background=False)                  # and doesn't stop the next one
    assert cd.state()["status"] == "done"
    assert cd.cancel()["drive"]["status"] == "done"
