"""Media on this computer: upload a file from the browser, list the episode's media and rendered outputs, and serve
them to the built-in player. Uploading only puts the file in Source Media; the Input Manager registers it (Doc 09)."""
from __future__ import annotations

import json
import re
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


SECTIONS = {"REL": "reels", "CMP": "compilations", "CAR": "carousels", "QTV": "quotes"}


def _placer(eid: dict):
    """Where a file belongs on the Media page, in plain words: which section, which piece, what it is.
    Shashank (2026-12-11): the list of raw paths was cluttered; group it with proper headings."""
    from .todo import Namer
    nm = Namer(eid)
    prd = {str(p.get("production_task_id")): p for p in eid.get("production_tasks") or []}

    def piece(oid: str | None, version=None) -> str:
        if not oid:
            return "A piece"
        name, title = nm.piece(oid), nm.title(oid)
        return f"{name}{f' · version {version}' if version not in (None, '', 1, '1') else ''}{f': {title}' if title else ''}"

    def place(folder: str, parts: tuple[str, ...], kind: str) -> dict:
        stem = Path(parts[-1]).stem
        if folder == "Source Media":
            label = {"video": "Episode video", "audio": "Episode audio", "subtitles": "Subtitles", "image": "Picture"}[kind]
            return {"section": "recording", "group": "recording", "group_title": "Episode recording", "label": label}
        if parts[0] == "Carousel images" and len(parts) >= 2:
            cid, _, ver = parts[1].partition(" v")
            if len(parts) == 4 and kind == "image":
                m = re.search(r"slide_(\d+)", stem)
                return {"section": "carousels", "group": parts[1], "group_title": piece(cid, ver), "style": parts[2],
                        "label": f"Slide {int(m.group(1))}" if m else stem}
            return {"section": "working", "group": parts[1], "group_title": piece(cid, ver), "label": stem}
        p = prd.get(parts[0])
        if p is not None or re.fullmatch(r"PRD_\d+", parts[0]):
            oid = (p or {}).get("target_object_id")
            ver = (p or {}).get("target_object_version")
            title = piece(oid) if oid else "Made by the console"
            sec = SECTIONS.get((oid or "")[:3], "other")
            if len(parts) == 2:
                label = {"video": "Finished video", "audio": "Finished audio", "image": "Picture" if sec != "quotes" else "Quote card",
                         "subtitles": "Captions"}[kind]
                return {"section": sec, "group": oid or parts[0], "group_title": title, "label": label,
                        "note": f"version {ver}" if ver not in (None, "") else None}
            m = re.match(r"(\d+)_", stem)
            label = f"Frame {int(m.group(1))}" if kind == "image" and m else stem
            sub = parts[-2].replace("_", " ")
            return {"section": "working", "group": oid or parts[0], "group_title": title, "label": label,
                    "note": f"{sub}{f', version {ver}' if ver not in (None, '') else ''}"}
        return {"section": "other", "group": parts[0] if len(parts) > 1 else "other",
                "group_title": parts[0] if len(parts) > 1 else "Other finished files", "label": stem}
    return place


def _safe_place(place, folder: str, parts: tuple[str, ...], kind: str) -> dict:
    try:
        return place(folder, parts, kind)
    except Exception:  # noqa: BLE001 - an odd file name must never break the Media page
        return {"section": "other", "group": "other", "group_title": "Other finished files", "label": Path(parts[-1]).stem}


def listing(ep: str) -> dict:
    base = store.episode_dir(ep)
    eid = store.load_eid(ep)
    by_loc = {}
    for a in eid.get("source_assets") or []:
        loc = (a.get("file_location") or "").split(f"{ep}/", 1)[-1]
        by_loc[loc] = a
    place = _placer(eid)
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
            st = p.stat()
            kind = ("video" if p.suffix.lower() in PLAYABLE[:5] else "audio" if p.suffix.lower() in PLAYABLE else
                    "image" if p.suffix.lower() in IMAGES else "subtitles")
            items.append({"path": rel, "name": p.name, "folder": folder, "bytes": st.st_size, "modified": st.st_mtime,
                          "kind": kind,
                          "asset_id": a.get("asset_id") if a else None, "asset_type": a.get("asset_type") if a else None,
                          "registered": bool(a),
                          **_safe_place(place, folder, p.relative_to(d).parts, kind),
                          "summary": drive.media_summary(json.loads(probe.read_text(encoding="utf-8")))
                          if probe.exists() and probe.read_text(encoding="utf-8").strip() not in ("", "null") else None})
    return {"episode_id": ep, "items": items}
