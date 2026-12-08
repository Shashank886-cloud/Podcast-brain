"""Media on this computer: upload a file from the browser, list the episode's media and rendered outputs, and serve
them to the built-in player. Uploading only puts the file in Source Media; the Input Manager registers it (Doc 09)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import drive, store

PLAYABLE = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".mp3", ".wav", ".m4a", ".aac", ".ogg")
IMAGES = (".png", ".jpg", ".jpeg")
SUBTITLES = (".srt", ".vtt")
FOLDERS = ("Source Media", "Final Deliverables", "Original Transcript")


class MediaProblem(Exception):
    pass


async def upload(ep: str, name: str, kind: str, body) -> dict:
    kind = (kind or "").upper()
    if kind not in drive.KINDS:
        raise MediaProblem("Choose what the file is: episode video, episode audio or transcript.")
    name = drive.safe_name(name or "", "upload")
    part = drive.staging_dir() / f"upload_{uuid.uuid4().hex}.part"
    size = 0
    with part.open("wb") as fh:
        async for chunk in body:
            fh.write(chunk)
            size += len(chunk)
    if not size:
        part.unlink(missing_ok=True)
        raise MediaProblem("The upload was empty.")
    job = {"episode_id": ep, "kind": kind, "link": f"Uploaded from this computer ({name})", "file_id": None}
    try:
        return drive._check_and_store(job, part, name, via="upload from this computer")
    except drive.ImportProblem as e:
        part.unlink(missing_ok=True)
        raise MediaProblem(str(e))


def safe_path(ep: str, rel: str) -> Path:
    base = store.episode_dir(ep).resolve()
    p = (base / rel).resolve()
    if base not in p.parents or p.relative_to(base).parts[0] not in FOLDERS or not p.is_file():
        raise MediaProblem("That file is not one of this episode's media files.")
    return p


def listing(ep: str) -> dict:
    base = store.episode_dir(ep)
    eid = store.load_eid(ep)
    by_loc = {}
    for a in eid.get("source_assets") or []:
        loc = (a.get("file_location") or "").split(f"{ep}/", 1)[-1]
        by_loc[loc] = a
    items = []
    for folder in ("Source Media", "Final Deliverables"):
        d = base / folder
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in PLAYABLE + IMAGES + SUBTITLES or "_stills" in p.parts:
                continue
            rel = str(p.relative_to(base))
            probe = p.parent / (p.name + ".ffprobe.json")
            a = by_loc.get(rel)
            items.append({"path": rel, "name": p.name, "folder": folder, "bytes": p.stat().st_size,
                          "kind": "video" if p.suffix.lower() in PLAYABLE[:5] else "audio" if p.suffix.lower() in PLAYABLE else
                          "image" if p.suffix.lower() in IMAGES else "subtitles",
                          "asset_id": a.get("asset_id") if a else None, "asset_type": a.get("asset_type") if a else None,
                          "registered": bool(a),
                          "summary": drive.media_summary(json.loads(probe.read_text(encoding="utf-8")))
                          if probe.exists() and probe.read_text(encoding="utf-8").strip() not in ("", "null") else None})
    return {"episode_id": ep, "items": items}
