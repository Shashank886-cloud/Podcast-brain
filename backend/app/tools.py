"""Connected tools (Shashank, 2026-12-14): "since I don't have access to a lot of applications we use for video
editing, build something allowing my team to enable them as needed" and "do something that can allow any software
to be used".

A teammate who has an account with a tool switches it on in Settings and pastes its key. Two ways in:
  * a tool with an API (a web service with a key): Freepik/Magnific, Pexels, Pixabay and Google's AI video (Veo)
    come ready-made; any other is added by name plus a link to its API help pages, and Claude reads those pages and
    writes a "recipe" for it (which web address to ask, where the key goes, where the clips are in the answer).
    A recipe is plain data the app follows; Claude never sees the key and never writes code that runs here.
  * an app with no API (an editing program on the computer): the app gets two hand-off folders,
    "Send to <app>" and "Back from <app>". Whatever the team saves in "Back from" is used like the B-roll Library.

Keys live in data/tools.json on this computer only (git ignores data/), readable by this user only; the console
shows the last 4 characters and nothing ever writes a key to a log or an error message.
Tools that cost money per use (AI video) start off, say what they cost, and stop at a monthly spending limit.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config
from .config import ROOT

AGENT = "PodcastBrain/1.0 (local reel editor)"
USES = {
    "broll_video": "B-roll videos for reels",
    "broll_image": "B-roll pictures for reels",
    "ai_video": "AI-made video clips (cost credits or money per clip)",
    "ai_image": "AI-made pictures",
}
_lock = threading.Lock()


class ToolProblem(Exception):
    pass


# ------------------------------------------------------------------ the ready-made tools
# A recipe: auth = where the key goes; test = a cheap call that only works with a good key;
# find.<video|image> = a search (q = the words), where the list of results is, and where each field is in a result.
# A path is dots ("user.name", "video_files.0.link"); "list~height=720" picks the item whose height is nearest 720.

PRESETS: dict[str, dict] = {
    "freepik": {
        "name": "Freepik (now called Magnific)",
        "about": "Stock videos and photos. Freepik is now called Magnific; paste your Freepik or Magnific API key and press Test to check it. "
                 "Your org plan needs API access switched on (the API is a separate add-on).",
        "get_key": "https://www.magnific.com/api",
        "uses": ["broll_video", "broll_image"],
        "recipe": {
            "auth": {"in": "header", "name": "x-magnific-api-key"},
            "test": {"url": "https://api.magnific.com/v1/resources?term=city&page=1"},
            "find": {
                "video": {"url": "https://api.magnific.com/v1/videos?term={q}&order=relevance", "list": "data",
                          "id": "id", "title": "name", "author": "author.name", "page": "url", "duration": "duration",
                          "file": "previews~height=720.url",
                          "download": {"url": "https://api.magnific.com/v1/videos/{id}/download", "file": "data.url"}},
                "image": {"url": "https://api.magnific.com/v1/resources?term={q}&filters[content_type][photo]=1",
                          "list": "data", "id": "id", "title": "title", "author": "author.name", "page": "url",
                          "file": "image.source.url",
                          "download": {"url": "https://api.magnific.com/v1/resources/{id}/download", "file": "data.url"}},
            },
            "license": "Freepik/Magnific licence (your plan)",
        },
    },
    "pexels": {
        "name": "Pexels",
        "about": "Free stock videos and photos. Pexels has paused new keys for now; anyone who already has one can use it.",
        "get_key": "https://www.pexels.com/api/",
        "uses": ["broll_video", "broll_image"],
        "recipe": {
            "auth": {"in": "header", "name": "Authorization"},
            "test": {"url": "https://api.pexels.com/v1/search?query=city&per_page=1"},
            "find": {
                "video": {"url": "https://api.pexels.com/videos/search?query={q}&per_page=6&orientation=landscape",
                          "list": "videos", "id": "id", "author": "user.name", "page": "url",
                          "duration": "duration", "file": "video_files~height=720.link"},
                "image": {"url": "https://api.pexels.com/v1/search?query={q}&per_page=6&orientation=landscape",
                          "list": "photos", "id": "id", "title": "alt", "author": "photographer", "page": "url",
                          "file": "src.large2x"},
            },
            "license": "Pexels licence",
        },
    },
    "pixabay": {
        "name": "Pixabay",
        "about": "Free stock videos and photos.",
        "get_key": "https://pixabay.com/api/docs/",
        "uses": ["broll_video", "broll_image"],
        "recipe": {
            "auth": {"in": "query", "name": "key"},
            "test": {"url": "https://pixabay.com/api/?q=city&per_page=3"},
            "find": {
                "video": {"url": "https://pixabay.com/api/videos/?q={q}&per_page=6&safesearch=true", "list": "hits",
                          "id": "id", "title": "tags", "author": "user", "page": "pageURL", "duration": "duration",
                          "file": "videos.medium.url"},
                "image": {"url": "https://pixabay.com/api/?q={q}&per_page=6&image_type=photo&safesearch=true",
                          "list": "hits", "id": "id", "title": "tags", "author": "user", "page": "pageURL",
                          "file": "largeImageURL"},
            },
            "license": "Pixabay licence",
        },
    },
    "veo": {
        "name": "Google AI video (Veo)",
        "about": "Makes a short video clip from a description, for moments no stock clip fits. Uses a Gemini API key "
                 "from Google AI Studio with billing turned on. Google Flow itself has no API, so this is the way in.",
        "get_key": "https://aistudio.google.com/apikey",
        "uses": ["ai_video"],
        "paid": True,
        "cost": "About $0.15 per second of video with Veo Fast (a 4-second clip is about $0.60). "
                "Google bills the account the key belongs to.",
        "cost_per_s": 0.15,
        "model": "veo-3.1-fast-generate-preview",
        "recipe": {
            "auth": {"in": "header", "name": "x-goog-api-key"},
            "test": {"url": "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"},
            "find": {},
            "license": "Made with Google Veo",
        },
    },
    # Free AI pictures (Shashank, 2026-12-15: "find a free model"). Cloudflare's Workers AI has a free daily allowance
    # that runs FLUX.1 schnell (Apache 2.0, fine for commercial use); on the free plan it stops for the day, it never
    # charges. Pollinations needs no account at all and is the backup when Cloudflare isn't set up or doesn't answer.
    "cloudflare": {
        "name": "Cloudflare AI pictures (free)",
        "about": "Makes the story picture in the middle of a clip cover, free, with the FLUX model. Make a free Cloudflare "
                 "account, then an API token from the \"Workers AI\" template, and paste the whole token here. Never used for real "
                 "people.",
        "get_key": "https://dash.cloudflare.com/profile/api-tokens",
        "uses": ["ai_image"],
        "cost": "Free: Cloudflare gives a daily allowance (10,000 \"neurons\", well over a hundred pictures). On the free plan "
                "it stops for the day when that's used up; it never charges.",
        "cost_per_image": 0.0,
        "model": "@cf/black-forest-labs/flux-1-schnell",
        "recipe": {
            "auth": {"in": "header", "name": "Authorization", "prefix": "Bearer "},
            "test": {"url": "https://api.cloudflare.com/client/v4/user/tokens/verify"},
            "find": {},
            "license": "Made with FLUX.1 schnell (Apache 2.0) on Cloudflare",
        },
    },
    "pollinations": {
        "name": "Pollinations AI pictures (free backup)",
        "about": "A free picture maker with no account or key, a backup when Cloudflare isn't set up or doesn't answer. "
                 "Off to start with: in a test (2026-12-15) its free pictures were small, carried its watermark and "
                 "followed the description loosely, so most won't pass the picture check. "
                 "The picture's description is sent to it; nothing else is.",
        "get_key": "",
        "no_key": True,
        "uses": ["ai_image"],
        "cost": "Free.",
        "cost_per_image": 0.0,
        "recipe": {"auth": {}, "test": {"url": "https://image.pollinations.ai/models"}, "find": {},
                   "license": "Made with Pollinations (FLUX)"},
    },
    "imagen": {
        "name": "Google AI pictures (Imagen)",
        "about": "Makes a picture from a description: the moody scene at the top of a clip cover (a map, a storm, money). "
                 "Never used for real people. Uses the same kind of Gemini API key as Veo, from Google AI Studio, with billing on.",
        "get_key": "https://aistudio.google.com/apikey",
        "uses": ["ai_image"],
        "paid": True,
        "cost": "About $0.04 per picture with Imagen 4. Google bills the account the key belongs to.",
        "cost_per_image": 0.04,
        "model": "imagen-4.0-generate-001",
        "recipe": {
            "auth": {"in": "header", "name": "x-goog-api-key"},
            "test": {"url": "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"},
            "find": {},
            "license": "Made with Google Imagen",
        },
    },
    "flow": {
        "name": "Google Flow (your daily Flow credits)",
        "about": "Makes a short AI video clip in Google Flow for moments no stock clip fits, using the Flow credits on "
                 "the Google account signed in on this Mac (50 free a day), and pictures for YouTube thumbnails, which cost no "
                 "credits (Flow makes about twenty a day). It works through flow-mcp in ~/flow-mcp and "
                 "its own Chrome window, so that window has to stay open and signed in. No key needed. Tried before Veo.",
        "get_key": "https://flow.google.com/",
        "how": "flow",
        "uses": ["ai_video", "ai_image"],
        "credits": True,
        "cost": "Flow shows the price of each clip before making it: about 7 to 15 credits for a 4 to 8 second 720p clip "
                "(360p is about a third of that). A clip quoted above your limits is skipped, so nothing is spent past them.",
        "daily_limit": 50,
        "max_per_clip": 15,
        "resolution": "720p",
        "recipe": {"find": {}, "license": "Made with Google Flow"},
    },
}


# ------------------------------------------------------------------ storage

def path() -> Path:
    return Path(os.environ.get("PB_TOOLS") or ROOT / "data" / "tools.json")


def _read() -> dict:
    p = path()
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        d = {}
    d.setdefault("tools", {})
    return d


def _write(d: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "tool"


def mask(key: str) -> str:
    return ("•" * 8 + key[-4:]) if len(key or "") >= 8 else ("•" * 8 if key else "")


def _scrub(text: str, key: str) -> str:
    text = str(text or "")
    return text.replace(key, "••••") if key else text


def _entry(tid: str, saved: dict) -> dict:
    """One tool as the console sees it: never the key itself."""
    pre = PRESETS.get(tid) or {}
    t = {**pre, **{k: v for k, v in saved.items() if k not in ("key", "recipe")}}
    recipe = saved.get("recipe") or pre.get("recipe")
    how = saved.get("how") or pre.get("how") or "api"
    out = {
        "id": tid, "name": t.get("name") or tid, "about": t.get("about") or "", "get_key": t.get("get_key") or "",
        "docs": t.get("docs") or "", "how": how, "ready_made": tid in PRESETS,
        "on": bool(saved.get("on", pre.get("default_on", False))), "uses": t.get("uses") or [], "paid": bool(t.get("paid")),
        "cost": t.get("cost") or "", "no_key": bool(pre.get("no_key")),
        "monthly_limit": float(saved.get("monthly_limit") if saved.get("monthly_limit") is not None else (10 if t.get("paid") else 0)),
        "spent": _spent(saved), "has_key": bool(saved.get("key")), "key_hint": mask(saved.get("key") or ""),
        "added_by": saved.get("added_by") or "", "added_at": saved.get("added_at") or "",
        "check": saved.get("check") or None, "setup": saved.get("setup") or None,
        "can": sorted((recipe or {}).get("find", {}).keys()) if how == "api" else [],
    }
    if how == "flow":
        from . import flow_broll
        out.update(credits=True, installed=flow_broll.installed(), has_key=False, key_hint="",
                   daily_limit=int(saved.get("daily_limit") if saved.get("daily_limit") is not None else pre.get("daily_limit") or 0),
                   max_per_clip=int(saved.get("max_per_clip") if saved.get("max_per_clip") is not None else pre.get("max_per_clip") or 0),
                   resolution=saved.get("resolution") or pre.get("resolution") or "720p",
                   spent_today=_credits_today(saved),
                   backup={"ok": False, "text": "", **(saved.get("backup") or {}), "spent_today": _credits_today(saved, "backup")})
    if how == "folder":
        out["folders"] = {k: str(v) for k, v in folders(out["name"]).items()}
    return out


def _spent(saved: dict) -> float:
    month = dt.date.today().strftime("%Y-%m")
    return round(float((saved.get("spend") or {}).get(month) or 0), 2)


def _used(account: str) -> str:
    return "credits_used" if account == "main" else f"credits_used_{account}"


def _credits_today(saved: dict, account: str = "main") -> int:
    return int((saved.get(_used(account)) or {}).get(dt.date.today().isoformat()) or 0)


def all_tools() -> list[dict]:
    d = _read()["tools"]
    ids = list(PRESETS) + [k for k in d if k not in PRESETS]
    return [_entry(i, d.get(i) or {}) for i in ids]


def one(tid: str) -> dict:
    d = _read()["tools"]
    if tid not in PRESETS and tid not in d:
        raise ToolProblem("There's no tool by that name here.")
    return _entry(tid, d.get(tid) or {})


def folders(name: str) -> dict[str, Path]:
    base = config.library() / "Connected tools" / name.strip()
    return {"send": base / f"Send to {name.strip()}", "back": base / f"Back from {name.strip()}"}


# ------------------------------------------------------------------ changing a tool

def update(tid: str, body: dict) -> dict:
    with _lock:
        d = _read()
        if tid not in PRESETS and tid not in d["tools"]:
            raise ToolProblem("There's no tool by that name here.")
        t = d["tools"].setdefault(tid, {})
        if "key" in body:
            key = str(body.get("key") or "").strip()
            if key and (len(key) > 4000 or any(c.isspace() for c in key)):
                raise ToolProblem("That doesn't look like a key: paste just the key, with no spaces.")
            t["key"] = key
            t.pop("check", None)
            if not key:
                t["on"] = False
        if "added_by" in body:
            t["added_by"] = str(body.get("added_by") or "").strip()[:60]
            t["added_at"] = _now()
        if "uses" in body:
            t["uses"] = [u for u in body.get("uses") or [] if u in USES]
        if "monthly_limit" in body:
            t["monthly_limit"] = max(0.0, float(body.get("monthly_limit") or 0))
        if "daily_limit" in body:
            t["daily_limit"] = max(0, min(10000, int(float(body.get("daily_limit") or 0))))
        if "max_per_clip" in body:
            t["max_per_clip"] = max(0, min(500, int(float(body.get("max_per_clip") or 0))))
        if "resolution" in body:
            if body["resolution"] not in ("360p", "720p"):
                raise ToolProblem("Choose 360p or 720p.")
            t["resolution"] = body["resolution"]
        if "on" in body:
            on = bool(body["on"])
            how = t.get("how") or (PRESETS.get(tid) or {}).get("how") or "api"
            if on and how == "flow":
                from . import flow_broll
                if not flow_broll.installed():
                    raise ToolProblem("flow-mcp isn't installed on this computer yet (it goes in ~/flow-mcp).")
            if on and how == "api" and not t.get("key") and not (PRESETS.get(tid) or {}).get("no_key"):
                raise ToolProblem("Paste the key first, then switch it on.")
            if on and how == "api" and tid not in PRESETS and not t.get("recipe"):
                raise ToolProblem("Claude hasn't worked out how to use this tool yet. Press \"Set it up\" first.")
            t["on"] = on
        _write(d)
    return one(tid)


def add(body: dict) -> dict:
    """A tool that isn't ready-made: by name, with its API help pages (Claude sets it up) or as an app on the computer."""
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:50]
    if not name:
        raise ToolProblem("Give the tool a name.")
    how = body.get("how") or "api"
    if how not in ("api", "folder"):
        raise ToolProblem("Choose how it connects: with a key, or as an app on this computer.")
    docs = str(body.get("docs") or "").strip()
    if how == "api" and not re.match(r"^https://\S+$", docs):
        raise ToolProblem("Paste the link to the tool's API help pages (it starts with https://).")
    with _lock:
        d = _read()
        tid, n = _slug(name), 2
        base = tid
        while tid in PRESETS or tid in d["tools"]:
            tid, n = f"{base}-{n}", n + 1
        d["tools"][tid] = {"name": name, "how": how, "docs": docs if how == "api" else "",
                           "about": str(body.get("about") or "").strip()[:300],
                           "uses": [u for u in body.get("uses") or [] if u in USES] or ["broll_video", "broll_image"],
                           "paid": bool(body.get("paid")), "cost": str(body.get("cost") or "").strip()[:200],
                           "added_by": str(body.get("added_by") or "").strip()[:60], "added_at": _now(),
                           "on": how == "folder"}
        _write(d)
    if how == "folder":
        for f in folders(name).values():
            f.mkdir(parents=True, exist_ok=True)
    elif body.get("key"):
        update(tid, {"key": body["key"]})
    return one(tid)


