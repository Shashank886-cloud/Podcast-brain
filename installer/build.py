#!/usr/bin/env python3
"""Makes "Install Podcast Brain.cmd": the one file the team double-clicks to install or update Podcast Brain on a Windows PC.

  python3 installer/build.py --out DIR [--workspace DIR] [--clip-covers DIR] [--flow-mcp DIR]

  python3 installer/build.py --out DIR --update --key KEY --note "What is new" [--note ...]     an update for the copies already installed:
                             it goes into the Drive folder of installer/updates.json, and those copies show "Update available"
  python3 installer/build.py --new-key FILE     makes the key that signs updates, once. It stays on Shashank's PC, never in git or a cloud folder

The file is a small batch script with a zip behind it: cmd.exe stops reading at "exit /b", and Windows' own tar.exe finds the zip from the end.
It is a .cmd and not an .exe because Windows' Smart App Control blocks an unsigned .exe with no way round it.

Nothing goes in unless it is named here:
  app/        the files git tracks that the app needs to run (never tests, notes or anything untracked) and the built pages
  workspace/  --workspace: the rules and tools of a Podcast Brain workspace (KIT), and an empty library: no episodes
              --clip-covers: from that Clip Covers folder, only what the bot has learned (its preferences, not the choices behind them, which
              quote clips), the host's photos and how to recognise the host. Never clips, thumbnails, guests, settings, keys or sign-ins
  flow-mcp/   --flow-mcp: the installed Google Flow helper (ISC licence), without its node_modules
  data/       tools.json with Google Flow switched on, and nothing else
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "Install Podcast Brain.cmd"
KIT = ("docs", "operator", "toolkit", "Prototype Project Kit", "README.md")
FLOW = ("dist", "studio", "package.json", "package-lock.json", "LICENSE", "README.md")
APP = ("backend/app/", "backend/requirements")
APP_FILES = ("start.ps1", "Start Podcast Brain.cmd")

STUB = r"""@echo off
rem Podcast Brain setup. Double-click this file. What it does is in installer/install.ps1 in the Podcast Brain repository.
setlocal
title Podcast Brain setup
rem A newer PowerShell's own modules would hide the ones that Windows' PowerShell needs.
set "PSModulePath="
set "PB_T=%TEMP%\podcast-brain-setup-%RANDOM%"
echo Opening the setup. This takes a few seconds...
if not exist "%SystemRoot%\System32\tar.exe" echo This Windows is too old. Run Windows Update first.& pause& exit /b 1
mkdir "%PB_T%"
"%SystemRoot%\System32\tar.exe" -xf "%~f0" -C "%PB_T%"
if errorlevel 1 echo The setup file is damaged or the disk is full. Download the file again.& rmdir /s /q "%PB_T%"& pause& exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PB_T%\install.ps1" -Payload "%PB_T%"
set "PB_E=%ERRORLEVEL%"
rmdir /s /q "%PB_T%"
if not "%PB_INSTALL_UNATTENDED%"=="1" if not "%PB_E%"=="0" pause
exit /b %PB_E%
"""


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], check=True, capture_output=True, text=True).stdout


def app(dest: Path) -> None:
    for f in git("ls-files", "-z").split("\0"):
        if f and (f.startswith(APP) or f in APP_FILES):
            (dest / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / f, dest / f)
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        sys.exit("Build the pages first: cd frontend && npm ci && npx vite build")
    shutil.copytree(dist, dest / "frontend" / "dist")
    shutil.copyfile(ROOT / "installer" / "Flow Login.cmd", dest / "Flow Login.cmd")
    icon(dest / "podcast-brain.ico")


def icon(dest: Path) -> None:
    """The app's own favicon (frontend/public/favicon.svg), as a Windows icon."""
    from PIL import Image, ImageDraw
    s = 256 / 32
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 255, 255), 8 * s, fill="#20212A")
    for x, y, h in ((6, 12, 8), (11, 8, 16), (16, 5, 22), (21, 9, 14)):
        d.rounded_rectangle((x * s, y * s, (x + 3) * s - 1, (y + h) * s - 1), 1.5 * s, fill="#7770E8")
    im.save(dest, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


def workspace(src: Path, dest: Path) -> None:
    """The kit, checked against the original, and an empty library made by the kit's own tools."""
    for name in KIT:
        (shutil.copytree if (src / name).is_dir() else shutil.copyfile)(src / name, dest / name, **(
            {"ignore": shutil.ignore_patterns("__pycache__", "*.pyc")} if (src / name).is_dir() else {}))
    for row in (ROOT / "backend" / "tests" / "protected_baseline.sha256").read_text(encoding="utf-8").splitlines():
        sha, rel = row.split("  ", 1)
        if (dest / rel).exists() and hashlib.sha256((dest / rel).read_bytes()).hexdigest() != sha:
            sys.exit(f"{rel} in that workspace isn't the original.")
    lib = dest / "Podcast Brain"
    subprocess.run([sys.executable, str(dest / "toolkit" / "workspace.py"), "init-library", str(lib)], check=True, stdout=subprocess.DEVNULL)
    shutil.copyfile(src / "Podcast Brain" / "validator_config.json", lib / "validator_config.json")
    subprocess.run([sys.executable, str(dest / "operator" / "operator_kit.py"), "checkpoint", str(dest), "--note", "New Podcast Brain, no episodes yet"],
                   check=True, stdout=subprocess.DEVNULL)
    for junk in list(dest.rglob("__pycache__")):
        shutil.rmtree(junk)


def learned(d: dict) -> dict:
    """The preferences with how often each was seen. The choices behind them quote clips, so they stay behind."""
    keep = ("id", "text", "about", "by", "on", "evidence", "at")
    return {"choices": [], "preferences": [{k: p[k] for k in keep} for p in d.get("preferences") or []], "deleted": d.get("deleted") or [],
            "learned_at": d.get("learned_at") or ""}


def clip_covers(src: Path, dest: Path, host: str, guest: str) -> None:
    dest.mkdir(parents=True)
    write(dest / "learned.json", learned(json.loads((src / "learned.json").read_text(encoding="utf-8"))))
    face = json.loads((src / "Faces" / f"{host}.json").read_text(encoding="utf-8"))
    write(dest / "Faces" / f"{host}.json", face)
    old = json.loads((src / "covers.json").read_text(encoding="utf-8"))
    photos = {}
    for key, v in sorted(old["photos"].items(), key=lambda kv: kv[1]["file"]):
        path = src / v["file"].replace("\\", "/")
        if v.get("person") != host or not v.get("usable", True) or not path.exists():
            continue
        still = v.get("still")
        folder = dest / "People Photos" / host / ("From clips" if still else "")
        folder.mkdir(parents=True, exist_ok=True)
        new = folder / f"{host} {len(photos) + 1:03d}{path.suffix.lower()}"
        shutil.copyfile(path, new)
        photos[key] = {**v, "file": str(new.relative_to(dest)).replace("/", "\\")}
        if still:                                        # used only with the guest they were taken with, so the clothes on both sides match
            photos[key]["still"] = {"clip": "", "guest": guest}
    if not photos:
        sys.exit(f"No photos of {host} in {src}.")
    look = ("makes", "style", "typeface", "template", "brand")
    write(dest / "covers.json", {"drawn": old.get("drawn"), "settings": {k: old["settings"][k] for k in look if k in old["settings"]}, "photos": photos})
    print(f"  {len(photos)} photos of {host}, {len(learned(json.loads((src / 'learned.json').read_text(encoding='utf-8')))['preferences'])} things learned")


def write(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


SECRET = re.compile(rb"sk-ant-[\w-]{20,}|AIza[\w-]{30,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|hf_[A-Za-z]{30,}|ya29\.[\w-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY")
NEVER = re.compile(r"(^|/)(\.git|\.venv|node_modules|tests|EP_\d+|\.flow-mcp|chrome-profile|token)(/|$)|\.(mp4|mov|mkv|m4a|mp3|wav)$", re.I)


def check(folder: Path) -> None:
    """Stops the build if anything private slipped in."""
    for p in folder.rglob("*"):
        rel = p.relative_to(folder).as_posix()
        if NEVER.search(rel) and not rel.startswith("workspace/Podcast_Brain_Workspace/toolkit/tests"):
            sys.exit(f"This must not be in the setup file: {rel}")
        if p.is_file() and SECRET.search(p.read_bytes()):
            sys.exit(f"There is a key in {rel}.")
        if not rel.isascii():
            sys.exit(f"Old Windows versions can't unpack this name: {rel}")


def pack(folder: Path, stub: str = STUB) -> bytes:
    body = io.BytesIO(stub.replace("\n", "\r\n").encode("ascii"))
    body.seek(0, 2)
    with zipfile.ZipFile(body, "a", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(folder).as_posix())
            elif not any(p.iterdir()):                   # an empty library's folders
                z.writestr(p.relative_to(folder).as_posix() + "/", b"")
    return body.getvalue()


def new_key(file: Path) -> str:
    """Makes the private key and gives back its public half, which goes into installer/updates.json."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if file.exists():
        sys.exit(f"{file} is already there. A new key would lock out every copy that is installed.")
    k = Ed25519PrivateKey.generate()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(k.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
    file.chmod(0o600)
    return public(k)


def public(key) -> str:
    from cryptography.hazmat.primitives import serialization as s
    return base64.b64encode(key.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()


def update(payload: bytes, about: dict, notes: list[str], key: Path, expect: str) -> bytes:
    """payload.zip with what it says about itself, signed (backend/app/updates.py checks it)."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    k = load_pem_private_key(key.read_bytes(), None)
    if public(k) != expect:
        sys.exit("This isn't the key of installer/updates.json, so the team's copies would refuse the update.")
    said = json.dumps({"build": about["build"], "version": about["version"], "notes": notes, "sha256": hashlib.sha256(payload).hexdigest()},
                      ensure_ascii=False).encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("update.json", said)
        z.writestr("update.sig", base64.b64encode(k.sign(b"podcast-brain-update-1\n" + said)))
        z.writestr("payload.zip", payload)
    return out.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workspace", type=Path)
    ap.add_argument("--clip-covers", type=Path)
    ap.add_argument("--flow-mcp", type=Path)
    ap.add_argument("--host", default="Himeesh")
    ap.add_argument("--stills-guest", default="", help="the guest the host's stills were taken with")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--key", type=Path)
    ap.add_argument("--note", action="append", default=[])
    ap.add_argument("--new-key", type=Path)
    ap.add_argument("--updates", type=Path, default=ROOT / "installer" / "updates.json", help="the Drive folder and public key (tests use their own)")
    a = ap.parse_args()
    if a.new_key:
        print(new_key(a.new_key))
        return
    if not a.out:
        ap.error("--out is needed")
    if a.update and not (a.key and a.note):
        ap.error("--update needs --key and at least one --note")
    if a.update and (a.workspace or a.clip_covers or a.flow_mcp):
        ap.error("an update carries only the app")
    if a.update and git("status", "--porcelain", "--untracked-files=no").strip():
        sys.exit("There are changes that aren't committed. An update is made only from what is in git.")
    where = json.loads(a.updates.read_text(encoding="utf-8")) if a.updates.exists() else {}
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        app(d / "app")
        if a.workspace:
            (d / "workspace" / "Podcast_Brain_Workspace").mkdir(parents=True)
            workspace(a.workspace, d / "workspace" / "Podcast_Brain_Workspace")
            if a.clip_covers:
                clip_covers(a.clip_covers, d / "workspace" / "Podcast_Brain_Workspace" / "Podcast Brain" / "Clip Covers", a.host, a.stills_guest)
        if a.flow_mcp:
            for name in FLOW:
                p = a.flow_mcp / name
                (shutil.copytree(p, d / "flow-mcp" / name) if p.is_dir() else ((d / "flow-mcp").mkdir(exist_ok=True), shutil.copyfile(p, d / "flow-mcp" / name)))
            write(d / "data" / "tools.json", {"tools": {"flow": {"on": True}}})
        shutil.copyfile(ROOT / "installer" / "install.ps1", d / "install.ps1")
        for p in (*d.rglob("*.cmd"), *d.rglob("*.ps1")):       # Windows reads these reliably only with its own line ends
            p.write_bytes(p.read_bytes().decode("ascii").replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))
        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
        about = {"version": f"{now.day} {now:%B %Y, %H:%M}", "build": int(f"{now:%Y%m%d%H%M}"), "commit": git("rev-parse", "--short", "HEAD").strip(), **where}
        write(d / "installed.json", about)
        check(d)
        a.out.mkdir(parents=True, exist_ok=True)
        file = a.out / (f"Podcast Brain update {about['build']}.zip" if a.update else NAME)
        file.write_bytes(update(pack(d, ""), about, a.note, a.key, where["key"]) if a.update else pack(d))
    print(f"{file}: {file.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
