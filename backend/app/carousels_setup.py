"""What the Carousel Engine needs on a computer, in plain words, and the buttons that get it.

Shashank, 2026-12-30: "it will be given to other people ... while setting it up in a different computer, it should be able to ask the user for access,
ask XYZ things, whatever it needs". So a new computer shows this list first. Nothing is opened before the person has said yes, and nothing is
installed behind their back. The yes is kept on this computer only."""
from __future__ import annotations

import os
import subprocess

from . import carousels, carousels_youtube, clip_covers as cc, clip_covers_stills as faces, stopping
from .engine import runner

CHROME = "https://www.google.com/chrome/"
_claude: dict = {}


def allowed() -> bool:
    return bool((carousels.load().get("setup") or {}).get("youtube"))


def _say(**kw) -> None:
    with carousels._lock:
        st = carousels.load()
        st["setup"] = {**(st.get("setup") or {}), **kw}
        carousels.save(st)


def _signed_in() -> tuple[bool, str]:
    """Is Claude Code here and signed in? Asked once, and again on Check again: starting it takes a second or two."""
    exe = runner.claude_bin()
    if not exe:
        return False, "Claude isn't set up on this computer. Run Install Podcast Brain again, or ask Shashank."
    if exe == "relay" or os.environ.get("PB_CLAUDE_BIN"):
        return True, ""
    if "ok" not in _claude:
        try:
            p = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30, env={k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"})
            _claude["ok"] = '"loggedin": false' not in (p.stdout or "").lower()      # an older Claude without this command: found out on the first use
        except (OSError, subprocess.TimeoutExpired):
            _claude["ok"] = True
    return _claude["ok"], "" if _claude["ok"] else "Claude is here but nobody is signed in. Open a Terminal, type claude, press Enter and sign in with your own Claude account. Then press Check again."


def status(fresh: bool = False) -> dict:
    """ready: every need is met. Each step: ok, what it is, what to do, and the button (allow, link, or none). later: nothing to do now."""
    from . import transcribe
    if fresh:
        _claude.clear()
    claude, why = _signed_in()
    exe = carousels_youtube.chrome()
    said = carousels.load().get("setup") or {}
    speech = transcribe.status()
    host = cc.host()
    face = bool(faces._all(faces._known(host)))
    steps = [
        {"id": "claude", "ok": claude, "name": "Claude", "text": "Signed in. It finds the topics and writes the slides, on your own Claude plan." if claude else why},
        {"id": "chrome", "ok": bool(exe), "name": "Google Chrome", "text": "Found." if exe else "YouTube links need Google Chrome, which isn't on this computer. Install it, then press Check again.", **({} if exe else {"link": CHROME})},
        {"id": "youtube", "ok": bool(said.get("youtube")), "name": "Permission to open YouTube",
         "text": "Allowed. It opens its own Chrome window, always without sound, and closes it when it is done." if said.get("youtube") else
                 "To take pictures and read what is said, it opens the video in a Chrome window of its own. The window has no sound, isn't signed in to anything, never sees your own tabs or passwords, and closes by itself.",
         "allow": bool(exe) and not said.get("youtube"), "trouble": said.get("trouble") or ""},
        {"id": "drive", "ok": bool(speech["available"]), "name": "Google Drive videos", "text": "Ready. Share a video as \"Anyone with the link\" and paste its link." if speech["available"] else speech["reason"]},
        {"id": "pictures", "ok": cc.cutouts_work(), "name": "Cutting people out of the picture", "text": "Ready." if cc.cutouts_work() else "This part is missing. Run Install Podcast Brain again."},
        {"id": "face", "ok": face, "later": not face, "name": f"{host}'s face", "text": "Remembered on this computer." if face else f"Nothing to do now: with the first video it shows you the faces, and you click on {host}. It asks only once."},
    ]
    return {"ready": all(s["ok"] or s.get("later") for s in steps), "steps": steps}


def allow(yes: bool = True) -> dict:
    """The person said yes: remember it, and open YouTube once to see that it works here."""
    if not yes:
        _say(youtube=False, trouble="")
        return status()
    trouble = ""
    try:
        carousels_youtube.try_out(carousels.root() / "work" / "YouTube window")
    except (carousels_youtube.YouTubeProblem, stopping.Stopped, OSError) as e:
        trouble = str(e)
    _say(youtube=not trouble, trouble=trouble)
    return status()
