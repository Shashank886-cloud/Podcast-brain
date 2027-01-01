"""Clips from a Google Drive link, for the Clip covers page.

Shashank, 2026-12-16: "for new clips there will be a column to add google drive link right?" The page takes a link to
one clip or to a whole shared folder, downloads each video into the clips folder (the Clips Inbox) and adds it to the
page with the page's Reel cover / YouTube thumbnail choice. Files already brought in are skipped, so pasting the same
folder again only brings the new clips. The download itself is the episode importer's (`drive._download`: resumes, retries,
Google's virus-scan confirmation page); this module only lists a folder and files the results.
"""
from __future__ import annotations

import html
import os
import re
import shutil
import threading
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from . import clip_covers as cc
from . import drive, stopping

VIDEO_NAME = re.compile(r"\.(mp4|mov|m4v|mkv|webm|avi)$", re.I)
_state: dict = {"status": "idle", "message": "", "done": 0, "total": 0, "current": "", "bytes": 0, "size": None}
_lock = threading.Lock()
_cancel = threading.Event()


def folder_base() -> str:
    """Where Drive folder listings come from; tests point this at a local mock server."""
    return os.environ.get("PB_DRIVE_FOLDER_BASE", "https://drive.google.com").rstrip("/")


def state() -> dict:
    with _lock:
        s = dict(_state)
    for j in [drive.job(s.get("job") or "")] if s.get("job") else []:
        if j:
            s["bytes"], s["size"] = j.get("bytes") or 0, j.get("total")
    s.pop("job", None)
    s["cancelling"] = s["status"] == "working" and _cancel.is_set()
    if s["cancelling"]:
        s["message"] = "Cancelling…"
    return s


def _set(**kw):
    with _lock:
        _state.update(kw)


def parse(url: str) -> tuple[str, str]:
    """("folder" | "file", id) for a Drive link, or a CoverProblem saying what to paste instead."""
    u = (url or "").strip()
    if not u:
        raise cc.CoverProblem("Paste a Google Drive link first.")
    if not re.match(r"^https?://", u):
        u = "https://" + u
    p = urlparse(u)
    if p.netloc.lower().split(":")[0] == "drive.google.com":
        m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", p.path)
        if m:
            return "folder", m.group(1)
        q = parse_qs(p.query)
        if "folderview" in p.path and q.get("id"):
            return "folder", q["id"][0]
    try:
        return "file", drive.parse_link(u)
    except drive.ImportProblem as e:
        raise cc.CoverProblem(str(e).replace("Share the file itself, not the folder: right-click the file in Drive → Share → Copy link.",
                                             "Share it with Anyone with the link."))


def folder_page(folder_id: str) -> str:
    """The list of a folder shared with Anyone with the link, as Google shows it."""
    try:
        r = requests.get(f"{folder_base()}/embeddedfolderview", params={"id": folder_id}, timeout=(15, 60))
    except requests.RequestException as e:
        raise cc.CoverProblem(f"Google Drive couldn't be reached ({e}). Check the internet connection and try again.")
    if r.status_code in (401, 403, 404) or "accounts.google.com" in urlparse(r.url).netloc:
        raise cc.CoverProblem("This folder isn't shared publicly. In Drive: Share → General access → Anyone with the link "
                              "→ Viewer. Then paste the link again.")
    return r.text


def folder_files(folder_id: str) -> list[tuple[str, str]]:
    """The (file id, name) of everything in a folder shared with Anyone with the link."""
    page = folder_page(folder_id)
    ids = re.findall(r'id="entry-([A-Za-z0-9_-]{10,})"', page)
    names = [html.unescape(x).strip() for x in re.findall(r'flip-entry-title">([^<]*)<', page)]
    return list(zip(ids, names))


def list_folder(folder_id: str) -> list[tuple[str, str]]:
    """The (file id, name) of each video in a folder shared with Anyone with the link."""
    page = folder_page(folder_id)
    out = []
    for fid, body in re.findall(r'id="entry-([A-Za-z0-9_-]{10,})"(.*?)</div>\s*</div>\s*</div>', page, re.S):
        m = re.search(r'flip-entry-title">([^<]*)<', body)
        name = html.unescape(m.group(1)).strip() if m else ""
        if VIDEO_NAME.search(name):
            out.append((fid, name))
    if not out:
        ids = re.findall(r'id="entry-([A-Za-z0-9_-]{10,})"', page)
        names = [html.unescape(x).strip() for x in re.findall(r'flip-entry-title">([^<]*)<', page)]
        out = [(i, n) for i, n in zip(ids, names) if VIDEO_NAME.search(n)]
    return out


def start(url: str, *, background: bool = True) -> dict:
    kind, fid = parse(url)
    with _lock:
        if _state["status"] == "working":
            raise cc.CoverProblem("Clips are already coming in from Google Drive. Wait for them to finish.")
        _cancel.clear()
        _state.update(status="working", message="Reading the Google Drive link…", done=0, total=0, current="", bytes=0, size=None)
    if background:
        threading.Thread(target=_run, args=(kind, fid), daemon=True).start()
    else:
        _run(kind, fid)
    return cc.status()


def cancel() -> dict:
    """Stop bringing in clips. Clips already in stay; the one half downloaded is removed. Nothing happens if none are coming in."""
    with _lock:
        job_id = _state.get("job") if _state["status"] == "working" else None
        if _state["status"] == "working":
            _cancel.set()
    if job_id:
        drive.cancel(job_id)
    return cc.status()