def remove(tid: str) -> None:
    """A ready-made tool just forgets its key; an added one goes (its hand-off folders stay, with whatever is in them)."""
    with _lock:
        d = _read()
        if tid in PRESETS:
            d["tools"].pop(tid, None)
        elif d["tools"].pop(tid, None) is None:
            raise ToolProblem("There's no tool by that name here.")
        _write(d)


def _secret(tid: str) -> tuple[dict, str, dict]:
    d = _read()["tools"]
    saved = d.get(tid) or {}
    recipe = saved.get("recipe") or (PRESETS.get(tid) or {}).get("recipe") or {}
    return saved, saved.get("key") or "", recipe


def _set(tid: str, **kv) -> None:
    with _lock:
        d = _read()
        d["tools"].setdefault(tid, {}).update(kv)
        _write(d)


# ------------------------------------------------------------------ following a recipe

def _authed(url: str, auth: dict, key: str) -> tuple[str, dict]:
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    if auth.get("in") == "query":
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{urllib.parse.quote(auth.get('name') or 'key')}={urllib.parse.quote(key)}"
    else:
        headers[auth.get("name") or "Authorization"] = (auth.get("prefix") or "") + key
    return url, headers


def _http(url: str, headers: dict, timeout: int = 30):
    if not url.startswith("https://"):
        raise ToolProblem("The tool's address isn't a secure (https) address, so the key wasn't sent.")
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(5 * 1024 * 1024)


