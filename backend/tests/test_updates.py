"""Updates of the team's copies (app/updates.py): found by themselves, accepted only with Shashank's signature, never in the middle of work."""
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pb_build", ROOT / "installer" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
NEW = 202701021200


@pytest.fixture()
def up(tmp_path, monkeypatch):
    (tmp_path / "ws" / "Podcast Brain").mkdir(parents=True)
    for k, v in {"PB_WORKSPACE": "ws", "PB_SETTINGS": "settings.json", "PB_TOOLS": "tools.json", "PB_DOWNLOAD_STAGING": "staging",
                 "PB_INSTALLED": "installed.json", "PB_UPDATES_DIR": "updates", "PB_RUNS_DIR": "runs"}.items():
        monkeypatch.setenv(k, str(tmp_path / v))
    from app import clip_drive, drive, updates
    key = build.new_key(tmp_path / "key.pem")
    build.write(tmp_path / "installed.json", {"version": "1 January 2027", "build": 202701011200, "updates": "folder", "key": key})
    shelf: dict[str, tuple[str, bytes]] = {}
    fetched = []

    def download(job_id, fid):
        fetched.append(fid)
        p = drive.staging_dir() / f"{fid}.part"
        p.write_bytes(shelf[fid][1])
        return p, shelf[fid][0]
    monkeypatch.setattr(drive, "_download", download)
    monkeypatch.setattr(clip_drive, "folder_files", lambda f: [(i, n) for i, (n, _) in shelf.items()])
    for name, value in {"_ready": None, "_refused": set(), "_installing": False}.items():
        monkeypatch.setattr(updates, name, value)
    launched = []
    monkeypatch.setattr(updates, "_launch", launched.append)
    monkeypatch.setattr(updates, "_close", lambda: None)

    def put(fid, number=NEW, key_file=tmp_path / "key.pem", said=None):
        (tmp_path / "in").mkdir(exist_ok=True)
        (tmp_path / "in" / "install.ps1").write_text("new")
        k = build.new_key(tmp_path / f"{fid}.pem") if key_file is None else key
        shelf[fid] = (f"Podcast Brain update {number}.zip", build.update(
            build.pack(tmp_path / "in", ""), {"build": said or number, "version": f"v{number}"}, ["Better texts"], key_file or tmp_path / f"{fid}.pem", k))
    updates.put, updates.shelf, updates.fetched, updates.launched = put, shelf, fetched, launched
    return updates


def test_a_signed_update_is_offered_and_goes_in_only_when_asked(up):
    up.put("older", 202612010000)
    up.put("a")
    up.shelf["note"] = ("read me.txt", b"x")
    up.check()
    assert up.status()["available"] == {"build": NEW, "version": f"v{NEW}", "notes": ["Better texts"]} and up.fetched == ["a"] and not up.launched
    up.check()
    assert up.fetched == ["a"]                          # it is here already
    up.install()
    assert (up.launched[0] / "install.ps1").read_text() == "new" and up.status()["installing"]


def test_somebody_elses_update_is_ignored(up):
    up.put("stranger", key_file=None)
    up.check()
    up.check()
    assert up.status()["available"] is None and up.fetched == ["stranger"]
    with pytest.raises(up.UpdateProblem):
        up.install()


def test_a_changed_or_an_old_update_is_ignored(up, tmp_path):
    up.put("a")
    name, raw = up.shelf["a"]
    (tmp_path / "x.zip").write_bytes(raw)
    with zipfile.ZipFile(tmp_path / "x.zip") as z, zipfile.ZipFile(tmp_path / "y.zip", "w") as y:
        for n in ("update.json", "update.sig"):
            y.writestr(n, z.read(n))
        y.writestr("payload.zip", b"something else")
    up.shelf["a"] = (name, (tmp_path / "y.zip").read_bytes())
    up.put("renamed", NEW + 1, said=202612010000)       # really signed, but an old one under a new name
    up.shelf["junk"] = (f"Podcast Brain update {NEW + 2}.zip", b"not a zip")
    up.check()
    assert up.status()["available"] is None and set(up.fetched) == {"a", "renamed", "junk"}


def test_it_waits_while_podcast_brain_works(up, monkeypatch):
    up.put("a")
    up.check()
    monkeypatch.setattr(up.clip_covers, "busy", lambda: {"id": "c"})
    with pytest.raises(up.UpdateProblem, match="Thumbnails are being made"):
        up.install()
    assert not up.launched


def test_it_waits_while_the_carousel_engine_works(up, monkeypatch):
    up.put("a")
    up.check()
    monkeypatch.setitem(up.carousels._worker, "at", "c1")
    with pytest.raises(up.UpdateProblem, match="Carousel Engine is working"):
        up.install()
    assert not up.launched
    monkeypatch.setitem(up.carousels._worker, "at", None)
    assert up.working() is None


def test_off_on_a_computer_without_the_setup_file(up, tmp_path):
    (tmp_path / "installed.json").unlink()
    up.check()
    assert up.status() == {"on": False, "build": None, "version": None, "available": None, "installing": False} and not up.fetched


def test_every_file_of_a_shared_folder(monkeypatch):
    from app import clip_drive
    from test_clip_drive import FOLDER_PAGE
    monkeypatch.setattr(clip_drive, "folder_page", lambda f: FOLDER_PAGE)
    assert [n for _, n in clip_drive.folder_files("x")] == ["clip 7 .mp4", "notes & ideas.txt", "clip 9.mov"]
