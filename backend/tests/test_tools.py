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
    monkeypatch.setenv("FLOW_MCP_HOME", str(tmp_path / ".flow-mcp"))       # never the real Flow windows of this computer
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


# ------------------------------------------------------------------ stage 2: reels use the switched-on tools

def test_download_url_asks_the_tool_with_the_key(tools):
    tools.update("freepik", {"key": KEY})
    seen = {}

    def fetch(url, headers):
        seen.update(url=url, headers=headers)
        return {"data": {"url": "https://cdn.example.com/clip.mp4"}}
    c = {"source": "freepik", "id": "42", "download": tools.PRESETS["freepik"]["recipe"]["find"]["video"]["download"]}
    assert tools.download_url("freepik", c, fetch) == "https://cdn.example.com/clip.mp4"
    assert seen["url"].endswith("/v1/videos/42/download") and seen["headers"]["x-magnific-api-key"] == KEY


def _veo_on(tools, limit=10):
    tools.update("veo", {"key": KEY, "monthly_limit": limit})
    tools.update("veo", {"on": True})


def fake_google(calls):
    def http(method, url, headers, body):
        calls.append((method, url, body))
        assert headers["x-goog-api-key"] == KEY
        if url.endswith(":predictLongRunning"):
            return {"name": "models/veo/operations/abc", "done": False}
        if url.endswith("operations/abc"):
            return {"name": "models/veo/operations/abc", "done": True,
                    "response": {"generateVideoResponse": {"generatedSamples": [{"video": {"uri": "https://generativelanguage.googleapis.com/f/1:download"}}]}}}
        return {"bytes": b"\0" * 5000}
    return http


def test_veo_makes_a_clip_and_counts_the_cost(tools, tmp_path):
    _veo_on(tools)
    calls = []
    got = tools.make_video("veo", "a cassette player on a desk", 3.2, tmp_path / "m.mp4", http=fake_google(calls), poll_s=0)
    assert got["seconds"] == 4 and got["cost"] == 0.6 and (tmp_path / "m.mp4").exists()
    body = calls[0][2]
    assert body["parameters"]["durationSeconds"] == "4" and "cassette" in body["instances"][0]["prompt"]
    assert tools.one("veo")["spent"] == 0.6


def test_veo_stops_at_the_monthly_limit_and_when_off(tools, tmp_path):
    _veo_on(tools, limit=1)
    calls = []
    assert tools.make_video("veo", "city", 4, tmp_path / "a.mp4", http=fake_google(calls), poll_s=0)
    assert tools.make_video("veo", "city", 4, tmp_path / "b.mp4", http=fake_google(calls), poll_s=0) is None  # 0.6 + 0.6 > 1
    tools.update("veo", {"on": False, "monthly_limit": 100})
    assert tools.make_video("veo", "city", 4, tmp_path / "c.mp4", http=fake_google(calls), poll_s=0) is None
    assert sum(1 for c in calls if c[1].endswith(":predictLongRunning")) == 1


def test_reel_broll_uses_tools_between_library_and_commons(tools, monkeypatch):
    from app import reel_broll
    tools.update("pexels", {"key": KEY})
    tools.update("pexels", {"on": True})
    capcut = tools.add({"name": "CapCut", "how": "folder", "uses": ["broll_video"]})
    (tools.folders("CapCut")["back"] / "city-night.mp4").write_bytes(b"x")

    def fetch_tool(url, headers):
        if "/videos/search" in url:
            return {"videos": [{"id": 1, "url": "https://pexels.com/v/1", "user": {"name": "Ana"}, "duration": 9,
                                "video_files": [{"height": 720, "link": "https://x/720.mp4"}]}]}
        return {"photos": []}
    monkeypatch.setattr(tools, "get_json", lambda url, recipe, key, fetch=None: fetch_tool(url, {}))
    monkeypatch.setattr(reel_broll, "from_commons", lambda q, want="video", fetch=None: [{"source": "commons", "type": want, "url": "https://c/" + want}])
    m = {"kind": "stock", "search": "city night", "words": ""}
    got = reel_broll.candidates(m)
    assert [c["source"] for c in got] == ["library", "pexels", "commons", "commons"]
    assert got[0]["credit"]["author"] == "your CapCut folder" and got[1]["credit"]["author"] == "Ana"
    tools.remove(capcut["id"])


