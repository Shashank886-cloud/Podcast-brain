"""A production task targets one exact version of a piece. When the piece is revised, the old task is blocked and a
replacement made for the new version (Doc 02 §28.4). The console does this by itself when the editor's approvals are
on the new version, so a revised reel isn't left waiting with no task to cut it."""
from __future__ import annotations

import copy

from . import actions
from .engine.plan import ASSET_BY_TYPE


def stale(eid: dict) -> list[dict]:
    """Production tasks whose piece has moved on to a newer version, with no task for that version yet."""
    prds = eid.get("production_tasks") or []
    out = []
    for t in prds:
        if t.get("production_status") in ("COMPLETED", "BLOCKED", "FAILED", "CANCELLED"):
            continue
        coll, idf = ASSET_BY_TYPE.get(t.get("target_object_type"), (None, None))
        target = next((a for a in eid.get(coll) or [] if a.get(idf) == t.get("target_object_id")), None) if coll else None
        if not target or t.get("target_object_version") == target.get("object_version"):
            continue
        cur_v = target.get("object_version")
        if any(x.get("target_object_id") == t["target_object_id"] and x.get("target_object_version") == cur_v for x in prds):
            continue
        out.append(t)
    return out


def build_replace(b, p: dict) -> str:
    pid = p.get("production_task_id")
    old = b.find("production_tasks", "production_task_id", pid)
    if old not in stale(b.eid):
        raise actions.ActionError(f"{pid} already targets the current version of its piece.")
    coll, idf = ASSET_BY_TYPE[old["target_object_type"]]
    target = b.find(coll, idf, old["target_object_id"])
    new = copy.deepcopy(old)
    nid = b._id("PRD")
    new.update({"production_task_id": nid, "object_version": 1, "target_object_version": target.get("object_version"),
                "production_status": "NOT_READY", "output_asset_ids": [], "output_duration_ms": None, "execution_log": None,
                "created_at": b.t, "updated_at": b.t, "completed_at": None})
    for k in ("cut_ids", "source_segment_ids", "sensitivity_flag_ids", "timestamp_status"):
        if k in target and target.get(k) is not None:
            new[k] = copy.deepcopy(target[k])
    new["required_approval_ids"] = [a["approval_id"] for a in b.eid.get("approvals") or []
                                    if a.get("object_id") == target.get(idf) and a.get("object_version") == target.get("object_version")
                                    and a.get("approval_status") == "APPROVED"]
    b.eid["production_tasks"].append(new)
    b.changes.append({"object_id": nid, "object_type": "PRODUCTION_TASK", "field": "(new record)", "before": None, "after": new,
                      "object_version": 1})
    b.activity("OBJECT_CREATED", nid, "PRODUCTION_TASK", 1, pid, nid,
               f"Replaces {pid}, which targeted v{old.get('target_object_version')} of {target.get(idf)}", "authorised editor")
    b.set_field(old, pid, "PRODUCTION_TASK", "production_status", "BLOCKED")
    b.activity("STATUS_CHANGED_BY_RULE", pid, "PRODUCTION_TASK", old.get("object_version"), old.get("production_status"), "BLOCKED",
               f"{target.get(idf)} is now v{target.get('object_version')}; replaced by {nid} (Doc 02 §28.4)", "authorised editor")
    b.decision(f"Production task {pid} replaced by {nid} for {target.get(idf)} v{target.get('object_version')}", f"{pid}, {nid}",
               "Doc 02 §28.4: a production task targets an exact version", target.get(idf))
    return f"Made a new video task for {target.get(idf)} v{target.get('object_version')} ({nid}, replacing {pid})"


actions.register("replace_production_task", build_replace)
