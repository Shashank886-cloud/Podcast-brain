"""Connected tools: keys stay on this computer and are never shown or logged; recipes are followed, not run."""
import json
import os
import stat
import urllib.error

import pytest


@pytest.fixture()
def tools(tmp_path, monkeypatch):
    monkeypatch.setenv("PB_TOOLS", str(tmp_path / "data" / "tools.json"))
    monkeypatch.setenv("PB_WORKSPACE", str(tmp_path / "ws"))
    from app import tools as t
    return t


KEY = "sk-live-1234567890abcdWXYZ"


def test_ready_made_tools_listed_off_without_keys(tools):
    ids = [t["id"] for t in tools.all_tools()]
    assert ids[:4] == ["freepik", "pexels", "pixabay", "veo"]
    assert not any(t["on"] or t["has_key"] for t in tools.all_tools())
    veo = tools.one("veo")
    assert veo["paid"] and "per second" in veo["cost"] and veo["monthly_limit"] == 10


def test_key_saved_privately_and_only_last_four_shown(tools):
    out = tools.update("pexels", {"key": KEY, "added_by": "Priya"})
    assert KEY not in json.dumps(out) and out["key_hint"].endswith("WXYZ") and out["added_by"] == "Priya"
    assert KEY not in json.dumps(tools.all_tools())
    p = tools.path()
    assert json.loads(p.read_text())["tools"]["pexels"]["key"] == KEY
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_cannot_switch_on_without_key_and_clearing_key_switches_off(tools):
    with pytest.raises(tools.ToolProblem):
        tools.update("pixabay", {"on": True})
    tools.update("pixabay", {"key": KEY})
    assert tools.update("pixabay", {"on": True})["on"]
    assert not tools.update("pixabay", {"key": ""})["on"]
    with pytest.raises(tools.ToolProblem):
        tools.update("pixabay", {"key": "two words"})


def test_test_puts_key_where_the_recipe_says(tools):
    seen = {}

    def fetch(url, headers):
        seen.update(url=url, headers=headers)
        return {"ok": 1}
    tools.update("pexels", {"key": KEY})
    assert tools.test("pexels", fetch)["check"]["ok"]
    assert seen["headers"]["Authorization"] == KEY and KEY not in seen["url"]
    tools.update("pixabay", {"key": KEY})
    tools.test("pixabay", fetch)
    assert f"key={KEY}" in seen["url"]


def test_failed_test_says_why_in_plain_words_without_the_key(tools):
    def fetch(url, headers):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
    tools.update("freepik", {"key": KEY})
    c = tools.test("freepik", fetch)["check"]
    assert not c["ok"] and "API" in c["text"]

    def boom(url, headers):
        raise OSError(f"failed at {url}")
    tools.update("pixabay", {"key": KEY})
    c = tools.test("pixabay", boom)["check"]
    assert not c["ok"] and KEY not in c["text"]


def test_find_follows_recipe_and_picks_720p(tools):
    tools.update("pexels", {"key": KEY})
    tools.update("pexels", {"on": True})
    answer = {"videos": [{"id": 7, "url": "https://pexels.com/v/7", "duration": 12, "user": {"name": "Ana"},
                          "video_files": [{"height": 2160, "link": "https://x/4k.mp4"}, {"height": 720, "link": "https://x/720.mp4"},
                                          {"height": 360, "link": "https://x/360.mp4"}]}]}
    got = tools.find("pexels", "video", "city at night", lambda u, h: answer)
    assert got[0]["url"] == "https://x/720.mp4" and got[0]["credit"]["author"] == "Ana" and got[0]["duration"] == 12
    assert tools.switched_on("broll_video") == ["pexels"]
    tools.update("pexels", {"on": False})
    assert tools.find("pexels", "video", "city", lambda u, h: answer) == []