def test_broken_tool_never_stops_the_reel(tools, monkeypatch):
    from app import reel_broll
    tools.update("pixabay", {"key": KEY})
    tools.update("pixabay", {"on": True})
    monkeypatch.setattr(tools, "find", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(reel_broll, "from_commons", lambda q, want="video", fetch=None: [])
    assert reel_broll.candidates({"kind": "stock", "search": "city", "words": ""}) == []


def test_ai_clip_fills_a_moment_nothing_else_could_and_is_made_once(tools, monkeypatch, tmp_path):
    from app import reel_broll
    _veo_on(tools)
    n = {"made": 0}

    def make(tid, prompt, need, dest, **k):
        n["made"] += 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"\0" * 5000)
        return {"file": dest, "seconds": 4, "cost": 0.6}
    monkeypatch.setattr(tools, "make_video", make)
    monkeypatch.setattr(reel_broll, "_thumb", lambda f, d: None)
    m = {"n": 1, "kind": "stock", "from_s": 1.0, "to_s": 4.0, "search": "old radio", "candidates": []}
    reel_broll.settle(m, tmp_path)
    assert m["status"] == "made" and "AI-made" in m["credit"]["license"] and n["made"] == 1
    reel_broll.settle(m, tmp_path)   # a remake or swap reuses the clip
    assert m["status"] == "made" and n["made"] == 1


def test_free_ai_pictures_from_cloudflare_and_the_backup(tools, tmp_path):
    """Shashank (2026-12-15): "find a free model". Cloudflare's free FLUX pictures take "account id:token"; only the
    token goes in the header and only the account id in the address. Pollinations needs no key but starts off."""
    import base64
    assert tools.switched_on("ai_image") == []                      # nothing is on, the backup included
    with pytest.raises(tools.ToolProblem):
        tools.update("cloudflare", {"on": True})                     # a key first
    tools.update("cloudflare", {"key": "acct123:tok-secret-9999"})
    tools.update("cloudflare", {"on": True})
    seen = {}

    def http(method, url, headers, body):
        seen.update(method=method, url=url, headers=headers, body=body)
        return {"result": {"image": base64.b64encode(b"x" * 6000).decode()}}
    got = tools.make_image("cloudflare", "an hourglass", tmp_path / "a.jpg", "1:1", http=http)
    assert got and got["cost"] == 0 and (tmp_path / "a.jpg").stat().st_size == 6000
    assert "/accounts/acct123/ai/run/@cf/black-forest-labs/flux-1-schnell" in seen["url"]
    assert "tok-secret" not in json.dumps(seen) and "no recognisable real person" in seen["body"]["prompt"]
    tools.update("pollinations", {"on": True})                       # no key needed
    assert tools.switched_on("ai_image") == ["cloudflare", "pollinations"]
    got = tools.make_image("pollinations", "an hourglass", tmp_path / "b.jpg", "1:1", http=lambda *a: b"y" * 6000)
    assert got and (tmp_path / "b.jpg").exists()


def test_a_cloudflare_token_on_its_own_finds_its_account(tools):
    """The Account ID step confused him (2026-12-16): a token pasted alone works, its one account looked up."""
    tools.update("cloudflare", {"key": "just-a-token"})
    one = {"result": [{"id": "acc123"}], "success": True}
    out = tools.test("cloudflare", fetch=lambda u, h: one)
    assert out["check"]["ok"], out["check"]
    out = tools.test("cloudflare", fetch=lambda u, h: {"result": [], "success": True})
    assert not out["check"]["ok"] and "Account ID" in out["check"]["text"]


# ------------------------------------------------------------------ Google Flow (through flow-mcp on this Mac)

def fake_flow(calls, credits=12, status="done", tmp=None):
    def call(method, body, timeout):
        calls.append((method, body))
        if method == "generate":
            return {"jobs": [{"id": "j1", "status": "queued", "files": []}]}
        if method == "wait":
            f = tmp / "scene-01.mp4"
            f.write_bytes(b"\0" * 5000)
            return {"finished": True, "jobs": [{"id": "j1", "status": status, "credits": credits, "files": [str(f)] if status == "done" else []}]}
        if method == "status":
            return {"flow": {"signedIn": True, "inProject": True}}
        return {}
    return call


@pytest.fixture()
def flow_installed(tmp_path, monkeypatch):
    d = tmp_path / "flow-mcp" / "dist"
    d.mkdir(parents=True)
    (d / "server.js").write_text("")
    (d / "core.js").write_text("")
    monkeypatch.setenv("PB_FLOW_MCP", str(tmp_path / "flow-mcp"))


