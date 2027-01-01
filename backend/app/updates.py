"""Updates for the team's copies (installer/build.py). Shashank, 2026-12-29: "something that shows update available".

A copy made by the setup file has an installed.json, which names a Google Drive folder and the public half of Shashank's key. Once an hour this
looks in that folder, brings in a newer update and checks it; only then does the page say "Update available". Nothing is installed before somebody
presses the button. Anyone may read the folder, so what counts is the signature: without it an update is ignored, whoever put it there.

An update is a zip with update.json (build, version, notes, the payload's SHA-256), update.sig (Ed25519 over update.json) and payload.zip, which is
what the setup file has inside: install.ps1 and the app. install.ps1 -UpdateOf puts it in place and opens Podcast Brain again; if that fails it puts
the old version back. On a computer without installed.json (Shashank's, which follows GitHub) all of this is off."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import carousels, clip_covers, clip_drive, clip_drive_photos, crossep, drive, reels_cutter, transcribe
from .config import ROOT
from .engine import runner

NAME = re.compile(r"^Podcast Brain update (\d{12})\.zip$")
SIGNED = b"podcast-brain-update-1\n"      # in front of what is signed, so the key's signatures mean nothing anywhere else
EVERY = 3600
_lock = threading.Lock()
_ready: dict | None = None                # the checked update that waits for the button: build, version, notes, file
_refused: set[str] = set()                # files that failed the check; not downloaded again until Podcast Brain is opened again
_installing = False
_started = False


class UpdateProblem(Exception):
    """A plain reason why the update can't go in now."""


def installed() -> dict:
    try:
        return json.loads(Path(os.environ.get("PB_INSTALLED") or ROOT / "installed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def on() -> bool:
    d = installed()
    return bool(d.get("updates") and d.get("key") and d.get("build"))


def folder() -> Path:
    p = Path(os.environ.get("PB_UPDATES_DIR") or ROOT / "data" / "updates")
    p.mkdir(parents=True, exist_ok=True)
    return p


def verify(file: Path, key: str, newer_than: int) -> tuple[dict, bytes]:
    """The update's own words and its payload, or an UpdateProblem when it isn't Shashank's, is damaged or isn't newer."""
    try:
        with zipfile.ZipFile(file) as z:
            said, sig, payload = z.read("update.json"), z.read("update.sig"), z.read("payload.zip")
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(base64.b64decode(sig), SIGNED + said)
        d = json.loads(said)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, InvalidSignature):
        raise UpdateProblem("This update isn't signed by Shashank, so it was ignored.")
    if hashlib.sha256(payload).hexdigest() != d["sha256"]:
        raise UpdateProblem("This update is damaged, so it was ignored.")
    if d["build"] <= newer_than:
        raise UpdateProblem("This update isn't newer than what is installed.")
    return d, payload


def _fetch(file_id: str) -> Path:
    job_id = f"update-{uuid.uuid4().hex[:10]}"
    with drive._jobs_lock:
        drive._jobs[job_id] = {"job_id": job_id, "episode_id": "updates", "kind": "UPDATE", "link": "", "file_id": file_id, "status": "downloading",
                               "bytes": 0, "total": None, "message": "", "started_at": drive._now(), "result": None, "retries": 0}
    try:
        return drive._download(job_id, file_id)[0]
    finally:
        with drive._jobs_lock:
            drive._jobs.pop(job_id, None)


def check() -> None:
    """Look for a newer update, bring it in and check it. The newest good one is kept."""
    global _ready
    if not on() or _installing:
        return
    me = installed()
    have = max(me["build"], (_ready or {}).get("build", 0))
    found = sorted(((int(m.group(1)), fid) for fid, name in clip_drive.folder_files(me["updates"]) if (m := NAME.match(name))), reverse=True)
    for build, fid in found:
        if build <= have:
            break
        if fid in _refused:
            continue
        part = _fetch(fid)
        try:
            d, _ = verify(part, me["key"], have)
        except UpdateProblem as e:
            print(f"Updates: {e}")
            _refused.add(fid)
            part.unlink(missing_ok=True)
            continue
        for old in folder().glob("*.zip"):
            old.unlink(missing_ok=True)
        file = folder() / f"{d['build']}.zip"
        shutil.move(str(part), file)
        with _lock:
            _ready = {"build": d["build"], "version": d["version"], "notes": d.get("notes") or [], "file": str(file)}
        return


def _loop() -> None:
    while True:
        try:
            check()
        except Exception as e:  # noqa: BLE001 - no internet, or Drive said no: the next look may work
            print(f"Updates: couldn't look for an update ({e}).")
        time.sleep(EVERY)


def start() -> None:
    global _started
    if on() and not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True).start()


def working() -> str | None:
    """What would be cut off if Podcast Brain closed now."""
    if clip_covers.busy():
        return "Thumbnails are being made"
    if carousels.running():
        return "The Carousel Engine is working"
    if reels_cutter.running():
        return "The Reels Cutter is working"
    if any(m.state()["status"] == "working" for m in (clip_drive, clip_drive_photos)):
        return "Files are coming in from Google Drive"
    if crossep.busy():
        return "A compilation is being made"
    with runner._lock:
        if runner._active():
            return "Claude is working on an episode"
    with transcribe._lock:
        if any(j["status"] in ("waiting", "running") for j in transcribe._jobs.values()):
            return "A transcript is being written"
    with drive._jobs_lock:
        if any(j["status"] in ("downloading", "checking") and j["kind"] != "UPDATE" for j in drive._jobs.values()):
            return "An episode's files are coming in"
    return None


def status() -> dict:
    me = installed()
    with _lock:
        r = {k: _ready[k] for k in ("build", "version", "notes")} if _ready else None
    return {"on": on(), "build": me.get("build"), "version": me.get("version"), "available": r, "installing": _installing}


def _launch(work: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env["PB_OLD_PID"] = str(os.getpid())
    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(work / "install.ps1"), "-Payload", str(work),
                      "-UpdateOf", str(ROOT)], cwd=work.parent, env=env, close_fds=True,
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def _close() -> None:
    time.sleep(1)                         # the page gets its answer first
    sys.stdout.flush()
    os._exit(0)


def install() -> dict:
    """Put the waiting update in: opens its installer, which waits until this Podcast Brain has closed, and closes."""
    global _installing, _ready
    with _lock:
        if _installing:
            return {"ok": True}
        if not _ready:
            raise UpdateProblem("There is no update waiting.")
        why = working()
        if why:
            raise UpdateProblem(f"{why}, and the update would stop that. Try again when it's finished.")
        me, file = installed(), Path(_ready["file"])
        try:
            _, payload = verify(file, me["key"], me["build"])
        except UpdateProblem:
            _ready = None
            raise
        work = Path(tempfile.mkdtemp(prefix="podcast-brain-update-"))
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            z.extractall(work)
        _launch(work)
        _installing = True
    threading.Thread(target=_close, daemon=True).start()
    return {"ok": True}
