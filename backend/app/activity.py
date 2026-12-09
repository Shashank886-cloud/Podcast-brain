"""What Podcast Brain is doing on one episode, in plain sentences, for the activity panel.

Read-only. It re-words what the Claude runs, the transcription jobs and the Google Drive imports
already record, newest last, and works out a progress bar for whatever is happening now.
"""
from __future__ import annotations

import re

from . import derive, drive, transcribe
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


def _what(step: dict | None) -> str:
    step = step or {}
    return STEP_WORDS.get(step.get("kind") or "", (step.get("title") or "the next step").rstrip(".").lower())


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", CODE_RE.sub("", text or "")).strip()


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
        if "reserved, checkpointed and transferred" in t:
            lines.append({"at": entry["at"], "text": "Prepared the files for Claude and saved a checkpoint."})
        elif t.startswith("Claude confirmed the instructions"):
            lines.append({"at": entry["at"], "text": "Claude has read its instructions."})
        elif t.startswith("Message ") and "not answered" in t:
            lines.append({"at": entry["at"], "text": "Claude couldn't answer a message."})
        elif t.startswith("Dispatch status change"):
            lines.append({"at": entry["at"], "text": "Updated the episode's records."})
    for rep in r.get("replies") or []:
        n = rep.get("after_message")
        of = f" of {total}" if total else ""
        lines.append({"at": rep.get("at"), "text": f"Claude answered message {n}{of}." if n else "Claude answered."})
    status = r.get("status")
    if status in RUN_ENDED:
        lines.append({"at": r.get("finished_at") or r.get("paused_at") or (lines[-1]["at"] if lines else None),
                      "text": RUN_ENDED[status], "tone": "warn" if status not in ("replied", "merged") else "done"})
    return lines


def activity(ep: str) -> dict:
    lines: list[dict] = []
    now = None  # what is happening right now, with a progress bar

    for r in runner.runs_for(ep)[:6]:
        lines += _run_lines(r)
        if r.get("status") in RUN_ACTIVE and now is None:
            sent, total = r.get("turns_sent") or 0, r.get("turns_total") or 0
            m = re.search(r"Message (\d+) of (\d+)", r.get("message") or "")
            current = f"Waiting for Claude's answer to message {m.group(1)} of {m.group(2)}." if m else _plain(r.get("message"))
            now = {"title": f"Claude is {_what(r.get('step'))}", "detail": current,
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
    if now and now.get("total"):
        now["percent"] = max(0, min(100, round(100 * now["done"] / now["total"])))
    return {"episode_id": ep, "now": now, "lines": lines,
            "episode": {"done": done, "total": len(stages),
                        "next": next((s["label"] for s in stages if s["status"] != "DONE"), None)}}