def test_flow_listed_off_with_daily_credit_limit_and_needs_no_key(tools):
    f = tools.one("flow")
    assert f["how"] == "flow" and f["credits"] and not f["on"] and not f["paid"]
    assert f["daily_limit"] == 50 and f["max_per_clip"] == 15 and f["spent_today"] == 0 and "before making it" in f["cost"]


def test_flow_cannot_be_switched_on_until_flow_mcp_is_installed(tools, tmp_path, monkeypatch, flow_installed):
    monkeypatch.setenv("PB_FLOW_MCP", str(tmp_path / "nowhere"))
    with pytest.raises(tools.ToolProblem):
        tools.update("flow", {"on": True})
    monkeypatch.setenv("PB_FLOW_MCP", str(tmp_path / "flow-mcp"))
    assert tools.update("flow", {"on": True})["on"]


def test_flow_makes_a_clip_capped_and_counts_todays_credits(tools, tmp_path, flow_installed):
    tools.update("flow", {"on": True})
    calls = []
    got = tools.make_video("flow", "an old radio on a shelf", 3.2, tmp_path / "m.mp4", http=fake_flow(calls, tmp=tmp_path))
    assert got and got["seconds"] == 4 and got["cost_text"] == "12 Flow credits" and (tmp_path / "m.mp4").exists()
    scene = calls[0][1]["scenes"][0]
    assert scene["max_credits"] == 15 and scene["duration"] == 4 and scene["resolution"] == "720p" and "radio" in scene["prompt"]
    assert tools.one("flow")["spent_today"] == 12


def test_flow_never_asks_past_the_daily_limit(tools, tmp_path, flow_installed):
    tools.update("flow", {"on": True, "daily_limit": 20, "max_per_clip": 15})
    calls = []
    assert tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=fake_flow(calls, credits=12, tmp=tmp_path))
    assert tools.make_video("flow", "city", 4, tmp_path / "b.mp4", http=fake_flow(calls, credits=8, tmp=tmp_path))
    gens = [b for m, b in calls if m == "generate"]
    assert gens[1]["scenes"][0]["max_credits"] == 8          # only 8 left of today's 20
    assert tools.make_video("flow", "city", 4, tmp_path / "c.mp4", http=fake_flow(calls, tmp=tmp_path)) is None
    assert len([m for m, _ in calls if m == "generate"]) == 2   # nothing left today: Flow isn't even asked


def test_flow_failure_or_off_gives_nothing_and_spends_nothing(tools, tmp_path, flow_installed):
    calls = []
    assert tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=fake_flow(calls, tmp=tmp_path)) is None  # off
    tools.update("flow", {"on": True})
    assert tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=fake_flow(calls, status="failed", tmp=tmp_path)) is None
    assert tools.one("flow")["spent_today"] == 0


def test_flow_tried_before_paid_veo(tools, flow_installed):
    _veo_on(tools)
    tools.update("flow", {"on": True})
    assert tools.switched_on("ai_video") == ["flow", "veo"]


def test_flow_check_says_what_to_do(tools):
    from app import flow_broll
    assert flow_broll.check(lambda m, b, t: {"flow": {"signedIn": False}})["ok"] is False
    assert "project" in flow_broll.check(lambda m, b, t: {"flow": {"signedIn": True, "inProject": False}})["text"]
    assert flow_broll.check(lambda m, b, t: {"flow": {"signedIn": True, "inProject": True}})["ok"]
    assert flow_broll.length(3.2) == 4 and flow_broll.length(5) == 6 and flow_broll.length(12) == 8


# ------------------------------------------------------------------ a second Google account for Flow

def _backup(tools, ok=True):
    tools.update("flow", {"on": True})
    tools._set("flow", backup={"ok": ok, "text": "x", "when": "now"})


