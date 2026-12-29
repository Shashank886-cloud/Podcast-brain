"""The team's setup file (installer/build.py): what may be in it, and what must never be."""
import importlib.util
import json
import re
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pb_build", ROOT / "installer" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def _covers(tmp_path):
    src = tmp_path / "Clip Covers"
    for person, name in (("Himeesh", "clip 7 at 0m02.5s.jpg"), ("A Guest", "clip 7 at 0m09.0s.jpg")):
        (src / "People Photos" / person / "From clips").mkdir(parents=True)
        (src / "People Photos" / person / "From clips" / name).write_bytes(person.encode())
    build.write(src / "learned.json", {"choices": [{"id": "c1", "clip": "clip 7", "what": "picked SECRET WORDS"}], "deleted": [], "learned_at": "x",
                                       "preferences": [{"id": "p1", "text": "Prefer questions", "about": "texts", "by": "bot", "on": None, "evidence": ["c1", "c2"], "at": "x"}]})
    build.write(src / "Faces" / "Himeesh.json", {"name": "Himeesh"})
    build.write(src / "Faces" / "A Guest.json", {"name": "A Guest"})
    still = {"clip": "abc", "name": "clip 7", "guest": "Guest of clip 7", "t": 2.5}
    build.write(src / "covers.json", {"drawn": 20, "settings": {"style": "Blueprint", "drive_ids": ["private"], "inbox": "C:\\private"}, "clips": [{"id": "private"}], "photos": {
        "h": {"person": "Himeesh", "file": "People Photos\\Himeesh\\From clips\\clip 7 at 0m02.5s.jpg", "expression": "calm", "still": still},
        "g": {"person": "A Guest", "file": "People Photos\\A Guest\\From clips\\clip 7 at 0m09.0s.jpg", "expression": "calm", "still": still}}})
    return src


def test_only_what_it_learned_and_the_host_go_along(tmp_path):
    out = tmp_path / "out"
    build.clip_covers(_covers(tmp_path), out, "Himeesh", "Some Guest")
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "Faces/Himeesh.json", "People Photos/Himeesh/From clips/Himeesh 001.jpg", "covers.json", "learned.json"]
    everything = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.json"))
    assert "SECRET" not in everything and "private" not in everything and "A Guest" not in everything and "clip 7" not in everything
    from app import clip_covers_learning
    prefs = json.loads((out / "learned.json").read_text(encoding="utf-8"))["preferences"]
    assert [clip_covers_learning.used(p) for p in prefs] == [True]          # still in use there


@pytest.mark.parametrize("name,text", [("app/x.txt", "key AIza" + "a" * 35), ("app/clip.mp4", "x"), ("app/.git/config", "x"), ("w/EP_0001/a.json", "{}")])
def test_the_build_stops_at_anything_private(tmp_path, name, text):
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).write_text(text)
    with pytest.raises(SystemExit):
        build.check(tmp_path)


def test_a_script_with_a_zip_behind_it(tmp_path):
    (tmp_path / "in" / "Episode Workspaces").mkdir(parents=True)
    (tmp_path / "in" / "a.txt").write_text("hello")
    (tmp_path / "x.cmd").write_bytes(build.pack(tmp_path / "in"))
    raw = (tmp_path / "x.cmd").read_bytes()
    script = raw[:raw.index(b"PK\x03\x04")]
    assert script.startswith(b"@echo off\r\n") and script.endswith(b"exit /b %PB_E%\r\n") and not re.search(rb"[^\r]\n", script)
    assert zipfile.ZipFile(tmp_path / "x.cmd").read("a.txt") == b"hello"
    assert zipfile.ZipFile(tmp_path / "x.cmd").getinfo("Episode Workspaces/").is_dir()          # empty folders come along


def test_the_scripts_are_plain_ascii():
    for f in ("installer/install.ps1", "installer/Flow Login.cmd", "start.ps1", "Start Podcast Brain.cmd"):
        assert (ROOT / f).read_bytes().isascii(), f
