"""Ask for changes: the editor's own words about what to change in a piece.

The documents give no dossier field for an editor's change request, so, like the quote pick, it is
recorded only in the decision log ("Change request: REL_0001 v3: …"). The planner reads it there and
plans a revision of that version, sending the editor's words to the component. Once the revised
version is merged the request no longer matches the current version, so it is done.
"""
from __future__ import annotations

import re

from . import actions, derive, store
from .actions import EDITOR, now_ist

ROW = re.compile(r"Change request: ((?:REL|CAR|CMP|QTV)_\d+) v(\d+): (.*)$", re.S)


def requests(ep: str) -> dict[tuple[str, int], str]:
    """(piece id, version) -> the editor's words. Later rows for the same version add to earlier ones."""
    out: dict[tuple[str, int], str] = {}
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    if not p.exists():
        return out
    for line in reversed(p.read_text(encoding="utf-8").splitlines()):  # newest rows are at the top
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if len(cells) > 2:
            m = ROW.match(cells[1])
            if m:
                key = (m.group(1), int(m.group(2)))
                text = m.group(3).replace("\\|", "|")
                out[key] = f"{out[key]} Also: {text}" if key in out else text
    return out


def open_for(ep: str, eid: dict) -> dict[str, str]:
    """Piece id -> request text, for requests made on the piece's current version."""
    reqs = requests(ep)
    out = {}
    for _, r in derive.assets(eid):
        aid = derive.asset_id(r)
        t = reqs.get((aid, int(r.get("object_version") or 0)))
        if t:
            out[aid] = t
    return out


def record(ep: str, object_id: str, text: str) -> dict:
    text = " ".join((text or "").split())
    if len(text) < 5:
        raise actions.ActionError("Say what should change, in a sentence or two.")
    if len(text) > 1500:
        raise actions.ActionError("Keep it under 1,500 characters.")
    eid = store.load_eid(ep)
    rec = next((r for _, r in derive.assets(eid) if derive.asset_id(r) == object_id), None)
    if rec is None:
        raise actions.ActionError(f"{object_id} is not a reel, carousel, compilation or quote version.")
    v = int(rec.get("object_version") or 0)
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    head = (f"# Decision Log — {ep}\n\n| Date-time | Decision | Object and version | Reason | "
            "Decided by | Related |\n|---|---|---|---|---|---|\n")
    esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    with actions._lock:
        lines = (p.read_text(encoding="utf-8") if p.exists() else head).split("\n")
        idx = next((i for i, l in enumerate(lines) if l.startswith("|---")), len(lines) - 1)
        lines.insert(idx + 1, f"| {now_ist()} | Change request: {object_id} v{v}: {esc(text)} | {object_id} v{v} | "
                              f"Editor asked for changes | {EDITOR} (Operator Console) | change request (no EID field for it; "
                              f"EID v{int(eid.get('eid_version') or 0):04d} unchanged) |")
        p.write_text("\n".join(lines), encoding="utf-8")
    return {"ok": True, "message": "Sent. Claude will revise it, check it again, and bring it back to your to-do list.",
            "object_id": object_id, "object_version": v}
