"""What Podcast Brain is doing on one episode, in plain sentences, for the activity panel.

Read-only. It re-words what the Claude runs, the transcription jobs and the Google Drive imports
already record, newest last, and works out a progress bar for whatever is happening now.
"""
from __future__ import annotations

import re

from . import derive, drive, store, transcribe
from .engine import runner

# What a Claude run is doing, by engine step kind
STEP_WORDS = {
    "IM": "filing the episode's files",
    "TI": "reading the transcript and working out who is speaking",
    "DISCOVERY": "looking for post ideas in the conversation",
    "CLAIM_SWEEP": "finding the facts people state",
    "VERIFY": "fact-checking",
    "DEVELOP": "writing a piece",
    "QC": "quality-checking a piece",
    "REVISION": "fixing a piece",
    "PRODUCTION": "making the video files",
}
CODE_RE = re.compile(r"\b(?:TSK|REL|CAR|CMP|QTV|OPP|CLM|SFL|SPK|SEG|TRV|AST|APR|ACT)_\d{4}\b")
RUN_ACTIVE = ("starting", "running", "executing")
RUN_ENDED = {
    "replied": "Claude has finished this step. Its work is being checked and added to the episode.",
    "merged": "Done, and added to the episode.",
    "discarded": "Set aside, not added to the episode. This step will be done again.",
    "paused_limit": "Paused: your Claude plan reached its usage limit. Nothing is lost. Press Resume on Run once it resets.",
    "interrupted": "Stopped when the console was closed. Press Resume on Run to carry on.",
    "failed_turn": "Claude ran into a problem. Open Run to see it.",
    "failed": "It didn't start. Podcast Brain tries again, and stops after 3 tries in a row.",
    "needs_you": "It needs you to look at Claude's last answer on Run.",
    "no_json": "Claude's last answer was missing a part. Open Run to send the correction.",
}


FORMAT_WORDS = {"REEL": "a reel", "CAROUSEL": "a carousel", "QUOTE": "a quote card", "QUOTE_CARD": "a quote card",
                "COMPILATION": "a compilation"}
PREFIX_WORDS = {"REL": "reel", "CAR": "carousel", "QTV": "quote card", "QOT": "quote card", "CMP": "compilation"}


def _piece_of(step: dict) -> str | None:
    """'a carousel', 'the reel' and so on, from the step's targets or the codes in its title."""
    t = step.get("targets") or {}
    fmt = (t.get("format") or "").upper()
    if fmt in FORMAT_WORDS:
        return FORMAT_WORDS[fmt]
    for code in re.findall(r"\b(REL|CAR|QTV|QOT|CMP)_\d{4}\b", " ".join([step.get("title") or "", str(t.get("object_id") or "")])):
        return "the " + PREFIX_WORDS[code]
    return None


def _what(step: dict | None) -> str:
    """What Claude is doing, in words anyone gets at a glance: 'creating a carousel', 'cutting the reel'."""
    step = step or {}
    kind, piece = step.get("kind") or "", _piece_of(step or {})
    if kind == "DEVELOP" and piece:
        return f"creating {piece}"
    if kind == "QC" and piece:
        return f"quality-checking {piece}"
    if kind == "REVISION" and piece:
        return f"fixing {piece}"
    if kind == "PRODUCTION":
        return "cutting the reel videos" if piece in (None, "a reel", "the reel") else f"making {piece}"
    if kind == "STATUS_WRITE" and piece:
        return f"sending {piece} for its quality check"
    if kind == "VERIFY" and piece:
        return f"fact-checking a claim in {piece}"
    if kind == "CLAIM_SWEEP":
        return "noting the facts said in an idea's clips"
    return STEP_WORDS.get(kind, (step.get("title") or "the next step").rstrip(".").lower())


def _idea(step: dict | None, eid: dict) -> str | None:
    oid = ((step or {}).get("targets") or {}).get("opportunity_id")
    if not oid:
        m = re.search(r"\bOPP_\d{4}\b", (step or {}).get("title") or "")
        oid = m.group(0) if m else None
    o = next((x for x in eid.get("content_opportunities") or [] if x.get("opportunity_id") == oid), None)
    return (o or {}).get("working_title")


def _named(step: dict | None, eid: dict) -> tuple[str | None, str | None]:
    """The piece a step works on, as the editor sees it on Pieces ("Carousel 1"), and its title."""
    t = (step or {}).get("targets") or {}
    oid = t.get("object_id")
    if not oid:
        m = re.search(r"\b(?:REL|CAR|QTV|CMP)_\d{4}\b", (step or {}).get("title") or "")
        oid = m.group(0) if m else None
    if not oid:
        return None, None
    from .todo import Namer
    nm = Namer(eid)
    name = nm.piece(oid)
    title = nm.title(oid) or next((q.get("quote_text") for q in eid.get("quote_versions") or [] if q.get("quote_version_id") == oid), None)
    return (name if name != oid else None), (title[:90] if title else None)


def _plain(text: str) -> str:
    # "TSK_0151: the video script…" lost its code and kept the colon (Shashank's screenshot, 2026-12-15)
    return re.sub(r"^[\s:·-]+", "", re.sub(r"\s+", " ", CODE_RE.sub("", text or ""))).strip()


def _mins(s: float | None) -> str | None:
    if not s or s <= 0:
        return None
    m = max(1, round(s / 60))
    return f"about {m} minute{'s' if m != 1 else ''} left"


