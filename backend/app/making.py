"""Shows a video being cut on its piece's card: a stage in plain words and a progress figure (Shashank, 2026-12-10:
"it should show somewhere that it is happening in the section of that reel in the pieces section like a taskbar").
The cut itself is a script Claude writes, so there is no exact percentage. While the script runs, the figure grows
with time against an expected length and stops at 90 until the cut is done."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .engine import runner

ACTIVE = ("starting", "running", "awaiting_execution", "executing", "awaiting_viewing")


def _expected_seconds(seconds: float | None) -> float:
    return 60 + 4 * (seconds or 60)  # cutting and checking a clip: about four times its length, plus setting up


def stage(r: dict, seconds: float | None, now: float | None = None) -> dict:
    s = r.get("status")
    if s == "executing":
        since = r.get("executing_since") or now or time.time()
        done = min(1.0, ((now or time.time()) - since) / _expected_seconds(seconds))
        return {"text": "Cutting the video", "percent": int(35 + 55 * done)}
    if s == "awaiting_viewing":
        ev = (r.get("production") or {}).get("evidence") or {}
        return {"text": "Video cut. Watch it and say if it looks right", "percent": 92, "run_id": r.get("run_id"),
                "watch": [o["file"] for o in ev.get("outputs") or []],
                "clean": all(str(o.get("decode_check", "")).startswith("clean") for o in ev.get("outputs") or []) and ev.get("exit_code") == 0}
    if s in ("starting", "running") and r.get("evidence_text"):
        return {"text": "Checking the finished video", "percent": 95}
    if s == "awaiting_execution":
        return {"text": "Ready to cut", "percent": 30}
    return {"text": "Planning the cut", "percent": 12}


def _made(ep: str, prds: list[dict]) -> str | None:
    """The newest video file the console made for these production tasks (relative to the episode folder)."""
    from . import store
    from .engine.production import MEDIA_EXT
    try:
        base = store.episode_dir(ep)
    except Exception:  # noqa: BLE001
        return None
    files = []
    for p in prds:
        d = base / "Final Deliverables" / str(p.get("production_task_id"))
        if d.is_dir():
            files += [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in MEDIA_EXT]
    return str(max(files, key=lambda f: f.stat().st_mtime).relative_to(base)) if files else None


DONE_PRD = ("COMPLETE", "COMPLETED", "DELIVERED", "DONE", "RENDERED")


def for_episode(ep: str, seconds_of: dict[str, float | None] | None = None, eid: dict | None = None) -> dict[str, dict]:
    """object_id -> {"text", "percent"} for every piece whose video is being made, from the editor's Approve on
    (Shashank, 2026-12-10: "i have approved it, why don't i see a progress bar for cutting")."""
    out: dict[str, dict] = {}
    for r in runner.runs_for(ep):
        step = r.get("step") or {}
        t = step.get("targets") or {}
        oid = t.get("object_id")
        if not oid or r.get("status") not in ACTIVE or oid in out:
            continue
        if r.get("component") == "Production Engine":
            out[oid] = stage(r, (seconds_of or {}).get(oid))
        elif t.get("stage") == "PRE_PRODUCTION":
            out[oid] = {"text": "Quick check before cutting", "percent": 8}
    try:
        from . import approved, store
        eid = eid if eid is not None else store.load_eid(ep)
    except Exception:  # noqa: BLE001 - the bar is a nicety; never break the page for it
        return out
    for r in (eid.get("reels") or []) + (eid.get("compilations") or []):
        oid, v = r.get("reel_id") or r.get("compilation_id"), r.get("object_version")
        if oid in out:
            continue
        prds = [p for p in eid.get("production_tasks") or [] if p.get("target_object_id") == oid]
        made = _made(ep, [p for p in prds if p.get("target_object_version") in (None, v)])
        if made:
            # A finished video stays playable on its card, also while it is finished off or cut again (Shashank, 2026-12-10)
            done = any(p.get("production_status") in DONE_PRD and p.get("target_object_version") in (None, v) for p in prds)
            out[oid] = {"text": "Video ready" if done else "Video made. Claude is finishing it off", "percent": 100 if done else 96,
                        "watch": [made], "clean": True, "finished": True, "chapters": chapters(ep, eid, oid, made)}
            continue
        if approved.missing(eid, oid):
            continue
        if any(p.get("production_status") in DONE_PRD and p.get("target_object_version") in (None, v) for p in prds):
            continue
        out[oid] = {"text": "Approved. In line to be cut", "percent": 3}
    return out


def _clock(ms: float) -> str:
    s = int(round(ms / 1000))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def chapters(ep: str, eid: dict, oid: str, video: str | None = None) -> dict | None:
    """Where each part of a finished video starts, and where it comes from in the episode (Shashank, 2026-12-11: "make
    sure the final video provides me with the timestamps as well somewhere in the console").
    Uses the cut's own chapters.json when the production script wrote one (exact); otherwise adds up the cut lengths
    (close, but title cards or transitions can shift it by a few seconds)."""
    from . import approved, store
    rec = approved.record(eid, oid) or {}
    if video:
        f = store.episode_dir(ep) / Path(video).parent / "chapters.json"
        if f.exists():
            try:
                rows = json.loads(f.read_text(encoding="utf-8"))
                return {"exact": True, "rows": [{"at": _clock(r["start_in_video_s"] * 1000), "title": r.get("title") or "",
                                                 "from": f"{_clock(r['source_start_ms'])}–{_clock(r['source_end_ms'])}"}
                                                for r in rows]}
            except (ValueError, KeyError, TypeError):
                pass
    cuts = {c.get("cut_id"): c for c in eid.get("cuts") or []}
    segs = {s.get("segment_id"): s for s in eid.get("transcript_segments") or []}
    rows, at = [], 0.0
    for cid in rec.get("cut_ids") or []:
        c = cuts.get(cid) or {}
        try:
            a, b = float(c.get("source_start_ms")), float(c.get("source_end_ms"))
        except (TypeError, ValueError):
            return None
        ids = c.get("source_segment_ids") or []
        if isinstance(ids, str):
            ids = re.findall(r"SEG_\d+", ids)
        words = " ".join((segs.get(s) or {}).get("original_text") or "" for s in ids[:1]).split()
        rows.append({"at": _clock(at), "title": " ".join(words[:8]) + ("…" if len(words) > 8 else ""),
                     "from": f"{_clock(a)}–{_clock(b)}"})
        at += b - a
    return {"exact": False, "rows": rows} if len(rows) > 0 else None
