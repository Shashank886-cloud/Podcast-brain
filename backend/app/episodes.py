"""Create a new episode workspace (workspace.py new-episode), behind the same preview and confirm."""
from __future__ import annotations

import uuid

from . import store
from .actions import ActionError, _lock, _next_free, _run, _tk
from .config import library, workspace_root

_previews: dict[str, dict] = {}


def _ledger_key() -> tuple:
    led = library() / "id_ledger"
    return (store.sha256(led / "next_free.csv"), store.sha256(led / "reservation_log.csv"))


def preview(title: str, podcast: str) -> dict:
    title, podcast = (title or "").strip(), (podcast or "").strip()
    if not title:
        raise ActionError("Give the episode a working title. You can change it later.")
    with _lock:
        nf = _next_free()
        key = _ledger_key()
    ep = f"EP_{nf['EP']:04d}"
    act = f"ACT_{nf['ACT']:04d}"
    pid = uuid.uuid4().hex
    res = {
        "preview_id": pid, "episode_id": ep, "title": title, "podcast": podcast,
        "summary": f"Create episode {ep}: “{title}”",
        "steps": [
            f"Reserve the episode ID {ep} and the activity ID {act} in the ID ledger.",
            f"Create the folder Episode Workspaces/{ep} with its standard sub-folders.",
            f"Write the first dossier, {ep}_eid_v0001.json, with the title and podcast name and one activity entry.",
            "Copy the blank decision log, defect log, test log, rights file and validator settings into it.",
            "Record a workspace checkpoint.",
        ],
        "note": "Before the engine writes any status on this episode, it will ask you which versioning convention to use.",
    }
    _previews[pid] = {"key": key, "res": res}
    return res


def confirm(preview_id: str) -> dict:
    pv = _previews.pop(preview_id, None)
    if not pv:
        raise ActionError("This preview has expired. Open New episode again.")
    res = pv["res"]
    with _lock:
        if _ledger_key() != pv["key"]:
            raise ActionError("The ID ledger changed since the preview, so the episode number may differ. Nothing was written. Preview again.")
        steps = []
        r = _run([_tk("workspace.py"), "new-episode", str(library()), "--title", res["title"], "--podcast", res["podcast"]])
        steps.append({"step": "workspace.py new-episode", "ok": r["exit_code"] == 0, **r})
        if r["exit_code"] != 0:
            return {"ok": False, "steps": steps, "message": "Creating the episode failed. See the output below."}
        made = r["output"].split("Episode ", 1)[-1].split(" ", 1)[0]
        cp = _run([str(workspace_root() / "operator" / "operator_kit.py"), "checkpoint", str(workspace_root()),
                   "--note", f"{made}: new episode created in the Operator Console"])
        steps.append({"step": "operator_kit.py checkpoint", "ok": cp["exit_code"] == 0, **cp})
    ok = all(s["ok"] for s in steps)
    return {"ok": ok, "episode_id": made, "steps": steps,
            "message": f"Created {made}." + ("" if ok else " The checkpoint failed; see the output.")}
