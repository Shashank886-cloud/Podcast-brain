"""Clips from a Google Drive link (app/clip_drive.py). Shashank, 2026-12-16: a place on the Clip covers page to add a
Google Drive link for new clips. These tests never go online: the folder page and the downloads are canned."""
from pathlib import Path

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
    return clip_drive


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
