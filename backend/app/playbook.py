"""The show's reel playbook: the editor's own rules for which moments become reels and how they are cut.

Shashank, 2026-12-11: "train podcast brain on WHAT KIND OF REELS we want it to cut, what kind of hooks we use,
what to look for while cutting reels". The playbook is plain text the editor reads and edits in Settings. It is
kept on this computer next to the settings (data/reel_playbook.md); until the editor saves their own, the
starting version shipped with the console (reel_playbook_default.md) is used. Claude reads it every time it looks
for ideas in an episode and every time it plans, revises or checks a reel, together with what the editor decided
about reels before (picked, turned down, changes asked for), so it learns the show's taste from use."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import store

DEFAULT = Path(__file__).with_name("reel_playbook_default.md")
MAX_CHARS = 40_000
LEARNED_MAX = 30   # newest decisions passed to Claude


def path() -> Path:
    from .engine import settings
    return settings.path().parent / "reel_playbook.md"


def text() -> str:
    p = path()
    if p.exists():
        t = p.read_text(encoding="utf-8").strip()
        if t:
            return t
    return DEFAULT.read_text(encoding="utf-8").strip()


def info() -> dict:
    p = path()
    own = p.exists() and bool(p.read_text(encoding="utf-8").strip())
    return {"text": text(), "edited": own,
            "saved_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes") if own else None,
            "learned": learned()}


def save(new: str) -> dict:
    new = (new or "").replace("\r\n", "\n").strip()
    if not new:
        raise ValueError("The playbook can't be empty. Use \"Go back to the starting version\" instead.")
    if len(new) > MAX_CHARS:
        raise ValueError(f"The playbook is too long ({len(new):,} characters). Keep it under {MAX_CHARS:,}.")
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new + "\n", encoding="utf-8")
    return info()


def reset() -> dict:
    p = path()
    if p.exists():
        p.unlink()
    return info()


# ---------------------------------------------------------------- learning from the editor's decisions

_CONSOLE_MADE = "(Set up by the console"   # change requests the console writes itself, not the editor's taste


def _title(o: dict) -> str:
    return str(o.get("title") or o.get("working_title") or o.get("opportunity_id"))


def _name(ep: str) -> str:
    """Plain words on screen: the guest's episode, or "Episode 3" when no guest is typed yet."""
    from .engine import settings
    guest = settings.people_for(ep)["guest"]
    return f"{guest} episode" if guest else f"Episode {int(ep.split('_')[1])}"


def learned(episodes: list[str] | None = None) -> list[dict]:
    """What the editor decided about reels on every episode, newest first: ideas picked as reels, ideas turned
    down, finished reels approved, and changes asked for on reels (in the editor's own words)."""
    from . import change_request
    out: list[dict] = []
    for ep in episodes if episodes is not None else store.episode_ids():
        try:
            eid = store.load_eid(ep)
        except Exception:  # noqa: BLE001 - an episode without a dossier yet has nothing to learn from
            continue
        opps = {o.get("opportunity_id"): o for o in eid.get("content_opportunities") or []}
        reels = {r.get("reel_id"): r for r in eid.get("reels") or []}
        for a in eid.get("approvals") or []:
            oid, when = a.get("object_id"), str(a.get("decision_at") or "")
            conds = " ".join(str(c) for c in a.get("conditions") or [])
            if oid in opps and a.get("approval_type") == "EDITORIAL":
                o = opps[oid]
                offered = [f.get("format") for f in o.get("format_recommendations") or []]
                if a.get("approval_status") == "APPROVED" and "REEL" in conds:
                    out.append({"episode": ep, "when": when, "kind": "picked", "text": f"Picked as a reel: \"{_title(o)}\""})
                elif a.get("approval_status") == "REJECTED" and "REEL" in offered:
                    out.append({"episode": ep, "when": when, "kind": "declined", "text": f"Turned down: \"{_title(o)}\""})
                elif a.get("approval_status") == "APPROVED" and "REEL" in offered:
                    out.append({"episode": ep, "when": when, "kind": "not_reel",
                                "text": f"Offered as a reel but made into something else: \"{_title(o)}\""})
            elif oid in reels and a.get("approval_status") == "APPROVED" and a.get("approval_type") in ("EDITORIAL", "PUBLICATION"):
                r = reels[oid]
                o = opps.get(r.get("opportunity_id")) or {}
                out.append({"episode": ep, "when": when, "kind": "approved",
                            "text": f"Approved the finished reel \"{_title(o) if o else oid}\" (hook: {r.get('hook') or 'none'})"})
        try:
            asks = change_request.requests(ep)
        except Exception:  # noqa: BLE001
            asks = {}
        for (aid, v), words in asks.items():
            if aid.startswith("REL_") and not words.startswith(_CONSOLE_MADE):
                r = reels.get(aid) or {}
                o = opps.get(r.get("opportunity_id")) or {}
                out.append({"episode": ep, "when": "", "kind": "change",
                            "text": f"Asked for changes on the reel \"{_title(o) if o else aid}\": «{words.strip()}»"})
    seen, uniq = set(), []
    for x in sorted(out, key=lambda x: (x["episode"], x["when"]), reverse=True):
        key = (x["episode"], x["text"])
        if key not in seen:
            seen.add(key)
            uniq.append({**x, "episode_name": _name(x["episode"])})
    return uniq


def for_claude(stage: str) -> str:
    """The block Claude reads: the playbook, then the editor's past reel decisions."""
    what = {"discovery": "when you choose which moments of this episode are reel ideas and which format each idea suits",
            "reel": "when you plan this reel: the moment, the hook, where it starts and ends, and what to trim",
            "qc": "when you check this reel: judge it against the show's playbook as well as the general framework"}[stage]
    past = learned()[:LEARNED_MAX]
    lines = [f"THE SHOW'S REEL PLAYBOOK (the editor's own rules; follow it {what}. Where it differs from the "
             "general Document 03 defaults, the playbook wins, except that a hook must never promise what the reel "
             "doesn't deliver and a trim must never change what the speaker meant):", "<<<PLAYBOOK", text(), "PLAYBOOK>>>"]
    if past:
        lines += ["", "What the editor decided about reels before (newest first). Learn the taste from these; don't repeat them:"]
        lines += [f"- {x['episode_name']}: {x['text']}" for x in past]
    return "\n".join(lines)