def test_flow_goes_to_the_second_account_when_the_first_one_fails(tools, tmp_path, flow_installed):
    """Shashank, 2026-12-24: "when flow fails on my office google id, switch to ... my personal flow, when the credits run out"."""
    main, second = [], []
    accounts = {"main": fake_flow(main, status="failed", tmp=tmp_path), "backup": fake_flow(second, tmp=tmp_path)}
    tools.update("flow", {"on": True})
    assert tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=accounts) is None and not second      # nobody has signed in to a second one yet
    assert "rests" not in tools._read()["tools"]["flow"]                                                       # with one account there is nothing to switch to
    _backup(tools)
    main.clear()
    got = tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=accounts)
    assert got and [m for m, _ in main if m == "generate"] and [m for m, _ in second if m == "generate"]
    f = tools.one("flow")
    assert f["spent_today"] == 0 and f["backup"]["spent_today"] == 12                                          # each account has its own credits
    # "why are you still writing prompts on the office account": it is left alone for the rest of the day, even when the second one fails too
    main.clear()
    assert tools.make_video("flow", "city", 4, tmp_path / "b.mp4", http=accounts) and not main
    accounts["backup"] = fake_flow(second, status="failed", tmp=tmp_path)
    assert tools.make_video("flow", "city", 4, tmp_path / "c.mp4", http=accounts) is None and not main
    assert "backup" not in tools._read()["tools"]["flow"]["rests"] and tools.ready("ai_video") == ["flow"]      # one slip: the next picture is still asked for
    assert tools.make_video("flow", "city", 4, tmp_path / "c.mp4", http=accounts) is None and not main
    rests = tools._read()["tools"]["flow"]["rests"]
    assert rests["main"][11:16] == "00:00" and rests["main"] > rests["backup"] > tools._now()
    assert tools.ready("ai_video") == [] and tools.switched_on("ai_video") == ["flow"]                         # both failed: nobody waits for Flow now
    tools._set("flow", rests={"main": "2020-01-01T00:00:00+05:30"})                                            # the next day it is asked first again
    accounts["main"] = fake_flow(main, tmp=tmp_path)
    assert tools.make_video("flow", "city", 4, tmp_path / "d.mp4", http=accounts) and main


def test_flow_goes_to_the_second_account_when_the_credits_are_used_up(tools, tmp_path, flow_installed):
    _backup(tools)
    tools.update("flow", {"daily_limit": 12, "max_per_clip": 12})
    main, second = [], []
    accounts = {"main": fake_flow(main, tmp=tmp_path), "backup": fake_flow(second, tmp=tmp_path)}
    assert tools.make_video("flow", "city", 4, tmp_path / "a.mp4", http=accounts) and not second
    assert tools.make_video("flow", "city", 4, tmp_path / "b.mp4", http=accounts) and second                    # today's 12 are gone on the first
    n = len(second)
    assert tools.make_video("flow", "city", 4, tmp_path / "c.mp4", http=accounts) is None and len(second) == n   # and on the second
    assert (tools.one("flow")["spent_today"], tools.one("flow")["backup"]["spent_today"]) == (12, 12)


def test_flow_pictures_use_the_second_account_too(tools, tmp_path, flow_installed):
    from PIL import Image
    _backup(tools)

    def gone(*a):
        raise OSError("signed out")

    def works(method, body=None, timeout=0):
        f = tmp_path / "p.png"
        Image.new("RGB", (2688, 1512)).save(f)
        return {"jobs": [{"id": "1", "status": "done", "files": [str(f)], "credits": 0}], "finished": True}
    assert tools.make_image("flow", "a drum", tmp_path / "d.png", "16:9", http={"main": gone, "backup": works})["cost"] == 0
    assert (tmp_path / "d.png").exists() and "main" in tools._read()["tools"]["flow"]["rests"]


def test_the_second_account_lives_in_its_own_flow(tools, monkeypatch, tmp_path):
    from app import flow_broll as fb
    monkeypatch.setenv("FLOW_MCP_HOME", str(tmp_path / ".flow-mcp"))
    a, b = fb.where("main"), fb.where("backup")
    assert a["home"] != b["home"] and a["port"] != b["port"] and a["cdp"] != b["cdp"] and b["home"].name == ".flow-mcp-backup"
    ran = []
    monkeypatch.setattr(fb.subprocess, "Popen", lambda args, **k: ran.append((args, k["env"])))
    monkeypatch.setattr(fb, "node", lambda: "/usr/bin/node")
    monkeypatch.setattr(fb, "installed", lambda: True)
    assert "sign in" in fb.sign_in("backup").lower()
    args, env = ran[0]
    assert args[-1].endswith("login.js") and env["FLOW_MCP_HOME"] == str(b["home"]) and env["FLOW_MCP_CDP_PORT"] == str(b["cdp"]) and env["FLOW_MCP_PORT"] == str(b["port"])