def _run(kind: str, fid: str):
    added = 0
    try:
        files = list_folder(fid) if kind == "folder" else [(fid, "")]
        if not files:
            raise cc.CoverProblem("There are no video files in that folder.")
        with cc._lock:
            got = set(cc.load()["settings"].get("drive_ids") or [])
        todo = [(i, n) for i, n in files if i not in got]
        if not todo:
            _set(status="done", message="Nothing new: every clip in that link is already on the page.", done=0, total=0)
            return
        _set(total=len(todo))
        for k, (file_id, name) in enumerate(todo, 1):
            if _cancel.is_set():
                raise drive.ImportCancelled("Cancelled.")
            job_id = f"clip-{uuid.uuid4().hex[:10]}"
            with drive._jobs_lock:
                drive._jobs[job_id] = {"job_id": job_id, "episode_id": "clip-covers", "kind": "VIDEO", "link": "",
                                       "file_id": file_id, "status": "downloading", "bytes": 0, "total": None,
                                       "message": "", "started_at": drive._now(), "result": None, "retries": 0}
            _set(job=job_id, current=name or "the clip", done=k - 1,
                 message=f"Downloading {name or 'the clip'} ({k} of {len(todo)})…")
            if _cancel.is_set():                         # pressed just before this download could be told
                drive.cancel(job_id)
            try:
                part, got_name = drive._download(job_id, file_id)
            except drive.ImportCancelled:
                raise
            except drive.ImportProblem as e:
                raise cc.CoverProblem(str(e))
            finally:
                with drive._jobs_lock:
                    drive._jobs.pop(job_id, None)
            name = drive.safe_name(name or got_name, f"drive_{file_id}")
            if not drive.ffprobe(part):                  # what decides is whether it plays, not its name
                part.unlink(missing_ok=True)
                raise cc.CoverProblem(f"{name} isn't a video this computer can read, so it was left out.")
            if not VIDEO_NAME.search(name):
                name += ".mp4"
            with cc._lock:
                known = {c["sha"] for c in cc.load()["clips"]}
            if cc._fingerprint(part) in known:          # the same clip is already on the page: don't keep a second copy
                part.unlink(missing_ok=True)
                with cc._lock:
                    st = cc.load()
                    st["settings"]["drive_ids"] = sorted(set(st["settings"].get("drive_ids") or []) | {file_id})
                    cc.save(st)
                _set(done=k)
                continue
            dest = cc.inbox() / name
            n = 2
            while dest.exists():
                dest = cc.inbox() / f"{Path(name).stem} ({n}){Path(name).suffix}"
                n += 1
            shutil.move(str(part), dest)
            with cc._lock:
                st = cc.load()
                st["settings"]["drive_ids"] = sorted(set(st["settings"].get("drive_ids") or []) | {file_id})
                cc.save(st)
            added += cc.check_inbox()["added"]
            _set(done=k)
        _set(status="done", job=None, current="", message=(f"{added} new clip{'s' if added != 1 else ''} added from Google Drive. "
                                                            "Press Make covers on each one." if added else
                                                            "The clips came in, but they were already on the page."))
    except drive.ImportCancelled:
        kept = (f"{added} clip{'s' if added != 1 else ''} that had already come in {'are' if added != 1 else 'is'} kept." if added
                else "No clips were added.")
        _set(status="cancelled", job=None, current="", message=f"Cancelled. {kept}")
    except cc.CoverProblem as e:
        _set(status="failed", job=None, message=str(e))
    except Exception as e:  # noqa: BLE001 - say what stopped it
        _set(status="failed", job=None, message=f"Bringing in the clips stopped unexpectedly: {e}")


def one_video(job: str, fid: str, d: Path, kind: str, say) -> tuple[Path, str]:
    """One video for the Carousel Engine or the Reels Cutter: (d/video.<ending>, its name on Drive). kind: whose Stop ends it (stopping.py)."""
    with drive._jobs_lock:
        drive._jobs[job] = {"job_id": job, "episode_id": kind, "kind": "VIDEO", "link": "", "file_id": fid, "status": "downloading", "bytes": 0, "total": None, "message": "",
                            "started_at": drive._now(), "result": None, "retries": 0}
    done = threading.Event()

    def watch():
        while not done.wait(1):
            j = drive.job(job) or {}
            if stopping.asked(kind):
                drive.cancel(job)
            elif j.get("total"):
                say(f"Downloading from Google Drive ({round(100 * (j.get('bytes') or 0) / j['total'])}%)…")
    say("Downloading from Google Drive…")
    threading.Thread(target=watch, daemon=True).start()
    try:
        part, name = drive._download(job, fid)
    except drive.ImportCancelled:
        raise stopping.Stopped
    except drive.ImportProblem as e:
        raise cc.CoverProblem(str(e).replace("press Import again later", "press Try again later"))
    finally:
        done.set()
        with drive._jobs_lock:
            drive._jobs.pop(job, None)
    if not drive.ffprobe(part):
        part.unlink(missing_ok=True)
        raise cc.CoverProblem(f"{name} isn't a video this computer can read.")
    dest = d / f"video{Path(name).suffix.lower() or '.mp4'}"
    shutil.move(str(part), dest)
    return dest, name
