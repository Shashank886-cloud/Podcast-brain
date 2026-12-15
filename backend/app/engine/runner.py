"""Run one task with Claude: the real toolkit steps, then a worker conversation through Claude Code.

Claude Code runs headless (`claude -p`, later turns with `--resume`), signed in with the editor's own Claude plan.
ANTHROPIC_API_KEY is removed from the agent's environment: if it were set, Claude Code would bill the API instead.

The worker is read-only (Kit F): it gets only Read, Grep and Glob (plus web search for verification), in a folder
that holds a copy of its package and of the Project Knowledge, and never the workspace itself. Replies come back
through `operator_kit.py receive`, exactly as in EP_0001. Merging is a separate, editor-confirmed step.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import actions, store
from ..config import ROOT, library, workspace_root
from . import kit, packages, plan

IST = ZoneInfo("Asia/Kolkata")
MAX_BATCH_TURNS = 15
LIMIT_RE = re.compile(r"usage limit|hit your ([\w-]+ )?limit|limit reached|rate.?limit|out of (extra )?usage", re.I)
BATCHES_DONE_RE = re.compile(r"(all|no (more|further)) batch(es)? (are |have been )?(done|complete|processed|remain)|"
                             r"no batches remain|step 3 (is )?(now )?complete", re.I)


def relay_mode() -> bool:
    """PB_WORKER=relay: each worker message is written to a file and answered by a fresh Claude helper outside the
    console (used where Claude Code can't sign in, such as a cloud session). Message 1 and 2 go together, because a
    helper can't continue a conversation."""
    return os.environ.get("PB_WORKER") == "relay"


def claude_bin() -> str | None:
    if relay_mode():
        return "relay"
    b = os.environ.get("PB_CLAUDE_BIN")
    if b:
        return b if Path(b).exists() else None
    return shutil.which("claude")


def runs_dir() -> Path:
    d = Path(os.environ.get("PB_RUNS_DIR") or ROOT / "data" / "runs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def now_ist() -> str:
    return datetime.datetime.now(IST).replace(microsecond=0).isoformat()


# statuses where the task is reserved and not yet merged
OPEN = ("starting", "running", "paused_limit", "interrupted", "failed_turn", "needs_you", "no_json", "replied",
        "awaiting_execution", "executing", "awaiting_viewing")


def claude_status() -> dict:
    b = claude_bin()
    version = None
    if b:
        try:
            version = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=20).stdout.strip() or None
        except (OSError, subprocess.TimeoutExpired):
            version = None
    return {"installed": bool(b), "version": version, "api_key_in_environment": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "note": "Runs use your Claude plan through Claude Code. An API key in the environment is never passed to it."}


STATUS_WORDS = {"starting": "it is getting ready", "running": "it is still running", "paused_limit": "it is paused at the plan limit",
                "interrupted": "it stopped when the console closed", "failed_turn": "Claude reported a problem",
                "needs_you": "it needs you to look at the last reply", "no_json": "its last reply has no JSON block",
                "replied": "ready to merge", "merged": "it is already merged", "failed": "it did not start", "discarded": "it was set aside",
                "awaiting_execution": "its script waits for you to read and run it", "executing": "its script is running",
                "awaiting_viewing": "its output waits for you to watch it"}


def mark_merged(run_id: str, eid_version: int):
    _update(run_id, status="merged", merged_into=eid_version, finished_at=now_ist(),
            message=f"Merged into EID v{eid_version:04d}.")


class RunProblem(Exception):
    """A plain-language reason a run cannot start or go on."""


# ------------------------------------------------------------------ run records (kept outside the workspace)

_lock = threading.Lock()
_runs: dict[str, dict] = {}


def _path(run_id: str) -> Path:
    return runs_dir() / f"{run_id}.json"


def _save(r: dict):
    p = _path(r["run_id"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _load_all():
    for p in runs_dir().glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if r["run_id"] not in _runs:
            if r["status"] in ("starting", "running"):  # the console stopped while this was running
                r["status"] = "interrupted"
                r["message"] = "The console was closed while this task was running. Resume continues from the last saved reply."
                _save(r)
            if r["status"] == "executing":  # the console stopped while the production script ran
                r["status"] = "awaiting_execution"
                r["message"] = "The console was closed while the script ran. Look at the work folder, then run it again."
                _save(r)
            _runs[r["run_id"]] = r


def get(run_id: str) -> dict | None:
    with _lock:
        _load_all()
        r = _runs.get(run_id)
        return json.loads(json.dumps(r)) if r else None


def runs_for(ep: str) -> list[dict]:
    with _lock:
        _load_all()
        rs = [json.loads(json.dumps(r)) for r in _runs.values() if r["episode_id"] == ep]
    return sorted(rs, key=lambda r: r["started_at"], reverse=True)


def _update(run_id: str, **kw):
    with _lock:
        _runs[run_id].update(kw)
        _save(_runs[run_id])


def _log(run_id: str, text: str):
    with _lock:
        _runs[run_id].setdefault("log", []).append({"at": now_ist(), "text": text})
        _save(_runs[run_id])


def _active() -> dict | None:
    return next((r for r in _runs.values() if r["status"] in ("starting", "running", "executing")), None)


# ------------------------------------------------------------------ starting a run

DISCARDABLE = ("replied", "failed_turn", "needs_you", "no_json", "interrupted", "paused_limit", "awaiting_execution",
               "awaiting_viewing")


def discard(run_id: str, why: str) -> dict:
    """The editor sets a finished or stopped task aside without merging it, so the step can be done again.
    Its IDs stay used (the workspace never reuses them); its replies stay on disk for the record."""
    r = get(run_id)
    if not r:
        raise RunProblem("There is no such task run.")
    if r["status"] not in DISCARDABLE:
        raise RunProblem("This task is still talking to Claude (or is already closed), so it can't be set aside now.")
    _update(run_id, status="discarded", finished_at=now_ist(), message=f"Set aside by the editor, not merged: {why}")
    _log(run_id, f"Set aside by the editor: {why}")
    return get(run_id)


def _same_step(a: dict, b: dict) -> bool:
    return a.get("kind") == b.get("kind") and a.get("component") == b.get("component") and a.get("targets") == b.get("targets")


def start(ep: str, step: dict | None = None, *, model: str | None = None, background: bool = True) -> dict:
    if not claude_bin():
        raise RunProblem("Claude Code isn't installed on this computer, so the console can't run agents yet. "
                         "Install it and sign in with your Claude account (see the README), then try again.")
    from . import settings as cfg
    st = cfg.load()
    cap = st.get("token_cap_per_episode") or 0
    if cap and episode_tokens(ep) >= cap:
        raise RunProblem(f"This episode has used {episode_tokens(ep):,} tokens, which reaches the cap of {cap:,} set in Settings. "
                         "Raise the cap to go on.")
    pl = plan.plan(ep)
    wanted = step or pl["next"]
    if not wanted:
        raise RunProblem("There is no agent task to run now. See what waits for you on the right.")
    current = [s for s in pl["steps"] if _same_step(s, wanted)]
    if not current:
        raise RunProblem("This step is no longer next: the episode changed since the page loaded. Reload and look again.")
    step = current[0]
    model = model or st["models"].get(step["component"], "") or None
    if not step.get("needs_agent", True):
        raise RunProblem("This step is a status change made by the console itself, not by an agent.")
    with _lock:
        _load_all()
        if _active():
            raise RunProblem("Another task is already running. One task runs at a time.")
        open_ = next((x for x in _runs.values() if x["episode_id"] == ep and x["status"] in OPEN), None)
        if open_:
            raise RunProblem(f"{open_.get('task_id') or 'A task'} for this episode is still open. "
                             "Finish it (merge it, or resume it) before starting the next one.")
        run_id = uuid.uuid4().hex[:12]
        _runs[run_id] = {"run_id": run_id, "episode_id": ep, "step": step, "component": step["component"],
                         "status": "starting", "message": "Reserving IDs and building the package…",
                         "started_at": now_ist(), "task_id": None, "model": model, "session_id": None,
                         "turns_sent": 0, "turns_total": None, "replies": [], "usage": _zero_usage(), "log": []}
        _save(_runs[run_id])
    if background:
        threading.Thread(target=_safe, args=(_prepare_and_talk, run_id), daemon=True).start()
    else:
        _safe(_prepare_and_talk, run_id)
    return get(run_id)


def resume(run_id: str, *, background: bool = True) -> dict:
    with _lock:
        _load_all()
        r = _runs.get(run_id)
        if not r:
            raise RunProblem("There is no such run.")
        if r["status"] not in ("paused_limit", "interrupted", "failed_turn"):
            raise RunProblem("This run isn't paused.")
        if _active():
            raise RunProblem("Another task is already running. One task runs at a time.")
        if not r.get("session_id") and r["turns_sent"] == 0 and not r.get("prepared"):
            raise RunProblem("This run stopped before its package was built. Start the step again instead.")
        r["status"] = "running"
        r["message"] = "Resuming the conversation…"
        _save(r)
    if background:
        threading.Thread(target=_safe, args=(_talk, run_id), daemon=True).start()
    else:
        _safe(_talk, run_id)
    return get(run_id)


CORRECTION = ("Your last reply did not end with a JSON block that can be read. Reply again with the same handoff, ending with one "
              "```json block in the exact output shape given in the task starter. Do not change your findings.")


def correct(run_id: str, text: str | None = None, *, background: bool = True) -> dict:
    """DEF-003: send the agent one correction message in the same conversation. A second failure becomes a defect for the editor."""
    with _lock:
        _load_all()
        r = _runs.get(run_id)
        if not r:
            raise RunProblem("There is no such run.")
        if r["status"] not in ("no_json",):
            raise RunProblem("A correction message is only for a reply that is missing its JSON block.")
        if r.get("corrections", 0) >= 1:
            raise RunProblem("A correction was already sent once. The second failure is logged as a defect for you to decide.")
        if _active():
            raise RunProblem("Another task is already running. One task runs at a time.")
        r["corrections"] = r.get("corrections", 0) + 1
        r["status"] = "running"
        r["message"] = "Sending the correction message in the same conversation…"
        r["extra_turns"] = (r.get("extra_turns") or []) + [text or CORRECTION]
        _save(r)
    if background:
        threading.Thread(target=_safe, args=(_talk, run_id), daemon=True).start()
    else:
        _safe(_talk, run_id)
    return get(run_id)


MAX_FIXES = 4  # different problems can each need a fix in one task (TSK_0082 used 2 before its third)


def ask_to_fix(run_id: str, problems: list[str], *, background: bool = True) -> dict:
    """The task replied, but its records fail the dossier's checks. Send Claude one message, in the same conversation,
    listing the problems and asking it to restate just those records. Its answer is merged with the rest of the task."""
    with _lock:
        _load_all()
        r = _runs.get(run_id)
        if not r:
            raise RunProblem("There is no such run.")
        if r["status"] != "replied":
            raise RunProblem("Claude can only be asked to fix a task that has finished.")
        if r.get("fixes", 0) >= MAX_FIXES:
            raise RunProblem("Claude was already asked to fix this task once. Look at the problems yourself.")
        if _active():
            raise RunProblem("Another task is already running. One task runs at a time.")
        text = ("The Operator Console checked your records against the dossier schema before merging, and these fail:\n- "
                + "\n- ".join(problems[:40])
                + "\n\nFix only these. Reply with one JSON block, in the same shape as before, that restates each affected "
                  "record in full with object_version raised by 1 and the problem corrected (nothing else changed), and "
                  "record_actions entries UPDATE with based_on_object_version set to the version you sent before. "
                  "Do not restate records that have no problem.")
        r["fixes"] = r.get("fixes", 0) + 1
        if not r.get("fix_from_reply"):
            from . import merge
            # replies before this one held the problems; parts they hold that the console can't place are left to the fix
            r["fix_from_reply"] = len(merge.reply_outputs(r)) + 1
        r["status"] = "running"
        r["message"] = "Asking Claude to fix what the checks found…"
        r["extra_turns"] = (r.get("extra_turns") or []) + [text]
        _save(r)
    _log(run_id, f"Asked Claude to fix {len(problems)} problem(s) the checks found.")
    if background:
        threading.Thread(target=_safe, args=(_talk, run_id), daemon=True).start()
    else:
        _safe(_talk, run_id)
    return get(run_id)


def tell(run_id: str, text: str, *, background: bool = True) -> dict:
    """Pass the editor's decision to Claude in the same conversation (not a fix round: no limit applies)."""
    with _lock:
        _load_all()
        r = _runs.get(run_id)
        if not r:
            raise RunProblem("There is no such run.")
        if r["status"] != "replied":
            raise RunProblem("Claude is still working on this. Try again in a minute.")
        if _active():
            raise RunProblem("Another task is running. Try again in a minute.")
        if not r.get("fix_from_reply"):
            from . import merge
            r["fix_from_reply"] = len(merge.reply_outputs(r)) + 1
        r["status"] = "running"
        r["message"] = "Passing your decision to Claude…"
        r["extra_turns"] = (r.get("extra_turns") or []) + [text]
        r["editor_decided"] = True
        _save(r)
    _log(run_id, "Passed the editor's decision to Claude.")
    if background:
        threading.Thread(target=_safe, args=(_talk, run_id), daemon=True).start()
    else:
        _safe(_talk, run_id)
    return get(run_id)


def log_defect(run_id: str, summary: str):
    """Write one row to the episode's defect log (Test Log/defect_log.csv), as EP_0001 did."""
    import csv
    r = get(run_id)
    d = store.episode_dir(r["episode_id"]) / "Test Log"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "defect_log.csv"
    cols = ["defect_id", "date", "episode", "stage", "task", "severity", "owner", "rule_or_section", "summary", "evidence",
            "expected", "actual", "disposition", "decided_by", "notes"]
    rows = list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []
    n = 1 + max([int(x["defect_id"].split("-")[1]) for x in rows if x.get("defect_id", "").startswith("DEF-")] or [0])
    row = {c: "" for c in cols}
    row.update(defect_id=f"DEF-{n:03d}", date=now_ist()[:10], episode=r["episode_id"], stage=r["step"]["kind"], task=r.get("task_id") or "",
               severity="MEDIUM", owner=r["component"], rule_or_section="K-01 fixed output shape; DEF-003 correction procedure",
               summary=summary, evidence=f"{r.get('task_id')}/IN reply files", expected="A reply ending with one parseable JSON block",
               actual="No parseable JSON block after one correction message", disposition="OPEN — for the editor", decided_by="", notes="Logged by the Operator Console")
    new = not p.exists()
    with p.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        if new:
            w.writeheader()
        w.writerow(row)
    return row["defect_id"]


def _safe(fn, run_id):
    try:
        fn(run_id)
    except RunProblem as e:
        _update(run_id, status="failed", message=str(e))
    except Exception as e:  # unexpected: say so plainly and keep the detail
        _update(run_id, status="failed", message=f"The run stopped unexpectedly: {e}")


# ------------------------------------------------------------------ toolkit side (real workspace)

def _tk_run(args: list[str]) -> dict:
    return actions._run(args)


def _prepare(run_id: str):
    r = get(run_id)
    ep, step = r["episode_id"], r["step"]
    ws = workspace_root()
    lib = library()
    tk = str(ws / "toolkit" / "workspace.py")
    opk = str(ws / "operator" / "operator_kit.py")
    with actions._lock:
        eid = store.load_eid(ep)
        pkg = packages.build(ep, step, eid)
        steps = []
        res = _tk_run([tk, "reserve", str(lib), "--task", "NEW", "--episode", ep, "--component", pkg.component,
                       *[f"{p}:{n}" for p, n in pkg.reserve.items()]])
        steps.append(res)
        m = re.search(r"Task ID:\s*(TSK_\d{4})", res["output"])
        if res["exit_code"] != 0 or not m:
            raise RunProblem("Reserving IDs failed. Nothing was sent to Claude. Toolkit said: " + res["output"][-600:])
        task_id = m.group(1)
        blocks = {p: (f"{p}_{a}", f"{p}_{z}") for p, a, z in re.findall(r"([A-Z]+)_(\d{4})–[A-Z]+_(\d{4})", res["output"])}
        try:
            return _after_reserve(run_id, ep, eid, pkg, task_id, blocks, steps, ws, lib, tk, opk)
        except RunProblem:
            # give the IDs back so the ledger stays clean: close every block with nothing used
            for p in blocks:
                steps.append(_tk_run([tk, "close", str(lib), "--task", task_id, "--prefix", p, "--last", "none"]))
            steps.append(_tk_run([opk, "checkpoint", str(ws), "--note", f"{ep}: {task_id} not started; reservations closed unused"]))
            _update(run_id, task_id=task_id, toolkit_steps=steps)
            raise


def _after_reserve(run_id, ep, eid, pkg, task_id, blocks, steps, ws, lib, tk, opk):
    if True:
        now = now_ist()
        text, unfilled = packages.starter_text(pkg, ep, task_id, now, blocks, eid["eid_version"])
        if unfilled:
            raise RunProblem(f"The starter for {task_id} still has unfilled fields ({', '.join(unfilled)}). "
                             "Nothing was sent to Claude and the reserved IDs were given back.")
        comp_dir = store.episode_dir(ep) / "Component Outputs" / pkg.component
        comp_dir.mkdir(parents=True, exist_ok=True)
        starter = comp_dir / f"{task_id}_starter.txt"
        starter.write_text(text, encoding="utf-8")
        stage = runs_dir() / run_id / "attachments"
        stage.mkdir(parents=True, exist_ok=True)
        att = []
        for name, content in pkg.attachments.items():
            p = stage / name
            p.write_bytes(packages.as_bytes(content))
            att.append(str(p))
        steps.append(_tk_run([opk, "checkpoint", str(ws), "--note",
                              f"{ep}: {task_id} {pkg.component} reserved ({', '.join(f'{a}–{b[-4:]}' for a, b in blocks.values())})"]))
        cmd = [opk, "transfer", str(ws), "--episode", ep, "--task", task_id, "--component", pkg.component,
               "--starter", str(starter), *(["--attach", *att] if att else []),
               "--expected", pkg.expected or "Structured handoff ending with one JSON block"]
        tr = _tk_run(cmd)
        if tr["exit_code"] != 0 and only_outside_episodes(tr.get("output") or ""):
            steps.append(tr)
            tr = _tk_run(cmd + ["--allow-unchecked"])
        steps.append(tr)
        if any(s["exit_code"] != 0 for s in steps[1:]):
            raise RunProblem(f"A toolkit step failed while preparing {task_id}. Nothing was sent to Claude and the "
                             "reserved IDs were given back; see the toolkit output on this run.")
    # The toolkit chooses the component's folder (e.g. Verification Function writes to "Claim Verification"): use where it wrote.
    out_dir = next((store.episode_dir(ep) / "Component Outputs").glob(f"*/{task_id}/OUT"), comp_dir / task_id / "OUT")
    _update(run_id, task_id=task_id, toolkit_steps=steps, prepared=True, reservations={p: f"{a}–{b}" for p, (a, b) in blocks.items()},
            turns_total=None, out_dir=str(out_dir), web_search=pkg.web_search, shape=pkg.shape,
            planned_turns=pkg.turns, redact=pkg.redact_preliminary)
    _agent_folder(run_id, out_dir, pkg.redact_preliminary)
    return task_id


OUTSIDE_EPISODES = ("Podcast Brain/Cross-episode Compilations/",)


def only_outside_episodes(output: str) -> bool:
    """The toolkit refuses a transfer while any workspace file changed since the checkpoint. A cross-episode compilation
    being cut writes its video for minutes, so every episode task failed to start meanwhile (Ritu, 2026-12-11). Those
    files are outside every episode and its dossier, so they don't block an episode's task."""
    if "UNCHECKPOINTED CHANGES" not in output:
        return False
    paths = re.findall(r"^\s*(?:changed/new|missing)\s+(.+?)\s*$", output, re.M)
    return bool(paths) and all(p.startswith(OUTSIDE_EPISODES) for p in paths)


def _agent_folder(run_id: str, out_dir: Path, redact):
    """The only folder the worker can see: its package (blind-scoring view) and the Project Knowledge."""
    a = runs_dir() / run_id / "agent"
    if a.exists():
        shutil.rmtree(a)
    (a / "package").mkdir(parents=True)
    (a / "knowledge").mkdir()
    man = json.loads((out_dir / "TRANSFER_MANIFEST.json").read_text(encoding="utf-8"))
    for f in man["files"]:
        raw = (out_dir / f["name"]).read_bytes()
        if redact and f["name"].endswith(".json"):
            obj, _ = packages.redact_scores(json.loads(raw), redact)
            raw = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
        (a / "package" / f["name"]).write_bytes(raw)
    for p in kit.project_knowledge():
        shutil.copy2(p, a / "knowledge" / p.name)


def _receive(run_id: str, reply_text: str, final: bool) -> dict:
    r = get(run_id)
    ws = workspace_root()
    tmp = runs_dir() / run_id / f"reply_{len(r['replies']) + 1:02d}.md"
    tmp.write_text(reply_text, encoding="utf-8")
    with actions._lock:
        res = _tk_run([str(ws / "operator" / "operator_kit.py"), "receive", str(ws), "--episode", r["episode_id"],
                       "--task", r["task_id"], "--component", r["component"], str(tmp)])
    json_found = '"json_found": true' in res["output"]
    stale = "STALE:" in res["output"]
    ok = res["exit_code"] == 0 or "No parseable JSON" in res["output"]  # stored either way; a missing JSON is flagged after
    return {"ok": ok, "json_found": json_found, "stale": stale, "output": res["output"][-1500:]}


# ------------------------------------------------------------------ the worker conversation

def _zero_usage():
    return {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0, "calls": 0}


def _messages(run_id: str) -> list[tuple[str, str, bool]]:
    """(kind, text, receive?) for each message of the conversation, in order."""
    r = get(run_id)
    pi = kit.project_instructions().read_text(encoding="utf-8")
    prompt = kit.prompt_path(r["component"]).read_text(encoding="utf-8")
    know = "\n".join(f"- knowledge/{p.name}" for p in kit.project_knowledge())
    m1 = ("# Project Instructions\n\n" + pi + "\n\n# Project Knowledge\n\nThe Project Knowledge documents are files in this folder. "
          "Read them as you need them:\n" + know + "\n\n# Component prompt\n\n" + prompt +
          "\n\nReply only with a short confirmation that you have read these instructions. Your task arrives in the next message.")
    starter = (Path(r["out_dir"]) / f"{r['task_id']}_starter.txt").read_text(encoding="utf-8")
    files = "\n".join(f"- package/{p.name}" for p in sorted((runs_dir() / run_id / "agent" / "package").iterdir()))
    m2 = starter + "\n\nThe task package (the attachments named above) is in this folder:\n" + files + "\n"
    if relay_mode():
        msgs = [("starter", m1.replace("Reply only with a short confirmation that you have read these instructions. Your task arrives in the next message.",
                                       "Your task is in message 2 below.") + "\n\n---\n\n# Message 2\n\n" + m2, True)]
    else:
        msgs = [("instructions", m1, False), ("starter", m2, True)]
    for t in r.get("planned_turns") or []:
        msgs.append(("turn", t, True))
    for t in r.get("extra_turns") or []:
        msgs.append(("turn", t, True))
    return msgs


def _relay(run_id: str, text: str) -> dict:
    d = runs_dir() / run_id / "relay"
    d.mkdir(exist_ok=True)
    n = len(list(d.glob("message_*.md"))) + 1
    (d / f"message_{n:02d}.md").write_text(text, encoding="utf-8")
    _update(run_id, relay_waiting=str(d / f"message_{n:02d}.md"), message=f"Waiting for the Claude helper to answer message {n}…")
    reply = d / f"reply_{n:02d}.md"
    deadline = time.time() + 6 * 3600
    while time.time() < deadline:
        if reply.exists() and (d / f"reply_{n:02d}.done").exists():
            _update(run_id, relay_waiting=None)
            u = d / f"usage_{n:02d}.json"
            usage = json.loads(u.read_text()) if u.exists() else {}
            return {"result": reply.read_text(encoding="utf-8"), "session_id": f"relay-{run_id}", "usage": usage or {"input_tokens": 0}}
        time.sleep(2)
    return {"is_error": True, "result": "No answer from the Claude helper within 6 hours."}


MESSAGE_TIMEOUT_S = 25 * 60   # the longest normal message takes about 10 minutes


def _call(run_id: str, text: str) -> dict:
    if relay_mode():
        return _relay(run_id, text)
    r = get(run_id)
    agent = runs_dir() / run_id / "agent"
    tools = "Read,Grep,Glob" + (",WebSearch,WebFetch" if r.get("web_search") else "")
    args = [claude_bin(), "-p", "--output-format", "json", "--tools", tools, "--allowedTools", tools,
            "--permission-mode", "dontAsk", "--strict-mcp-config"]
    if r.get("model"):
        args += ["--model", r["model"]]
    if r.get("session_id"):
        args += ["--resume", r["session_id"]]
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY",)}
    env["TZ"] = "Asia/Kolkata"
    try:
        p = subprocess.run(args, input=text, capture_output=True, text=True, cwd=agent, env=env, timeout=MESSAGE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        # 2026-12-15: after the Mac's internet dropped, a call sat waiting 40 minutes with nothing coming back, and
        # Reel 1 looked stuck. Stopped here, auto-run sets the task aside and does the step again.
        return {"is_error": True, "_exit": -1, "_stderr": "",
                "result": f"No answer from Claude within {MESSAGE_TIMEOUT_S // 60} minutes (the connection probably dropped)."}
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except ValueError:
        out = {}
    out["_exit"] = p.returncode
    out["_stderr"] = p.stderr[-2000:]
    if not out.get("result") and not out.get("is_error") and p.returncode != 0:
        out["is_error"] = True
        out["result"] = (p.stderr or p.stdout or "Claude Code exited without a reply.")[-1000:]
    return out


def _add_usage(run_id: str, out: dict):
    u = out.get("usage") or {}
    with _lock:
        tot = _runs[run_id]["usage"]
        for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            tot[k] += int(u.get(k) or 0)
        tot["calls"] += 1
        _save(_runs[run_id])


def _reset_hint(text: str) -> str | None:
    m = re.search(r"\|(\d{9,11})\b", text)
    if m:
        return datetime.datetime.fromtimestamp(int(m.group(1)), IST).replace(microsecond=0).isoformat()
    m = re.search(r"resets? (?:at )?([^.\n]+)", text, re.I)
    return m.group(1).strip() if m else None


def episode_tokens(ep: str) -> int:
    with _lock:
        _load_all()
        return sum(r["usage"]["input_tokens"] + r["usage"]["cache_creation_input_tokens"] + r["usage"]["cache_read_input_tokens"]
                   + r["usage"]["output_tokens"] for r in _runs.values() if r["episode_id"] == ep)


def _dispatch_writes(run_id: str):
    """Orchestration status writes that go with dispatching this task (ANALYZING, PENDING_VERIFICATION)."""
    from . import orchestration
    r = get(run_id)
    p = orchestration.dispatch_params(store.load_eid(r["episode_id"]), r["step"])
    if p:
        try:
            out = orchestration.run_write(r["episode_id"], p)
        except actions.ActionError as e:
            raise RunProblem(f"The dispatch status change failed, so nothing was sent to Claude: {e}")
        _log(run_id, f"Dispatch status change stored as EID v{out['new_eid_version']:04d}: {p['kind']}")


def _prepare_and_talk(run_id: str):
    _update(run_id, status="running")
    _dispatch_writes(run_id)
    task_id = _prepare(run_id)
    _log(run_id, f"{task_id} reserved, checkpointed and transferred.")
    _talk(run_id)


def _talk(run_id: str):
    r = get(run_id)
    msgs = _messages(run_id)
    _update(run_id, status="running", turns_total=len(msgs))
    i = r["turns_sent"]
    batch_turns = r.get("batch_turns", 0)
    while i < len(msgs):
        kind, text, receive = msgs[i]
        if text == packages.EVIDENCE_TURN:
            ev = get(run_id).get("evidence_text")
            if not ev:
                from . import production
                if production.stage(run_id) is None:
                    # Pass 1 came back without an execution script: a BLOCKED handoff (Doc 16 §15.2). Its JSON is the final word.
                    last = (get(run_id)["replies"] or [None])[-1]
                    _update(run_id, status="replied" if last and last["json_found"] else "no_json", finished_at=now_ist(),
                            message="Pass 1 returned no script (a blocked handoff). Review and merge what it returned.")
                return
            text = ev
        repeating = text.startswith("<continue")
        if repeating:
            if batch_turns >= MAX_BATCH_TURNS:
                _update(run_id, status="needs_you", message=f"Step 3 went on for {MAX_BATCH_TURNS} batches without saying it was done. "
                        "Look at the last reply before going on.")
                return
            text = "Continue Step 3 with the next batch."
        _update(run_id, message=f"Message {i + 1} of {len(msgs)}{' (batch ' + str(batch_turns + 1) + ')' if repeating else ''}: waiting for Claude…")
        out = _call(run_id, text)
        if out.get("session_id"):
            _update(run_id, session_id=out["session_id"])
        if out.get("usage"):
            _add_usage(run_id, out)
        reply = out.get("result") or ""
        if out.get("is_error"):
            if LIMIT_RE.search(reply) or LIMIT_RE.search(out.get("_stderr", "")):
                _update(run_id, status="paused_limit", paused_at=now_ist(), reset_hint=_reset_hint(reply + " " + out.get("_stderr", "")),
                        message="Paused: your Claude plan's usage limit was reached. Nothing was lost; "
                                "resume after the limit resets and the conversation continues from here.")
            else:
                _update(run_id, status="failed_turn", message="Claude Code reported a problem: " + reply[:600])
            _log(run_id, f"Message {i + 1} not answered: {reply[:200]}")
            return
        is_last = i == len(msgs) - 1 and not repeating
        if receive:
            rec = _receive(run_id, reply, final=is_last)
            with _lock:
                _runs[run_id]["replies"].append({"n": len(_runs[run_id]["replies"]) + 1, "after_message": i + 1, "at": now_ist(),
                                                 "chars": len(reply), "json_found": rec["json_found"], "stale": rec["stale"]})
                _save(_runs[run_id])
            if not rec["ok"]:
                _update(run_id, status="failed_turn", message="Storing the reply failed. Toolkit said: " + rec["output"][-500:])
                return
        else:
            _log(run_id, "Claude confirmed the instructions: " + reply[:300])
        if repeating and not BATCHES_DONE_RE.search(reply):
            batch_turns += 1
            _update(run_id, batch_turns=batch_turns, turns_sent=i)
            continue
        i += 1
        _update(run_id, turns_sent=i, batch_turns=0 if repeating else batch_turns)
    r = get(run_id)
    last = r["replies"][-1] if r["replies"] else None
    if last and not last["json_found"]:
        if r.get("corrections", 0) >= 1:
            did = log_defect(run_id, "Reply still had no parseable JSON block after the correction message")
            _update(run_id, status="needs_you", finished_at=now_ist(), defect_id=did,
                    message=f"Still no JSON block after the correction message. Logged as {did} in the defect log for you to decide.")
            return
        _update(run_id, status="no_json", finished_at=now_ist(),
                message="The last reply has no JSON block at the end. Don't rebuild it by hand: send the correction message, which asks the agent in the same conversation.")
        return
    _update(run_id, status="replied", finished_at=now_ist(),
            message=f"All replies received and stored in {r['task_id']}/IN. Next: check the proposal and merge it.")