def test_the_page_can_open_the_second_sign_in_and_check_it(tools, monkeypatch, flow_installed):
    from fastapi.testclient import TestClient
    from app import flow_broll as fb
    from app.main import app
    web = TestClient(app)
    monkeypatch.setattr(fb, "sign_in", lambda account: "Sign in there.")
    r = web.post("/api/tools/flow/backup")
    assert r.status_code == 200 and r.json()["backup"]["text"] == "Sign in there." and not r.json()["backup"]["ok"]
    asked = []
    monkeypatch.setattr(fb, "check", lambda call=None, account="main": asked.append(account) or {"ok": True, "text": f"{account} works"})
    tools._set("flow", backup=None)
    assert tools.test("flow")["check"]["ok"] and asked == ["main"]                    # nobody has a second one
    asked.clear()
    fb.where("backup")["home"].mkdir(parents=True)                                    # signed in, on a console that doesn't know it yet
    got = tools.test("flow")
    assert asked == ["main", "backup"] and got["check"]["ok"] and got["backup"]["ok"] and "backup works" in got["backup"]["text"]


def test_a_picture_flow_made_but_did_not_hand_over_is_fetched(tools, tmp_path, flow_installed):
    """On a busy Mac Flow's menu opened too slowly: the picture was in Flow, and the bot gave it up and asked the next account."""
    from PIL import Image
    tools.update("flow", {"on": True})
    asked, error = [], "Flow's tile menu did not open."

    def flow(method, body=None, timeout=0):
        asked.append(method)
        if method == "assets":
            return [{"name": n, "kind": "image"} for n in ("White masks lined", "Lassi in a tumbler")]      # the newest first
        if method == "generate":
            return {"jobs": [{"id": "1", "status": "queued", "files": []}]}
        if method == "download":
            assert body["assets"] == ["White masks lined"] and body["quality"] == "upscaled"
            f = tmp_path / "clip-01.png"
            Image.new("RGB", (1344, 756)).save(f)
            return {"files": [str(f)]}
        return {"finished": True, "jobs": [{"id": "1", "status": "failed", "error": error, "files": []}]}
    assert tools.make_image("flow", "masks", tmp_path / "d.png", "16:9", http=flow) and (tmp_path / "d.png").exists()
    assert asked == ["generate", "wait", "assets", "download"]        # nothing is made twice, and the project is only looked through when it has to be
    asked.clear()
    error = "You've reached your usage limit. Please try again later."                       # really not made: an old picture isn't taken for it
    assert tools.make_image("flow", "masks", tmp_path / "e.png", "16:9", http=flow) is None and not (tmp_path / "e.png").exists()
    assert "assets" not in asked and "download" not in asked


def test_flow_is_asked_for_a_picture_large_enough_for_a_reel_cover(tools, tmp_path, flow_installed):
    """Flow's ordinary pictures are 1344 x 756, and the reel cover needs 1000 pixels on both sides: every one was thrown away and the
    reel covers stayed black (Sharry Mann, clip 7, 2026-12-28)."""
    from PIL import Image
    _backup(tools)
    asked = []

    def flow(method, body=None, timeout=0):
        asked.append(json.dumps(body or {}))
        f = tmp_path / "p.png"
        Image.new("RGB", (2688, 1512)).save(f)
        return {"jobs": [{"id": "1", "status": "done", "files": [str(f)], "credits": 0}], "finished": True}
    assert tools.make_image("flow", "a drum", tmp_path / "d.png", "9:16", http=flow)
    assert "2k" in asked[0].lower() or "upscale" in asked[0].lower(), asked[0]


# ------------------------------------------------------------------ a Flow window without a project, and telling people that Flow failed

NO_PROJECT = "Signed in, but no project is open. Open or create a project in the Flow Chrome window."
PID = "0a5fde20-85b0-4878-b71a-753a19634c4e"


def _window(tmp_path, account="main", project="", fixable=True):
    """A Flow window as flow-mcp sees it: it makes nothing until a project is open."""
    from PIL import Image
    state = {"project": project, "log": []}

    def call(method, body=None, timeout=0):
        state["log"].append(method)
        if method == "status":
            return {"flow": {"signedIn": True, "inProject": bool(state["project"]), "url": f"https://flow.google.com/project/{state['project']}" if state["project"] else "https://flow.google.com/"}}
        if method == "new_project":
            if not fixable:
                raise OSError("Pressed \"New project\" but Flow did not open a project within 30 s.")
            state["project"] = PID
            return {"id": PID, "url": f"https://flow.google.com/project/{PID}"}
        if method == "generate":
            return {"jobs": [{"id": "1", "status": "queued", "files": []}]}
        if not state["project"]:
            return {"finished": True, "jobs": [{"id": "1", "status": "failed", "error": NO_PROJECT, "files": []}]}
        f = tmp_path / f"{account}.png"
        Image.new("RGB", (2688, 1512)).save(f)
        return {"finished": True, "jobs": [{"id": "1", "status": "done", "files": [str(f)], "credits": 0}]}
    call.account = account
    return call, state


