"""Shows a video being cut on its piece's card: a stage in plain words and a progress figure (Shashank, 2026-12-10:
"it should show somewhere that it is happening in the section of that reel in the pieces section like a taskbar").
The cut itself is a script Claude writes, so there is no exact percentage. While the script runs, the figure grows
with time against an expected length and stops at 90 until the cut is done."""
from __future__ import annotations

import time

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


def for_episode(ep: str, seconds_of: dict[str, float | None] | None = None) -> dict[str, dict]:
    """object_id -> {"text", "percent"} for every piece whose video is being made right now."""
    out: dict[str, dict] = {}
    for r in runner.runs_for(ep):
        step = r.get("step") or {}
        oid = (step.get("targets") or {}).get("object_id")
        if r.get("component") != "Production Engine" or not oid or r.get("status") not in ACTIVE or oid in out:
            continue
        out[oid] = stage(r, (seconds_of or {}).get(oid))
    return out