def _run_lines(r: dict) -> list[dict]:
    what = _what(r.get("step"))
    total = r.get("turns_total") or 0
    lines = [{"at": r.get("started_at"), "text": f"Started {what}."}]
    for entry in r.get("log") or []:
        t = entry.get("text") or ""
        if t.startswith("Message ") and "not answered" in t:
            lines.append({"at": entry["at"], "text": "Claude couldn't answer a message."})
        elif t.startswith("Dispatch status change"):
            lines.append({"at": entry["at"], "text": "Updated the episode's records."})
    for rep in r.get("replies") or []:
        n = rep.get("after_message")
        of = f" of {total}" if total else ""
        lines.append({"at": rep.get("at"), "text": f"{what[0].upper()}{what[1:]}: part {n}{of} done." if n else "Claude answered."})
    status = r.get("status")
    if status in RUN_ENDED:
        lines.append({"at": r.get("finished_at") or r.get("paused_at") or (lines[-1]["at"] if lines else None),
                      "text": RUN_ENDED[status], "tone": "warn" if status not in ("replied", "merged") else "done"})
    return lines


def activity(ep: str) -> dict:
    from .engine import auto
    try:
        eid = store.load_eid(ep)
    except Exception:  # noqa: BLE001 - an episode without a dossier yet
        eid = {}
    lines: list[dict] = []
    now = None  # what is happening right now, with a progress bar

    for r in runner.runs_for(ep)[:6]:
        lines += _run_lines(r)
        if r.get("status") in RUN_ACTIVE and now is None:
            sent, total = r.get("turns_sent") or 0, r.get("turns_total") or 0
            m = re.search(r"Message (\d+) of (\d+)", r.get("message") or "")
            current = f"Waiting for Claude's answer to message {m.group(1)} of {m.group(2)}." if m else _plain(r.get("message"))
            idea = _idea(r.get("step"), eid)
            what = _what(r.get("step"))
            name, title = _named(r.get("step"), eid)
            if name:  # say which piece: "quality-checking Carousel 1: “Build first…”" (Shashank, 2026-12-10)
                what = (f"cutting {name}'s video" if (r.get("step") or {}).get("kind") == "PRODUCTION"
                        else re.sub(r"\b(?:a|the) (?:reel|carousel|quote card|compilation)\b", name, what, count=1))
                idea = idea or title
            now = {"title": f"Claude is {what}" + (f": “{idea}”" if idea else ""), "detail": current,
                   "done": sent, "total": total or None, "unit": "messages"}
        elif r.get("status") in ("paused_limit", "interrupted") and now is None:
            now = {"title": f"{'Paused' if r['status'] == 'paused_limit' else 'Stopped'} while {_what(r.get('step'))}",
                   "detail": RUN_ENDED[r["status"]],
                   "done": r.get("turns_sent") or 0, "total": r.get("turns_total") or None, "unit": "messages", "paused": True}

    for j in transcribe.jobs_for(ep):
        lines.append({"at": j.get("started_at"), "text": "Started writing the transcript from the recording."})
        if j.get("status") == "done":
            lines.append({"at": (j.get("result") or {}).get("finished_at") or j.get("started_at"), "text": "Transcript draft written.", "tone": "done"})
        elif j.get("status") in ("stopped", "failed"):
            lines.append({"at": j.get("started_at"), "text": _plain(j.get("message")) or "The transcription stopped.", "tone": "warn"})
        elif j.get("status") in ("waiting", "running") and now is None:
            now = {"title": "Writing the transcript from the recording", "detail": " · ".join(
                x for x in [_plain(j.get("message")), _mins(j.get("eta_seconds"))] if x),
                "done": round(j.get("done") or 0), "total": round(j["total"]) if j.get("total") else None, "unit": "seconds of audio"}

    for j in drive.jobs_for(ep):
        name = (j.get("result") or {}).get("file_name") or "a file"
        lines.append({"at": j.get("started_at"), "text": "Started downloading a file from Google Drive."})
        if j.get("status") == "done":
            lines.append({"at": (j.get("result") or {}).get("imported_at") or j.get("started_at"),
                          "text": f"Downloaded and checked {name}.", "tone": "done"})
        elif j.get("status") == "failed":
            lines.append({"at": j.get("started_at"), "text": "The download stopped: " + _plain(j.get("message")), "tone": "warn"})
        elif now is None:
            now = {"title": "Downloading from Google Drive", "detail": _plain(j.get("message")),
                   "done": round((j.get("bytes") or 0) / 1e6), "total": round(j["total"] / 1e6) if j.get("total") else None,
                   "unit": "MB"}

    lines = sorted((x for x in lines if x.get("at")), key=lambda x: x["at"])[-40:]
    stages = derive.pipeline(ep)["stages"]
    done = sum(s["status"] == "DONE" for s in stages)
    auto_on = bool(auto.state(ep).get("on"))
    waiting = auto.state(ep).get("waiting_for_you")
    if now is None and auto_on and waiting:
        # auto-run is on but stopped at something: say so, never "the next step starts in a few seconds"
        now = {"title": "Waiting", "detail": _plain(waiting), "done": 0, "total": None, "unit": "messages", "paused": True}
    if now is None and auto_on:
        # between two steps: auto-run picks the next one within seconds, so don't say nothing is happening
        now = {"title": "Getting the next step ready", "detail": "Claude's last step is done. The next one starts in a few seconds.",
               "done": 0, "total": None, "unit": "messages"}
    if now and now.get("total"):
        now["percent"] = max(0, min(100, round(100 * now["done"] / now["total"])))
    return {"episode_id": ep, "now": now, "lines": lines, "auto_on": auto_on,
            "episode": {"done": done, "total": len(stages),
                        "next": next((s["label"] for s in stages if s["status"] != "DONE"), None)}}
