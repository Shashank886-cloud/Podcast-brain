"""AI b-roll from Google Flow (Shashank, 2026-12-17): "add it to podcast brain so it can fetch AI B rolls".

Flow has no API. The team's own flow-mcp (github.com/GTAI-1/flow-mcp, installed in ~/flow-mcp) drives Flow in its
own signed-in Chrome window on this Mac and spends Flow's credits: 50 free a day on a free Google account. flow-mcp
serves a small API on this computer only (127.0.0.1:8787, locked with a token it keeps in ~/.flow-mcp/token); this
module talks to that. If nothing serves it yet (Claude Code isn't using flow-mcp right now), it starts flow-mcp's
server itself, without opening any window.

Credits: Flow quotes every clip before making it, and flow-mcp skips a clip whose quote is over the cap it is given,
so nothing is spent past the cap. The cap is the smaller of "most per clip" and what is left of today's limit.
Only works while that Chrome window is open and signed in; otherwise the moment just keeps the speaker on screen.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import stopping
from .config import ROOT

PROJECT = "podcast-brain-broll"      # flow-mcp's folder for our clips (~/flow-mcp-out/podcast-brain-broll)
PICTURES = "podcast-brain-pictures"  # and for the pictures on thumbnails
LENGTHS = (4, 6, 8)                  # lengths every Flow video model accepts
NODE_PLACES = ("~/.local/bin/node", "~/.local/opt/node/bin/node", "/usr/local/bin/node", "/opt/homebrew/bin/node")


ACCOUNTS = ("main", "backup")        # the second one is for when the first fails or has no credits left


class FlowProblem(Exception):
    pass


def home() -> Path:
    return Path(os.environ.get("PB_FLOW_MCP") or Path.home() / "flow-mcp").expanduser()


def installed() -> bool:
    return (home() / "dist" / "server.js").exists() and (home() / "dist" / "core.js").exists()


def where(account: str = "main") -> dict:
    """Where the flow-mcp of one Google account lives: its folder (with its own Chrome window's profile, so its own sign-in), the port
    it answers on, and the port of its Chrome. Shashank, 2026-12-24: "when flow fails on my office google id, switch to ... my
    personal flow". Whose account it is, only that Chrome window knows."""
    base = Path(os.environ.get("FLOW_MCP_HOME") or Path.home() / ".flow-mcp").expanduser()
    more = ACCOUNTS.index(account)
    return {"home": base.with_name(f"{base.name}-{account}") if more else base, "port": int(os.environ.get("FLOW_MCP_PORT") or 8787) + more,
            "cdp": int(os.environ.get("FLOW_MCP_CDP_PORT") or 9333) + more}


def _env(account: str) -> dict:
    w = where(account)
    return {**os.environ, "FLOW_MCP_HOME": str(w["home"]), "FLOW_MCP_PORT": str(w["port"]), "FLOW_MCP_CDP_PORT": str(w["cdp"])}


def _token(account: str = "main") -> str:
    try:
        return (where(account)["home"] / "token").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    for p in NODE_PLACES:
        p = os.path.expanduser(p)
        if os.access(p, os.X_OK):
            return p
    return None


def _health(timeout: float = 3, account: str = "main") -> bool:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{where(account)['port']}/api/health")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8")).get("name") == "flow-mcp"
    except Exception:  # noqa: BLE001
        return False


def _ready() -> str:
    """Node, or why flow-mcp can't run here."""
    if not installed():
        raise FlowProblem("flow-mcp isn't installed on this computer (it goes in ~/flow-mcp).")
    exe = node()
    if not exe:
        raise FlowProblem("Node.js wasn't found, and flow-mcp needs it.")
    return exe