def get_json(url: str, recipe: dict, key: str, fetch=None) -> dict:
    u, h = _authed(url, recipe.get("auth") or {}, key)
    if fetch:
        return fetch(u, h)
    _, body = _http(u, h)
    return json.loads(body.decode("utf-8"))


def pick(obj, path: str):
    """A value inside an answer by its path: "user.name", "video_files.0.link", "previews~height=720.url"."""
    cur = obj
    for part in (path or "").split("."):
        if cur is None or part == "":
            return None
        m = re.match(r"^(\w*)~(\w+)=(\d+)$", part)
        if m:
            lst = cur.get(m.group(1)) if m.group(1) and isinstance(cur, dict) else cur
            if not isinstance(lst, list) or not lst:
                return None
            want, field = int(m.group(3)), m.group(2)
            ok = [x for x in lst if isinstance(x, dict) and str(x.get(field) or "").isdigit()]
            cur = min(ok, key=lambda x: abs(int(x[field]) - want)) if ok else lst[0]
        elif isinstance(cur, list):
            cur = cur[int(part)] if part.isdigit() and int(part) < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def seconds(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    parts = [p for p in str(v or "").split(":") if p.strip()]
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError:
        return 0.0


def test(tid: str, fetch=None) -> dict:
    """Does the key work? A cheap call that only succeeds with a good key. Never says the key back."""
    saved, key, recipe = _secret(tid)
    if (PRESETS.get(tid) or {}).get("how") == "flow":
        from . import flow_broll
        result = {**flow_broll.check(), "when": _now()}
        if saved.get("backup") or flow_broll.where("backup")["home"].is_dir():      # somebody has begun to sign in to a second account
            _set(tid, backup={**flow_broll.check(account="backup"), "when": _now()})
        well = {"main": result["ok"], "backup": bool(one(tid)["backup"]["ok"])}
        _set(tid, rests={a: t for a, t in (saved.get("rests") or {}).items() if not well.get(a)})        # it works again: no need to wait
        _troubled("main", "" if well["main"] else result["text"])
        if one(tid)["backup"]["text"]:
            _troubled("backup", "" if well["backup"] else one(tid)["backup"]["text"])
        _set(tid, failing=not any(well.values()))
    elif (saved.get("how") or "api") == "folder":
        fs = folders(one(tid)["name"])
        for f in fs.values():
            f.mkdir(parents=True, exist_ok=True)
        result = {"ok": True, "text": "The hand-off folders are ready.", "when": _now()}
    elif not key and not (PRESETS.get(tid) or {}).get("no_key"):
        raise ToolProblem("Paste the key first.")
    elif not (recipe.get("test") or {}).get("url"):
        raise ToolProblem("Claude hasn't worked out how to use this tool yet. Press \"Set it up\" first.")
    else:
        try:
            if tid == "cloudflare" and ":" not in key:
                _cf_account(key, fetch)       # the token alone is enough: its account is looked up (says why if it can't be)
            if (PRESETS.get(tid) or {}).get("no_key"):
                _http(recipe["test"]["url"], {"User-Agent": AGENT}) if not fetch else fetch(recipe["test"]["url"], {})
            else:
                get_json(recipe["test"]["url"], recipe, _token(tid, key), fetch)
            result = {"ok": True, "text": "Working.", "when": _now()}
        except ToolProblem as e:
            result = {"ok": False, "text": str(e), "when": _now()}
        except urllib.error.HTTPError as e:
            why = {401: "The tool says the key is wrong or has been switched off.",
                   403: "The key works but this account isn't allowed to use the API (often a plan without API access).",
                   429: "The tool says too many requests right now. Try again in a minute."}.get(
                e.code, f"The tool answered with an error ({e.code}).")
            result = {"ok": False, "text": why, "when": _now()}
        except Exception as e:  # noqa: BLE001 - offline, bad address, not JSON
            result = {"ok": False, "text": _scrub(f"Couldn't reach the tool: {e}", key)[:200], "when": _now()}
    _set(tid, check=result)
    return one(tid)


def find(tid: str, want: str, query: str, fetch=None) -> list[dict]:
    """Candidates from one switched-on tool, in the shape the b-roll picker uses. Any failure: no candidates."""
    saved, key, recipe = _secret(tid)
    spec = (recipe.get("find") or {}).get(want)
    if not (saved.get("on") and key and spec and query.strip()):
        return []
    try:
        d = get_json(spec["url"].replace("{q}", urllib.parse.quote(query.strip())), recipe, key, fetch)
    except Exception:  # noqa: BLE001
        return []
    items = pick(d, spec.get("list") or "") if spec.get("list") else d
    out = []
    for it in items if isinstance(items, list) else []:
        f = pick(it, spec.get("file") or "")
        if not isinstance(f, str) or not f.startswith("https://"):
            continue
        out.append({"source": tid, "url": f, "type": want, "id": str(pick(it, spec.get("id") or "id") or ""),
                    "duration": seconds(pick(it, spec.get("duration") or "")) if spec.get("duration") else 0,
                    "download": spec.get("download") or None,
                    "credit": {"title": str(pick(it, spec.get("title") or "") or "")[:120],
                               "author": str(pick(it, spec.get("author") or "") or "unknown")[:80],
                               "license": recipe.get("license") or one(tid)["name"],
                               "url": str(pick(it, spec.get("page") or "") or "")}})
        if len(out) >= 4:
            break
    return out


def download_url(tid: str, c: dict, fetch=None) -> str:
    """The real file address for a result whose tool hands it out only on request (with the key)."""
    _, key, recipe = _secret(tid)
    dl = c.get("download") or {}
    url = pick(get_json(dl["url"].replace("{id}", urllib.parse.quote(str(c.get("id") or ""))), recipe, key, fetch), dl["file"])
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ToolProblem("The tool gave no file to download.")
    return url


def switched_on(use: str) -> list[str]:
    """Free-to-the-show tools first: Flow's daily credits are tried before Veo, which Google bills."""
    on = [t for t in all_tools() if t["on"] and use in t["uses"]]
    return [t["id"] for t in sorted(on, key=lambda t: bool(t["paid"]))]


def ready(use: str) -> list[str]:
    """Those of them that can be asked right now: nobody waits for Flow while both its Google accounts are left alone."""
    from . import flow_broll
    rests = (_read()["tools"].get("flow") or {}).get("rests") or {}
    asleep = one("flow")["backup"]["ok"] and all((rests.get(a) or "") > _now() for a in flow_broll.ACCOUNTS)
    return [t for t in switched_on(use) if t != "flow" or not asleep]


# ------------------------------------------------------------------ Claude sets up a tool from its help pages

SETUP_PROMPT = """A video team wants their editing app, Podcast Brain, to use a tool called "{name}" to find b-roll
(stock video clips and pictures) for short vertical reels. Its API help pages: {docs}
{about}
Read those pages (follow links inside the same docs as needed) and write a RECIPE: plain JSON the app follows to call
the API. You never see the key; the app adds it. Only GET requests, only https addresses on the tool's own API host.

Answer with exactly one ```json block in this shape (leave out "video" or "image" if the tool has no such search):
{{
  "auth": {{"in": "header" or "query", "name": "<header or query parameter that carries the key>", "prefix": "<text before the key, e.g. 'Bearer ', or empty>"}},
  "test": {{"url": "<a cheap GET that only succeeds with a valid key>"}},
  "find": {{
    "video": {{"url": "<search address with {{q}} where the search words go>", "list": "<path to the list of results>",
              "id": "<path in one result>", "title": "<path>", "author": "<path>", "page": "<path to the result's web page>",
              "duration": "<path, seconds or mm:ss>", "file": "<path to a downloadable MP4 about 720p high>",
              "download": {{"url": "<only if the file needs a separate download call: address with {{id}}>", "file": "<path to the file address in that answer>"}}}},
    "image": {{ same fields without duration }}
  }},
  "license": "<the licence name to show in the credits>",
  "note": "<one plain sentence for the team: anything they must know, e.g. which plan has API access>"
}}
A path is dots between keys ("user.name", "files.0.link"); "files~height=720.link" picks the item whose height is
closest to 720. If the pages don't say enough to fill a field, leave it out. If the tool can't search for clips at
all, answer with "find": {{}} and say why in "note".
"""


def _clean_recipe(r: dict, docs: str) -> dict:
    if not isinstance(r, dict):
        raise ToolProblem("Claude's answer wasn't a recipe.")
    auth = r.get("auth") or {}
    if auth.get("in") not in ("header", "query") or not re.match(r"^[\w-]{1,60}$", str(auth.get("name") or "")):
        raise ToolProblem("Claude couldn't tell from the help pages where the key goes.")
    out = {"auth": {"in": auth["in"], "name": auth["name"], "prefix": str(auth.get("prefix") or "")[:20]},
           "license": str(r.get("license") or "")[:80], "note": str(r.get("note") or "")[:300], "find": {}}
    urls = []
    t = (r.get("test") or {}).get("url")
    if t:
        out["test"] = {"url": str(t)}
        urls.append(str(t))
    for want in ("video", "image"):
        s = (r.get("find") or {}).get(want)
        if not isinstance(s, dict) or "{q}" not in str(s.get("url") or "") or not s.get("file"):
            continue
        spec = {k: str(s[k]) for k in ("url", "list", "id", "title", "author", "page", "duration", "file") if s.get(k)}
        dl = s.get("download")
        if isinstance(dl, dict) and dl.get("url") and dl.get("file"):
            spec["download"] = {"url": str(dl["url"]), "file": str(dl["file"])}
            urls.append(spec["download"]["url"])
        out["find"][want] = spec
        urls.append(spec["url"])
    hosts = {urllib.parse.urlparse(u).hostname for u in urls}
    if any(not u.startswith("https://") for u in urls) or None in hosts:
        raise ToolProblem("The recipe used an address that isn't secure (https), so it wasn't kept.")
    if len({".".join((h or "").split(".")[-2:]) for h in hosts}) > 1:
        raise ToolProblem("The recipe sent the key to more than one website, so it wasn't kept.")
    if not out.get("test") and not out["find"]:
        raise ToolProblem("Claude couldn't find a way to use this tool in its help pages.")
    if not out.get("test"):
        want = next(iter(out["find"]))
        out["test"] = {"url": out["find"][want]["url"].replace("{q}", "city")}
    return out


def ask_claude(text: str, folder: Path) -> str:
    """One question to Claude on the editor's plan (never an API key), allowed to read web pages only."""
    from .crossep import ask as _ask  # same Claude Code call the compilations use, relay mode included
    return _ask(folder, text, wait_s=1800) if os.environ.get("PB_WORKER") == "relay" else _ask_web(folder, text)


def _ask_web(folder: Path, text: str) -> str:
    from .engine import runner
    exe = runner.claude_bin()
    if not exe:
        raise ToolProblem("Claude Code isn't set up on this computer, so Claude can't read the tool's help pages.")
    tools = "WebFetch,WebSearch"
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    p = subprocess.run([exe, "-p", "--output-format", "json", "--tools", tools, "--allowedTools", tools,
                        "--permission-mode", "dontAsk", "--strict-mcp-config"],
                       input=text, capture_output=True, text=True, cwd=folder, env=env, timeout=20 * 60)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except ValueError:
        out = {}
    res = out.get("result") or ""
    if out.get("is_error") or (p.returncode != 0 and not res):
        if runner.LIMIT_RE.search(res + p.stderr):
            raise ToolProblem("Your Claude plan's usage limit was reached. Press \"Set it up\" again after it resets.")
        raise ToolProblem("Claude Code reported a problem: " + (res or p.stderr or "no answer")[-300:])
    return res


def setup(tid: str, background: bool = True) -> dict:
    """Claude reads the tool's API help pages and writes its recipe; then the key is tested with it."""
    saved, _, _ = _secret(tid)
    if tid in PRESETS:
        raise ToolProblem("This tool is ready-made: paste the key and press Test.")
    if (saved.get("how") or "api") != "api" or not saved.get("docs"):
        raise ToolProblem("This tool has no API help pages to read.")
    _set(tid, setup={"state": "working", "when": _now()})

    def go():
        from .crossep import last_json, CrossProblem
        folder = ROOT / "data" / "tool_setup" / tid
        folder.mkdir(parents=True, exist_ok=True)
        try:
            text = SETUP_PROMPT.format(name=saved["name"], docs=saved["docs"],
                                       about=f"What the team says it is: {saved['about']}" if saved.get("about") else "")
            reply = ask_claude(text, folder)
            try:
                recipe = _clean_recipe(last_json(reply), saved["docs"])
            except CrossProblem:
                raise ToolProblem("Claude's answer had no recipe in it.")
            _set(tid, recipe=recipe, setup={"state": "done", "when": _now(), "note": recipe.get("note") or "",
                                            "can": sorted(recipe["find"])})
            if _secret(tid)[1]:
                test(tid)
        except Exception as e:  # noqa: BLE001
            _set(tid, setup={"state": "failed", "when": _now(), "why": str(e)[:300]})
    if background:
        threading.Thread(target=go, daemon=True).start()
    else:
        go()
    return one(tid)


# ------------------------------------------------------------------ AI video (Veo through the Gemini API)

GEMINI = "https://generativelanguage.googleapis.com/v1beta"
VEO_LENGTHS = (4, 6, 8)


def spend(tid: str, dollars: float) -> None:
    with _lock:
        d = _read()
        t = d["tools"].setdefault(tid, {})
        month = dt.date.today().strftime("%Y-%m")
        sp = t.setdefault("spend", {})
        sp[month] = round(float(sp.get(month) or 0) + dollars, 2)
        _write(d)


def use_credits(tid: str, n: int, account: str = "main") -> None:
    with _lock:
        d = _read()
        used = d["tools"].setdefault(tid, {}).setdefault(_used(account), {})
        today = dt.date.today().isoformat()
        used[today] = int(used.get(today) or 0) + int(n)
        for day in sorted(used)[:-14]:      # two weeks is plenty to look back on
            used.pop(day, None)
        _write(d)


def flow_cap(t: dict, account: str = "main") -> int:
    """The most credits Flow may spend on the next clip: per-clip limit, and what is left of today's on that account."""
    return max(0, min(int(t["max_per_clip"]), int(t["daily_limit"]) - int((t if account == "main" else t[account])["spent_today"])))


FLOW_REST = 600      # seconds the second account isn't asked again after it failed twice in a row


def _flow_turns(t: dict, http, go, why: list | None = None) -> dict | None:
    """Something from Flow, with the first Google account, or with the second one when that fails or has no credits left (Shashank,
    2026-12-24: "when flow fails on my office google id, switch to ... my personal flow, when the credits run out"). go(account, call) ->
    what was made, or None. Once the first one has failed it is left alone until the next day ("why are you still writing prompts on the
    office account"): Flow's limits start again then. With one account only, it is simply asked every time.
    http: call(method, body, timeout) for tests, or one for each account. why: where go says what Flow answered when it made nothing."""
    from . import flow_broll
    why = [] if why is None else why
    two = bool(t["backup"]["ok"])
    rests = (_read()["tools"].get("flow") or {}).get("rests") or {}
    for account in flow_broll.ACCOUNTS if two else ("main",):
        if two and (rests.get(account) or "") > _now():
            continue
        call = http.get(account) if isinstance(http, dict) else http
        why.clear()
        try:
            got = go(account, call or flow_broll.caller(account))
        except Exception as e:  # noqa: BLE001 - Flow window closed, signed out, flow-mcp stopped: the other account, or none
            got = None
            why.append(str(e))
        if got or why:                                 # no credits left for a clip says nothing here: Flow wasn't even asked
            _troubled(account, "" if got else why[-1])
            _set("flow", failing=not got)
        if not two:
            if got:
                return got
            continue
        now = dt.datetime.fromisoformat(_now())
        with _lock:
            d = _read()
            flow = d["tools"].setdefault("flow", {})
            slips = flow.setdefault("slips", {})
            slips[account] = 0 if got else slips.get(account, 0) + 1
            if not got and account == "main":
                flow.setdefault("rests", {})[account] = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0).isoformat()
            elif not got and slips[account] > 1:        # one slip is no reason to leave a whole clip without its pictures
                flow.setdefault("rests", {})[account] = (now + dt.timedelta(seconds=FLOW_REST)).isoformat()
            _write(d)
        if got:
            return got
    return None


