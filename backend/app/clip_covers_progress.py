"""How far a clip is, and how long is left, for the Clip covers page.

Shashank, 2026-12-23, while a clip was being written down: "can you check how much longer it would take?"

- Writing down what is said takes longest, and the transcriber says how far into the clip it is: that time left is measured as
  it goes.
- The other steps (stills, Claude, pictures, drawing) can't say, so they go by how long they took for the last clips on this
  computer. Another computer starts with its own times.

A running job is kept in memory, because it ends with the console. Only the times are saved (covers.json, "pace")."""
from __future__ import annotations

import os
import platform
import statistics
import time

from . import clip_covers as cc

# How long a step takes until this computer has its own times, in seconds: from the slow Mac the bot was built on.
FIRST = {"stills": 80, "look": 60, "plan": 70, "texts": 180, "moments": 70, "pictures": 130, "pictures-youtube-full": 60, "draw": 30, "glance": 45, "mockups": 20, "viewer": 60}
WORDS = {"faster": 3.0, "mlx": 0.15}     # writing down one second of clip, by transcriber
KEEP = 5                                 # times remembered of each step
WARM_UP = 20                             # seconds of clip the usual speed counts for, so an odd first stretch doesn't mislead
_jobs: dict[str, dict] = {}
_clock = time.monotonic                  # on a Mac it stands still while the computer sleeps, so a nap isn't counted as work


def begin(cid: str, steps: list[str], kind: str = "", length: float = 0) -> None:
    """A job starts. steps: what it will do, in order; kind: which covers it makes; length: the clip's, in seconds."""
    with cc._lock:
        _jobs[cid] = {"steps": steps, "kind": kind, "length": length or 300, "began": _clock(), "since": _clock(), "step": "",
                      "at": -1, "heard": None, "held": False, "shown": 0.0}


def step(cid: str, name: str) -> None:
    """The next step. How long the last one took counts for the next clips."""
    with cc._lock:
        j = _jobs.get(cid)
        if j:
            _learn(j)
            j.update(step=name, since=_clock(), heard=None, held=False)
            if name in j["steps"]:
                j["at"] = j["steps"].index(name)


def heard(cid: str, done: float, total: float) -> None:
    """The transcriber is this far into the clip (both in seconds)."""
    with cc._lock:
        j = _jobs.get(cid)
        if j:
            now = _clock()
            if j["held"]:                        # the download is over: the work starts here
                j.update(held=False, since=now)
            j["length"] = total or j["length"]
            j["heard"] = {"from": j["heard"]["from"] if j["heard"] else now, "done": done, "at": now}


def hold(cid: str) -> None:
    """Something nobody can time: the speech model's download, the first time only."""
    with cc._lock:
        if cid in _jobs:
            _jobs[cid]["held"] = True


def end(cid: str, finished: bool = False) -> None:
    """The job is over. Only a finished one says how long its last step takes."""
    with cc._lock:
        j = _jobs.pop(cid, None)
        if j and finished:
            _learn(j)


def of(cid: str, st: dict) -> dict | None:
    """How far a running job is ("share", 0 to 1) and the seconds left ("left"), or None when nobody can tell."""
    with cc._lock:
        j = _jobs.get(cid)
        if not j or j["held"]:
            return None
        now = _clock()
        left = _here(j, st, now) + sum(_usual(j, s, st) for s in j["steps"][j["at"] + 1:])
        spent = now - j["began"]
        j["shown"] = max(j["shown"], min(0.99, spent / ((spent + left) or 1)))      # a bar that goes back looks broken
        return {"share": round(j["shown"], 3), "left": round(left)}


def _here(j: dict, st: dict, now: float) -> float:
    """The seconds left in the step it is on."""
    if j["step"] not in j["steps"]:
        return 0.0
    usual, h = _usual(j, j["step"], st), j["heard"]
    if h and h["done"]:
        speed = (h["at"] - h["from"] + WARM_UP * usual / j["length"]) / (h["done"] + WARM_UP)
        return max(3.0, speed * (j["length"] - h["done"]) - (now - h["at"]))
    return max(0.1 * usual, usual - (now - j["since"]))


def _usual(j: dict, name: str, st: dict) -> float:
    """How long a step takes on this computer, in seconds: the middle one of its last times."""
    times = _pace(st).get(_key(j, name))
    if name == "words":
        from . import transcribe
        return j["length"] * (statistics.median(times) if times else WORDS.get(transcribe.engine() or "", WORDS["faster"]))
    return statistics.median(times) if times else FIRST.get(_key(j, name), FIRST[name])


def _key(j: dict, name: str) -> str:
    return f"{name}-{j['kind']}" if name in ("pictures", "draw") else name       # both formats take longer than one


def _pace(st: dict) -> dict:
    """The times saved on this computer. A workspace that moved to another one starts again."""
    here = f"{platform.machine()}, {os.cpu_count()} cores"
    p = st.get("pace") or {}
    return p if p.get("on") == here else {"on": here}


def _learn(j: dict) -> None:
    if j["step"] not in j["steps"] or j["held"]:
        return
    took = _clock() - j["since"]
    st = cc.load()
    p, k = _pace(st), _key(j, j["step"])
    st["pace"] = {**p, k: [*(p.get(k) or []), round(took / j["length"] if j["step"] == "words" else took, 2)][-KEEP:]}
    cc.save(st)