def sign_in(account: str) -> str:
    """Opens that account's own Flow window, for its owner to sign in once. Returns what they have to do."""
    exe = _ready()
    where(account)["home"].mkdir(parents=True, exist_ok=True)
    subprocess.Popen([exe, str(home() / "dist" / "login.js")], cwd=str(home()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=_env(account))
    return "A new Chrome window opens on Flow. Sign in there with the second Google account, then press Check Flow."


def start(account: str = "main") -> None:
    """flow-mcp's server, started if nothing serves it. Opens no window: only Flow's own Chrome, when it's needed."""
    if _health(account=account):
        return
    exe = _ready()
    dist = home() / "dist"
    script = (f"import {{ LocalCore }} from {json.dumps((dist / 'core.js').as_uri())};"
              f"import {{ startServer }} from {json.dumps((dist / 'server.js').as_uri())};"
              "const role = await startServer(new LocalCore());"
              "if (role !== 'owner') process.exit(0);")
    log = ROOT / "data" / "flow_mcp.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as fh:
        subprocess.Popen([exe, "--input-type=module", "-e", script], cwd=str(home()), stdin=subprocess.DEVNULL,
                         stdout=fh, stderr=fh, start_new_session=True, env=_env(account))
    for _ in range(40):
        if _health(1, account):
            return
        time.sleep(0.5)
    raise FlowProblem("flow-mcp didn't start. See data/flow_mcp.log.")


def caller(account: str = "main"):
    """call(method, body, timeout) for one account's flow-mcp, started when it is first needed."""
    begun = []

    def call(method: str, body: dict | None = None, timeout: float = 120) -> dict:
        if not begun:
            start(account)
            begun.append(True)
        return api(method, body, timeout, account)
    call.account = account              # so a closed project can be opened again in the right window (_opened)
    return call


# ------------------------------------------------------------------ the project the pictures go into
# After its window was closed, Flow opens on its start page and makes nothing: "Signed in, but no project is open" (clip 7, 2026-12-29:
# both accounts, and the thumbnails came out with library photos and nobody was told). So the project is opened here.

NEW_PROJECT = "Podcast Brain"
PROJECT_URL = re.compile(r"flow\.google\.com/project/([0-9a-f-]{36})")


def _windows(account: str, path: str, method: str = "GET"):
    """What that account's own Chrome says about its tabs (only on this computer)."""
    req = urllib.request.Request(f"http://127.0.0.1:{where(account)['cdp']}/json/{path}", method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read().decode("utf-8")
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _remember(account: str, url: str = "") -> None:
    """Notes which project is open, to open the same one next time."""
    try:
        url = url or " ".join(str(t.get("url")) for t in _windows(account, "list") if t.get("type") == "page")
        found = PROJECT_URL.search(url)
        if found:
            (where(account)["home"] / "podcast-brain-project").write_text(found[1], encoding="utf-8")
    except Exception:  # noqa: BLE001 - a new one is made next time, then
        pass


def _known(account: str) -> str:
    try:
        pid = (where(account)["home"] / "podcast-brain-project").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return pid if re.fullmatch(r"[0-9a-f-]{36}", pid) else ""


def _opened(call) -> bool:
    """Opens the project used last in that account's Flow window, or makes a new one. Spends nothing."""
    account = getattr(call, "account", None)
    if not account:
        return False
    pid = _known(account)
    if pid:
        try:
            old = [t for t in _windows(account, "list") if t.get("type") == "page" and re.match(r"https://flow\.google\.com/", str(t.get("url")))]
            _windows(account, f"new?https://flow.google.com/project/{pid}?hl=en", "PUT")
            for t in old:                       # flow-mcp works in the first Flow tab it finds, so the start page goes
                if not PROJECT_URL.search(str(t.get("url"))):
                    _windows(account, f"close/{t['id']}")
            for _ in range(15):
                stopping.sleep(1)
                if pid in str(((call("status", {"detailed": False}, 60) or {}).get("flow") or {}).get("url")):
                    stopping.sleep(4)           # the page itself needs a moment more
                    return True
        except Exception:  # noqa: BLE001 - then a new one
            pass
    made = call("new_project", {"title": NEW_PROJECT}, 120) or {}
    _remember(account, str(made.get("url") or ""))
    return bool(made.get("id"))


def _asked(call, body: dict, wait_s: int) -> dict | None:
    """One thing asked of Flow, and asked again once when only its project had to be opened. Nothing was made or spent the first time then."""
    for again in (False, True):
        jobs = (call("generate", body, 120) or {}).get("jobs") or []
        job = _finished(jobs[0], call, wait_s) if jobs else None
        if again or not job or not re.search(r"no project is open", str(job.get("error") or ""), re.I) or not _opened(call):
            break
    if job and job.get("status") == "done" and getattr(call, "account", None):
        _remember(call.account)
    return job


def plainly(error: str) -> str:
    """Why Flow made nothing and what to do about it, for whoever makes the thumbnails."""
    e = str(error or "")
    if re.search(r"not signed in|isn't signed in|signed out", e, re.I):
        return "its window isn't signed in. Sign in to Google in the Flow window."
    if re.search(r"no (flow )?project is open|new project", e, re.I):
        return "no project is open in its window, and Podcast Brain couldn't open one. Open a project in the Flow window."
    if re.search(r"usage limit|quota|too many|daily limit|out of credits|not enough credits", e, re.I):
        return "it has reached its limit for now. It works again later, usually the next day."
    if re.search(r"isn't installed|Node\.js|didn't start", e, re.I):
        return "the program that works with Flow didn't start on this computer. Restart Podcast Brain, and tell whoever set it up if that doesn't help."
    if re.search(r"policy|policies|violat|prominent people|blocked by", e, re.I):
        return "it refused what the picture was to show. Try again, or put in your own picture."
    return "its window didn't answer as expected. Look at the Flow window: a pop-up may be in the way. Close it."


def api(method: str, body: dict | None = None, timeout: float = 120, account: str = "main") -> dict:
    """One call to flow-mcp's own API on this computer."""
    tok = _token(account)
    if not tok:
        raise FlowProblem("flow-mcp has no token yet; it makes one when it starts.")
    req = urllib.request.Request(f"http://127.0.0.1:{where(account)['port']}/api/{method}", data=json.dumps(body or {}).encode(),
                                 method="POST", headers={"content-type": "application/json", "x-flow-token": tok})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8")).get("error")
        except Exception:  # noqa: BLE001
            why = None
        raise FlowProblem(why or f"flow-mcp answered {e.code}.")


def check(call=None, account: str = "main") -> dict:
    """Is Flow ready: flow-mcp running, its Chrome window signed in, a project open (it is opened when it isn't). Spends nothing."""
    call = call or caller(account)
    try:
        st = (call("status", {"detailed": False}, 90) or {}).get("flow") or {}
        if st.get("signedIn") and not st.get("inProject") and _opened(call):
            st = (call("status", {"detailed": False}, 90) or {}).get("flow") or {}
        if st.get("inProject") and getattr(call, "account", None):
            _remember(account, str(st.get("url") or ""))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "text": str(e)[:200] or "flow-mcp didn't answer."}
    if not st.get("signedIn"):
        return {"ok": False, "text": "The Flow window isn't signed in. " + ("Double-click Flow Login on the Desktop and sign in to Google."
                                                                         if account == "main" else "Press Sign in to a second account.")}
    if not st.get("inProject"):
        return {"ok": False, "text": "Signed in, but no Flow project is open. Open or create one in the Flow Chrome window and leave it open."}
    return {"ok": True, "text": "Working: signed in to Flow with a project open."}


def length(need_s: float) -> int:
    return next((n for n in LENGTHS if n >= math.ceil(need_s)), LENGTHS[-1])


def _finished(job: dict, call, wait_s: int) -> dict | None:
    """The job when it is over, or None: it took too long and was cancelled."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline and not (stopping.mine() and stopping.asked()):
        # a thumbnail's picture can be stopped by the editor, so Flow is asked more often then
        out = call("wait", {"job_ids": [job["id"]], "timeout_seconds": 5 if stopping.mine() else 300}, 360) or {}
        job = next((j for j in out.get("jobs") or [] if j.get("id") == job["id"]), job)
        if out.get("finished") or job.get("status") not in ("queued", "running"):
            return job
    try:
        call("cancel", {"job_id": job["id"]}, 60)
    except Exception:  # noqa: BLE001
        pass
    stopping.check()                    # stopped, not failed: this account isn't left alone for it
    return None


def _images(files) -> list[str]:
    return [f for f in files or [] if str(f).lower().endswith((".png", ".jpg", ".jpeg", ".webp")) and Path(f).exists()]


def _fetched(call, job: dict, quality: str) -> list[str]:
    """A picture Flow has made but that didn't come over: on a busy computer its menu opens too slowly. It is the newest one in the project
    then, because Flow makes one at a time. Nothing is made again."""
    if not re.search(r"tile menu|download", str(job.get("error") or ""), re.I):       # flow-mcp's own words for it; anything else means there is none
        return []
    try:
        newest = next(iter(call("assets", {"kind": "image"}, 120) or []), None)
        return _images((call("download", {"project": PICTURES, "assets": [str(newest["name"])], "quality": quality}, 300) or {}).get("files")) if newest else []
    except Exception:  # noqa: BLE001 - it stays in Flow
        return []


def picture(prompt: str, dest: Path, aspect: str = "16:9", large: bool = True, call=None, wait_s: int = 300, why: list | None = None) -> dict | None:
    """One picture from Flow for a thumbnail. Flow's pictures cost no credits; one it quotes above 1 is skipped. The small Gemini
    star Flow puts in the lower right corner stays where it is: what the picture is about has to be in the middle, and only the
    middle is seen on a thumbnail. why: gets Flow's own words when nothing was made."""
    call = call or caller()
    if not prompt.strip():
        return None
    quality = "upscaled" if large else "original"
    scene = {"prompt": prompt.strip(), "type": "image", "aspect_ratio": aspect, "max_credits": 1, "retries": 1, "download_quality": quality}
    job = _asked(call, {"project": PICTURES, "scenes": [scene], "max_credits": 1}, wait_s)
    done = bool(job) and job.get("status") == "done"
    files = _images((job or {}).get("files")) if done else _fetched(call, job, quality) if job else []
    if not files:
        if why is not None:
            why.append(str((job or {}).get("error") or "it took too long"))
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(files[0], dest)
    return {"file": dest, "credits": int(job.get("credits") or 0)}


def make(prompt: str, need_s: float, dest: Path, max_credits: int, resolution: str = "720p", call=None,
         wait_s: int = 1500, why: list | None = None) -> dict | None:
    """One clip from Flow for a b-roll moment, never over max_credits (Flow's quote is checked first).
    -> {"file", "seconds", "credits"} or None. call(method, body, timeout) -> dict is for tests."""
    call = call or caller()
    if max_credits <= 0 or not prompt.strip():
        return None
    secs = length(need_s)
    scene = {"prompt": prompt.strip(), "type": "video", "aspect_ratio": "16:9", "duration": secs,
             "max_credits": int(max_credits), "retries": 1}
    if resolution:
        scene["resolution"] = resolution
    job = _asked(call, {"project": PROJECT, "scenes": [scene], "max_credits": int(max_credits)}, wait_s)
    if (job is None or job.get("status") != "done") and why is not None:
        why.append(str((job or {}).get("error") or "it took too long"))
    if job is None:
        return None
    files = [f for f in job.get("files") or [] if str(f).lower().endswith((".mp4", ".mov"))]
    if job.get("status") != "done" or not files or not Path(files[0]).exists():
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(files[0], dest)
    return {"file": dest, "seconds": secs, "credits": int(job.get("credits") or max_credits)}