@pytest.fixture()
def no_chrome(monkeypatch):
    """Flow's own Chrome window: which addresses it was asked to open. Never the real one of this computer."""
    from app import flow_broll as fb
    asked = []

    def windows(account, path, method="GET"):
        asked.append(path)
        return [{"id": "t1", "type": "page", "url": "https://flow.google.com/?hl=en"}] if path == "list" else {}
    monkeypatch.setattr(fb, "_windows", windows)
    monkeypatch.setattr(fb.stopping, "sleep", lambda s: None)
    fb.where("main")["home"].mkdir(parents=True, exist_ok=True)
    return asked


def test_a_flow_window_without_a_project_gets_one_and_the_picture_is_made(tools, tmp_path, flow_installed, no_chrome):
    """Clip 7, 2026-12-29: both windows stood on Flow's start page, and the thumbnails came out with library photos."""
    from app import flow_broll as fb
    tools.update("flow", {"on": True})
    call, state = _window(tmp_path)
    assert tools.make_image("flow", "a drum", tmp_path / "d.png", "16:9", http=call) and (tmp_path / "d.png").exists()
    assert state["log"].count("generate") == 2 and state["log"].count("new_project") == 1 and tools.flow_trouble() is None
    assert fb._known("main") == PID                                      # and that one is opened the next time

    call, state = _window(tmp_path)                                      # the window was closed: the same project comes back, not another new one
    real = fb._windows

    def opens(account, path, method="GET"):
        if path.startswith("new?") and PID in path:
            state["project"] = PID
        return real(account, path, method)
    fb._windows = opens
    try:
        assert fb.check(call)["ok"] and "new_project" not in state["log"] and "close/t1" in no_chrome
    finally:
        fb._windows = real


def test_the_page_says_why_flow_failed_until_it_works(tools, tmp_path, flow_installed, no_chrome, monkeypatch):
    from app import flow_broll as fb
    tools.update("flow", {"on": True})
    call, _ = _window(tmp_path, fixable=False)
    assert tools.make_image("flow", "a drum", tmp_path / "d.png", "16:9", http=call) is None
    assert "Open a project in the Flow window" in tools.flow_trouble()["text"] and "flow-mcp" not in tools.flow_trouble()["text"]
    tools.update("flow", {"on": False})
    assert tools.flow_trouble() is None                                  # switched off on purpose
    _backup(tools)
    second, _ = _window(tmp_path, "backup", project=PID)

    def popup(*a):
        raise OSError("locator.click: Timeout 30000ms exceeded.")
    assert tools.make_image("flow", "a drum", tmp_path / "e.png", "16:9", http={"main": popup, "backup": second})
    assert tools.flow_trouble() is None                                  # the second account made it: nobody has to do anything
    for _ in range(2):
        assert tools.make_image("flow", "a drum", tmp_path / "f.png", "16:9", http={"main": popup, "backup": lambda *a: {"jobs": []}}) is None
    said = tools.flow_trouble()["text"]
    assert "First account: " in said and "pop-up" in said and "Second account: " in said
    ok = {"main": False, "backup": True}
    monkeypatch.setattr(fb, "check", lambda call=None, account="main": {"ok": ok[account], "text": "Working." if ok[account] else NO_PROJECT})
    tools.test("flow")
    assert tools.flow_trouble() is None and list(tools._read()["tools"]["flow"]["rests"]) == ["main"]       # checked: the one that works is asked again at once
    ok["main"] = True
    tools.test("flow")
    assert not tools._read()["tools"]["flow"]["rests"] and not tools._read()["tools"]["flow"]["trouble"]


def test_flows_reasons_are_said_in_plain_words():
    from app.flow_broll import plainly
    assert "signed in" in plainly("The Flow window isn't signed in.") and "limit" in plainly("You've reached your usage limit. Please try again later.")
    assert "pop-up" in plainly("Timeout 30000ms exceeded") and "pop-up" in plainly("")