def flow_trouble() -> dict | None:
    """Why Google Flow made nothing the last time it was asked, for the Clip covers page. None while either account works, or when it is
    switched off."""
    t, saved = one("flow"), _read()["tools"].get("flow") or {}
    bad = saved.get("trouble") or {}
    if not (t["on"] and saved.get("failing") and bad):
        return None
    main, second = bad.get("main"), bad.get("backup")
    if main and second:
        text = f"First account: {main['text']} Second account: {second['text']}"
    else:
        text = (main or second)["text"]
    return {"text": text, "when": max(x["when"] for x in bad.values())}


def _troubled(account: str, said: str) -> None:
    """Notes what is wrong with one of Flow's accounts, or that nothing is ("")."""
    from . import flow_broll
    bad = {k: v for k, v in ((_read()["tools"].get("flow") or {}).get("trouble") or {}).items() if k != account}
    _set("flow", trouble={**bad, **({account: {"text": flow_broll.plainly(said), "said": said[:300], "when": _now()}} if said else {})})


def flow_second_account() -> dict:
    """Opens the Flow window for a second Google account, for its owner to sign in. It counts once Check says it works."""
    from . import flow_broll
    try:
        text = flow_broll.sign_in("backup")
    except flow_broll.FlowProblem as e:
        raise ToolProblem(str(e))
    _set("flow", backup={"ok": False, "text": text, "when": _now()})
    return one("flow")


