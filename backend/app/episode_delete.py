"""Delete an episode from the home page, with a way back.

Deleting moves the episode's whole folder out of Episode Workspaces into Podcast Brain/Deleted Episodes,
so it disappears from every screen but nothing is lost: Restore moves it back. Delete for good removes
the folder from Deleted Episodes. The episode's number stays used in the ID ledger either way, so it is
never given to a new episode. Each change records a workspace checkpoint, as the other actions do.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from . import store
from .actions import ActionError, _lock, _run, now_ist
from .config import episodes_dir, library, workspace_root

EP_RE = re.compile(r"EP_\d{4}")


def deleted_dir() -> Path:
    return library() / "Deleted Episodes"


def _name(ep: str) -> str:
    try:
        eid = store.load_eid(ep)
    except Exception:  # noqa: BLE001  (a damaged dossier can still be deleted)
        return ep
    e = eid.get("episode") or {}
    if e.get("episode_title"):
        return e["episode_title"]
    guests = [s.get("display_name") for s in eid.get("speakers") or [] if (s.get("speaker_role") or "").upper() == "GUEST" and s.get("display_name")]
    return f"{' and '.join(guests)} episode" if guests else ep


def _busy(ep: str) -> str | None:
    from .engine import auto, runner
    from . import transcribe
    if auto.state(ep).get("on"):
        return "Claude is working on this episode on its own. Pause it on the episode's page first."
    if any(r.get("status") in ("running", "executing") for r in runner.runs_for(ep)):
        return "Claude is in the middle of a task on this episode. Wait for it to finish, then delete."
    if transcribe.active(ep):
        return "This episode is being transcribed. Stop the transcription first."
    return None


def _checkpoint(note: str) -> dict:
    return _run([str(workspace_root() / "operator" / "operator_kit.py"), "checkpoint", str(workspace_root()), "--note", note])


def delete(ep: str) -> dict:
    if not EP_RE.fullmatch(ep or ""):
        raise ActionError("That isn't an episode.")
    src = episodes_dir() / ep
    if not src.is_dir():
        raise ActionError(f"There is no episode {ep}.")
    why = _busy(ep)
    if why:
        raise ActionError(why)
    name = _name(ep)
    with _lock:
        dest = deleted_dir() / ep
        if dest.exists():
            raise ActionError(f"Deleted Episodes already has a folder called {ep}. Move it away first.")
        deleted_dir().mkdir(exist_ok=True)
        shutil.move(str(src), str(dest))
        (dest / "deleted.json").write_text(json.dumps({"episode_id": ep, "name": name, "deleted_at": now_ist()}, indent=1, ensure_ascii=False),
                                          encoding="utf-8")
        cp = _checkpoint(f"{ep}: deleted in the Operator Console (moved to Deleted Episodes; restorable)")
    return {"ok": True, "episode_id": ep, "name": name, "checkpoint": cp["output"],
            "message": f"Deleted {name}. You can restore it from Recently deleted on the home page."}


def listing() -> list[dict]:
    d = deleted_dir()
    out = []
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if p.is_dir() and EP_RE.fullmatch(p.name):
                info = {}
                try:
                    info = json.loads((p / "deleted.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pass
                out.append({"episode_id": p.name, "name": info.get("name") or p.name, "deleted_at": info.get("deleted_at")})
    return sorted(out, key=lambda x: x.get("deleted_at") or "", reverse=True)


def _deleted(ep: str) -> Path:
    if not EP_RE.fullmatch(ep or ""):
        raise ActionError("That isn't an episode.")
    p = deleted_dir() / ep
    if not p.is_dir():
        raise ActionError(f"{ep} isn't in Recently deleted.")
    return p


def restore(ep: str) -> dict:
    with _lock:
        src = _deleted(ep)
        dest = episodes_dir() / ep
        if dest.exists():
            raise ActionError(f"There is already an episode {ep}, so this one can't go back. Nothing was moved.")
        (src / "deleted.json").unlink(missing_ok=True)
        shutil.move(str(src), str(dest))
        cp = _checkpoint(f"{ep}: restored from Deleted Episodes in the Operator Console")
    return {"ok": True, "episode_id": ep, "name": _name(ep), "checkpoint": cp["output"], "message": f"Restored {_name(ep)}."}


def erase(ep: str, confirm: str) -> dict:
    if confirm != ep:
        raise ActionError("Confirm which episode to delete for good.")
    with _lock:
        src = _deleted(ep)
        name = listing_name(src)
        shutil.rmtree(src)
        cp = _checkpoint(f"{ep}: deleted for good in the Operator Console")
    return {"ok": True, "episode_id": ep, "checkpoint": cp["output"], "message": f"Deleted {name} for good."}


def listing_name(p: Path) -> str:
    try:
        return json.loads((p / "deleted.json").read_text(encoding="utf-8")).get("name") or p.name
    except (OSError, ValueError):
        return p.name