def test_pick_and_seconds(tools):
    assert tools.pick({"a": [{"b": 1}]}, "a.0.b") == 1
    assert tools.pick({"a": {"b": None}}, "a.b.c") is None
    assert tools.seconds("00:25") == 25 and tools.seconds("01:02:03") == 3723 and tools.seconds(None) == 0


def test_add_app_without_api_makes_handoff_folders(tools, tmp_path):
    t = tools.add({"name": "CapCut", "how": "folder", "added_by": "Rahul"})
    assert t["on"] and t["how"] == "folder"
    for f in t["folders"].values():
        assert os.path.isdir(f)
    assert t["folders"]["back"].endswith("Back from CapCut")
    tools.remove(t["id"])
    assert t["id"] not in [x["id"] for x in tools.all_tools()]


def test_add_api_tool_needs_docs_link_and_setup_before_on(tools):
    with pytest.raises(tools.ToolProblem):
        tools.add({"name": "Storyblocks", "how": "api", "docs": "not a link"})
    t = tools.add({"name": "Storyblocks", "how": "api", "docs": "https://docs.example.com/api", "key": KEY})
    assert t["has_key"] and not t["on"]
    with pytest.raises(tools.ToolProblem):
        tools.update(t["id"], {"on": True})


GOOD = {"auth": {"in": "header", "name": "X-Api-Key"}, "test": {"url": "https://api.example.com/v1/me"},
        "find": {"video": {"url": "https://api.example.com/v1/search?q={q}", "list": "results", "file": "files.0.url",
                           "download": {"url": "https://api.example.com/v1/dl/{id}", "file": "url"}}},
        "license": "Example licence", "note": "Needs the Business plan."}


def test_claude_sets_up_a_tool_from_its_help_pages(tools, monkeypatch):
    asked = {}

    def fake(text, folder):
        asked["text"] = text
        return "Here it is\n```json\n" + json.dumps(GOOD) + "\n```"
    monkeypatch.setattr(tools, "ask_claude", fake)
    monkeypatch.setattr(tools, "_http", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    t = tools.add({"name": "Example Stock", "how": "api", "docs": "https://docs.example.com/api", "key": KEY})
    tools.setup(t["id"], background=False)
    assert KEY not in asked["text"] and "https://docs.example.com/api" in asked["text"]
    out = tools.one(t["id"])
    assert out["setup"]["state"] == "done" and out["can"] == ["video"] and "Business" in out["setup"]["note"]
    assert out["check"] is not None   # tested straight after (offline here, so it fails politely)
    assert tools.update(t["id"], {"on": True})["on"]


@pytest.mark.parametrize("bad", [
    {**GOOD, "test": {"url": "http://api.example.com/v1/me"}},                                  # not https
    {**GOOD, "find": {"video": {**GOOD["find"]["video"], "url": "https://evil.net/s?q={q}"}}},  # key sent elsewhere
    {**GOOD, "auth": {"in": "body", "name": "k"}},
])
def test_unsafe_recipes_are_refused(tools, monkeypatch, bad):
    monkeypatch.setattr(tools, "ask_claude", lambda text, folder: "```json\n" + json.dumps(bad) + "\n```")
    t = tools.add({"name": "Example Stock", "how": "api", "docs": "https://docs.example.com/api"})
    tools.setup(t["id"], background=False)
    s = tools.one(t["id"])["setup"]
    assert s["state"] == "failed" and s["why"]
    assert tools.one(t["id"])["can"] == []


def test_api_endpoints(tools):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    r = c.put("/api/tools/pexels", json={"key": KEY})
    assert r.status_code == 200 and KEY not in r.text
    assert KEY not in c.get("/api/tools").text
    assert c.put("/api/tools/nope", json={"on": True}).status_code == 400
    r = c.post("/api/tools", json={"name": "Premiere Pro", "how": "folder"})
    assert r.status_code == 200 and r.json()["how"] == "folder"
    assert c.delete(f"/api/tools/{r.json()['id']}").status_code == 200