def _make_with_flow(prompt: str, need_s: float, dest: Path, call=None) -> dict | None:
    from . import flow_broll
    t = one("flow")
    if not (t["on"] and "ai_video" in t["uses"] and prompt.strip()):
        return None
    text = f"Cinematic b-roll shot, no recognisable real people, no logos: {prompt.strip()}. Natural light, slow camera move."

    why: list[str] = []

    def go(account: str, ask) -> dict | None:
        cap = flow_cap(t, account)
        got = flow_broll.make(text, need_s, dest, cap, t["resolution"], call=ask, why=why) if cap > 0 else None
        if got:
            use_credits("flow", got["credits"], account)
        return got
    got = _flow_turns(t, call, go, why)
    return {**got, "cost": 0.0, "cost_text": f"{got['credits']} Flow credits"} if got else None      # else the speaker stays on screen


def make_video(tid: str, prompt: str, need_s: float, dest: Path, http=None, wait_s: int = 600, poll_s: int = 10) -> dict | None:
    """One short AI clip for a b-roll moment, if the tool is on, has a key, is set for AI video, and the month's
    limit allows it. The cost is counted before asking (Google bills even if the clip is never used).
    http(method, url, headers, body) -> dict is for tests."""
    import time
    if tid == "flow":
        return _make_with_flow(prompt, need_s, dest, call=http)
    saved, key, recipe = _secret(tid)
    pre = PRESETS.get(tid) or {}
    t = one(tid)
    if tid != "veo" or not (t["on"] and key and "ai_video" in t["uses"] and prompt.strip()):
        return None
    secs = next((n for n in VEO_LENGTHS if n >= need_s), VEO_LENGTHS[-1])
    cost = round(secs * float(pre.get("cost_per_s") or 0), 2)
    if t["spent"] + cost > t["monthly_limit"]:
        return None
    hdr = {"x-goog-api-key": key, "Content-Type": "application/json", "User-Agent": AGENT}

    def call(method: str, url: str, body: dict | None = None) -> dict:
        if http:
            return http(method, url, hdr, body)
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={k: v for k, v in hdr.items() if k != "x-goog-api-key"})
        req.add_unredirected_header("x-goog-api-key", key)
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    text = (f"Cinematic b-roll shot, no text, no captions, no logos, no recognisable real people: {prompt.strip()}. "
            "Natural light, slow camera move.")
    model = saved.get("model") or pre.get("model")
    spend(tid, cost)
    try:
        op = call("POST", f"{GEMINI}/models/{model}:predictLongRunning",
                  {"instances": [{"prompt": text}], "parameters": {"aspectRatio": "16:9", "durationSeconds": str(secs),
                                                                    "resolution": "720p"}})
        end = time.time() + wait_s
        while not op.get("done"):
            if time.time() > end or not op.get("name"):
                return None
            time.sleep(poll_s)
            op = call("GET", f"{GEMINI}/{op['name']}")
        uri = pick(op, "response.generateVideoResponse.generatedSamples.0.video.uri")
        if not isinstance(uri, str) or not uri.startswith("https://"):
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        if http:
            dest.write_bytes(http("GET", uri, hdr, None)["bytes"])
        else:
            req = urllib.request.Request(uri, headers={"User-Agent": AGENT})
            req.add_unredirected_header("x-goog-api-key", key)
            with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
                while chunk := r.read(1 << 20):
                    fh.write(chunk)
        return {"file": dest, "seconds": secs, "cost": cost} if dest.exists() and dest.stat().st_size > 1000 else None
    except Exception:  # noqa: BLE001 - the moment just keeps the speaker on screen
        return None


