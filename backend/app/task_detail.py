"""Everything about one task, for the Task detail page: the package that went out, every reply that came back,
the receipts, the proposal report, SYNC.md, and what the merge changed. Read-only."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import store
from .engine import runner

TEXT_EXT = (".txt", ".md", ".json", ".csv", ".srt", ".sh", ".log")
MAX_TEXT = 400_000


def _file(p: Path, base: Path) -> dict:
    d = {"name": p.name, "path": str(p.relative_to(base)), "bytes": p.stat().st_size}
    if p.suffix.lower() in TEXT_EXT:
        t = p.read_text(encoding="utf-8", errors="replace")
        d["text"] = t if len(t) <= MAX_TEXT else t[:MAX_TEXT] + "\n…(cut here; open the file for the rest)"
    return d


def _task_dir(ep: str, task_id: str) -> Path | None:
    base = store.episode_dir(ep) / "Component Outputs"
    for comp in base.iterdir() if base.is_dir() else []:
        if (comp / task_id).is_dir():
            return comp / task_id
    return None


def _merged_into(ep: str, task_id: str) -> list[dict]:
    """EID versions whose activity log mentions this task (handoff, merge entries)."""
    eid = store.load_eid(ep)
    seen = {}
    for a in eid.get("activity_log") or []:
        if a.get("task_id") == task_id or task_id in str(a.get("reason") or "") or task_id in str(a.get("notes") or ""):
            seen.setdefault(a.get("action"), []).append({"activity_id": a.get("activity_id"), "object_id": a.get("object_id"),
                                                         "at": a.get("timestamp"), "reason": a.get("reason")})
    return [{"action": k, "count": len(v), "entries": v[:50]} for k, v in seen.items()]


def detail(ep: str, task_id: str) -> dict:
    if not re.fullmatch(r"TSK_\d{4,}", task_id or ""):
        raise ValueError("Not a task ID.")
    t = _task_dir(ep, task_id)
    if t is None:
        raise ValueError(f"{task_id} has no folder in this episode.")
    ep_dir = store.episode_dir(ep)
    out_dir, in_dir = t / "OUT", t / "IN"
    starter = next(iter(sorted(out_dir.glob("*_starter.txt"))), None) if out_dir.is_dir() else None
    package = [_file(p, ep_dir) for p in sorted(out_dir.rglob("*")) if p.is_file() and p != starter] if out_dir.is_dir() else []
    for f in package:   # the EID snapshot is large and is the dossier itself; show its size, not its text
        if re.search(r"_eid_v\d+\.json$", f["name"]):
            f.pop("text", None)
    replies = []
    if in_dir.is_dir():
        for p in sorted(in_dir.glob("reply_*.md")):
            n = p.stem
            rec = in_dir / f"{n}_RECEIPT.json"
            js = in_dir / f"{n}_output.json"
            replies.append({"name": p.name, "text": _file(p, ep_dir).get("text"),
                            "receipt": json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else None,
                            "json": json.loads(js.read_text(encoding="utf-8")) if js.exists() else None})
    extras = [_file(p, ep_dir) for p in sorted(t.glob("*")) if p.is_file()]
    run = next((r for r in runner.runs_for(ep) if r.get("task_id") == task_id), None)
    if run:
        run = {k: v for k, v in run.items() if k not in ("log",)} | {"log": (run.get("log") or [])[-60:]}
    return {"episode_id": ep, "task_id": task_id, "component": t.parent.name, "folder": str(t.relative_to(ep_dir)),
            "starter": _file(starter, ep_dir) if starter else None, "package": package, "replies": replies,
            "files": extras, "run": run, "merged": _merged_into(ep, task_id)}
