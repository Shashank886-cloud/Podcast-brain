"""Quote pick: which developed quote versions go on to QC. The documents leave this choice to the editor and give no
EID field for it, so it is recorded only in the decision log (one row per quote version); the planner reads it there."""
from __future__ import annotations

from . import actions, store
from .actions import EDITOR, now_ist
from .engine import plan


def pending(ep: str) -> list[dict]:
    eid = store.load_eid(ep)
    picks = plan.quote_picks(ep)
    done = {q.get("object_id") for q in eid.get("qc_records") or []}
    out = []
    for q in eid.get("quote_versions") or []:
        qid = q["quote_version_id"]
        if qid in done:
            continue
        out.append({"quote_version_id": qid, "quote_id": q.get("quote_id"), "object_version": q.get("object_version"),
                    "text": q.get("quote_text"), "language": q.get("language"), "version_type": q.get("version_type"),
                    "selection_tier": q.get("selection_tier"), "picked": picks.get(qid)})
    return out


def record(ep: str, items: list[dict], reason: str) -> dict:
    reason = (reason or "").strip()
    if not reason:
        raise actions.ActionError("Write a short reason for your pick: it goes in the decision log.")
    known = {q["quote_version_id"]: q for q in pending(ep)}
    rows = []
    for it in items or []:
        qid = it.get("quote_version_id")
        if qid not in known:
            raise actions.ActionError(f"{qid} is not a quote version waiting for a pick.")
        if it.get("to_qc") not in (True, False):
            raise actions.ActionError(f"Choose yes or no for {qid}.")
        rows.append((qid, bool(it["to_qc"]), known[qid]["object_version"]))
    if not rows:
        raise actions.ActionError("Choose at least one quote version.")
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    text = p.read_text(encoding="utf-8") if p.exists() else (f"# Decision Log — {ep}\n\n| Date-time | Decision | Object and version | Reason | "
                                                            "Decided by | Related |\n|---|---|---|---|---|---|\n")
    lines = text.split("\n")
    idx = next((i for i, l in enumerate(lines) if l.startswith("|---")), len(lines) - 1)
    t = now_ist()
    esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    eid_v = store.load_eid(ep).get("eid_version")
    new = [f"| {t} | Quote pick: {qid} {'goes' if go else 'does not go'} to QC | {qid} v{v} | {esc(reason)} | {EDITOR} (Operator Console) | "
           f"quote pick (no EID field for it; EID v{int(eid_v):04d} unchanged) |" for qid, go, v in rows]
    lines[idx + 1:idx + 1] = new
    with actions._lock:
        p.write_text("\n".join(lines), encoding="utf-8")
    return {"ok": True, "rows": len(new), "message": f"Recorded {len(new)} quote pick(s) in the decision log. The dossier is unchanged."}