def _cf_account(key: str, fetch=None) -> str:
    """The Cloudflare account a key belongs to: the part before the colon, or, for a token pasted on its own, looked up
    from Cloudflare (Shashank found the Account ID step confusing, 2026-12-16). Cached for the run."""
    if ":" in key:
        return key.split(":", 1)[0].strip()
    if key in _cf_accounts:
        return _cf_accounts[key]
    saved_acct = str((_secret("cloudflare")[0]).get("account") or "").strip()
    if saved_acct:                       # the Account ID he gave on its own (a Workers AI token can't look it up)
        return saved_acct
    if fetch:                                                 # tests
        found = fetch("https://api.cloudflare.com/client/v4/accounts", {}).get("result") or []
        if len(found) != 1:
            raise ToolProblem("The token works but can't see exactly one Cloudflare account. Paste the Account ID, a "
                              "colon, then the token.")
        return found[0]["id"]
    req = urllib.request.Request("https://api.cloudflare.com/client/v4/accounts",
                                 headers={"Authorization": f"Bearer {key.strip()}", "User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            found = json.load(r).get("result") or []
    except urllib.error.HTTPError as e:
        raise ToolProblem("Cloudflare says this token isn't valid. Make a new one with the \"Workers AI\" template "
                          "and copy all of it.") if e.code in (400, 401, 403) else ToolProblem(
                          f"Cloudflare answered with an error ({e.code}).")
    if not found:
        raise ToolProblem("The token works, but it can't look up its account. Paste your Account ID, a colon, then the "
                          "token (the Account ID is the 32 letters and numbers after dash.cloudflare.com/ in the address bar).")
    if len(found) > 1:
        raise ToolProblem("This token can see more than one Cloudflare account. Paste the Account ID, a colon, then "
                          "the token.")
    _cf_accounts[key] = found[0]["id"]
    return _cf_accounts[key]


_cf_accounts: dict = {}


def _token(tid: str, key: str) -> str:
    """Cloudflare's key is "account id:token"; only the token goes in the header."""
    return key.split(":", 1)[1] if tid == "cloudflare" and ":" in key else key


PICTURE_STYLE = ("Photorealistic, shot on a full-frame camera with a sharp prime lens, tack-sharp focus on the subject, "
                 "crisp fine detail and clean textures, high resolution, cinematic dramatic light, rich shadows. "
                 "Not blurry, not soft, not painterly, no motion blur, no haze. No text, no letters, no logos, "
                 "no watermarks, and no recognisable real person.")


def _free_image(tid: str, prompt: str, dest: Path, aspect: str, key: str, http=None) -> dict | None:
    """A picture from one of the free makers: Cloudflare (FLUX.1 schnell) or Pollinations."""
    import base64
    import random
    text = f"{prompt.strip()}. {PICTURE_STYLE}"
    wide, tall = {"16:9": (1344, 768), "9:16": (768, 1344)}.get(aspect, (1024, 1024))
    try:
        if tid == "cloudflare":
            acct, token = _cf_account(key), _token(tid, key)
            url = f"https://api.cloudflare.com/client/v4/accounts/{urllib.parse.quote(acct)}/ai/run/{PRESETS['cloudflare']['model']}"
            body = {"prompt": text[:2000], "steps": 8}      # this model takes no seed (it refuses one)
            if http:
                out = http("POST", url, {"Authorization": "Bearer •"}, body)
            else:
                req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", "User-Agent": AGENT})
                req.add_unredirected_header("Authorization", f"Bearer {token}")
                with urllib.request.urlopen(req, timeout=120) as r:
                    out = json.loads(r.read().decode("utf-8"))
            b64 = pick(out, "result.image")
            if not isinstance(b64, str):
                return None
            data = base64.b64decode(b64)
        else:   # pollinations: no key, the picture comes straight back
            q = urllib.parse.urlencode({"width": wide, "height": tall, "nologo": "true", "model": "flux",
                                        "seed": random.randint(1, 10**8)})
            url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(text[:1500])}?{q}"
            if http:
                data = http("GET", url, {}, None)
            else:
                req = urllib.request.Request(url, headers={"User-Agent": AGENT})
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = r.read(20 * 1024 * 1024)
        if not isinstance(data, (bytes, bytearray)) or len(data) < 5000:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return {"file": dest, "cost": 0.0}
    except Exception:  # noqa: BLE001 - the cover tries the next picture maker, or a stock picture
        return None


# Always asked wide with the subject in the middle: a print shows only the middle, and the Gemini star in the corner stays outside it.
FLOW_PICTURE = ("Realistic wide photograph, as if taken by a professional photographer: {what}. The subject is exactly in the middle of the frame, "
                "large, sharp, complete and brightly lit, with strong contrast, so it is understood when the picture is only two centimetres wide; the "
                "left and right quarters of the picture are calm and darker. Natural, cinematic light. No text, "
                "no letters, no logos, no number plates, and nobody's face can be recognised.")


def make_image(tid: str, prompt: str, dest: Path, aspect: str = "9:16", http=None) -> dict | None:
    """One AI picture (Shashank, 2026-12-15: "for generic scenes you have full creative AI liberty"), if the tool is
    on, has a key, is set for AI pictures and the month's limit allows it. Never for real people: the prompt says so.
    http(method, url, headers, body) -> dict is for tests."""
    import base64
    saved, key, _recipe = _secret(tid)
    pre = PRESETS.get(tid) or {}
    t = one(tid)
    if tid == "flow":
        if not (t["on"] and "ai_image" in t["uses"] and prompt.strip()):
            return None
        from . import flow_broll
        why: list[str] = []

        def go(account: str, ask) -> dict | None:
            text, shape = FLOW_PICTURE.format(what=prompt.strip().rstrip(".")), "9:16" if aspect == "9:16" else "16:9"
            # a print ("4:3") is small: no need for 2K. The picture on a reel cover ("1:1") is large, and Flow's own size is only 756 px
            # tall, so every one of them was thrown away as too small (clip_covers.AI_MIN_SIDE; clip 7, 2026-12-28)
            got = flow_broll.picture(text, dest, shape, aspect != "4:3", call=ask, why=why)
            if got and got["credits"]:
                use_credits("flow", got["credits"], account)
            return got
        return {"file": dest, "cost": 0.0} if _flow_turns(t, http, go, why) else None      # else another picture or none
    if tid in ("cloudflare", "pollinations"):
        if not (t["on"] and "ai_image" in t["uses"] and prompt.strip()) :
            return None
        return _free_image(tid, prompt, dest, aspect, key, http)
    if tid != "imagen" or not (t["on"] and key and "ai_image" in t["uses"] and prompt.strip()):
        return None
    cost = float(pre.get("cost_per_image") or 0)
    if t["spent"] + cost > t["monthly_limit"]:
        return None
    hdr = {"x-goog-api-key": key, "Content-Type": "application/json", "User-Agent": AGENT}
    text = (f"{prompt.strip()}. Cinematic, dramatic light, rich shadows, photographic. No text, no letters, no logos, "
            "no watermarks, and no recognisable real person.")
    body = {"instances": [{"prompt": text}], "parameters": {"sampleCount": 1, "aspectRatio": aspect, "personGeneration": "dont_allow"}}
    url = f"{GEMINI}/models/{saved.get('model') or pre.get('model')}:predict"
    spend(tid, cost)
    try:
        if http:
            out = http("POST", url, hdr, body)
        else:
            req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                         headers={k: v for k, v in hdr.items() if k != "x-goog-api-key"})
            req.add_unredirected_header("x-goog-api-key", key)
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(r.read().decode("utf-8"))
        b64 = pick(out, "predictions.0.bytesBase64Encoded")
        if not isinstance(b64, str):
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64decode(b64))
        return {"file": dest, "cost": cost} if dest.stat().st_size > 1000 else None
    except Exception:  # noqa: BLE001 - the cover just uses a stock picture or none
        return None
