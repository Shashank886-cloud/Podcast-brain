"""Auto-run: the engine goes from one step to the next by itself, for the stage types switched on in Settings.

It never decides a human gate. It stops (and says why) at: transcript acceptance, shortlist, flag reviews, quote
picks, approvals, a production script to read, a 20-point score disagreement, any validator error, any failed
proposal check, a reply that still has no JSON after one correction, and anything it does not recognise."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import actions, store
from ..actions import now_ist
from ..config import ROOT
from . import plan, runner
from . import settings as cfg

IST = ZoneInfo("Asia/Kolkata")
TICK = float(os.environ.get("PB_AUTO_TICK", "5"))
LIMIT_RETRY_MIN = 30
SCORE_GAP = 20
MAX_ERRORS = 3
_lock = threading.RLock()
_thread: threading.Thread | None = None


def _path() -> Path:
    return Path(os.environ.get("PB_RUNS_DIR") or ROOT / "data" / "runs").parent / "auto.json"


def _load() -> dict:
    p = _path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def _save(d: dict):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def state(ep: str) -> dict:
    with _lock:
        s = _load().get(ep) or {"on": False, "log": []}
    s["episode_id"] = ep
    if s.get("on") and s.get("started_at"):
        s["elapsed_seconds"] = int((datetime.now(IST) - datetime.fromisoformat(s["started_at"])).total_seconds())
    return s


def _set(ep: str, **kw):
    with _lock:
        d = _load()
        s = d.get(ep) or {"on": False, "log": []}
        s.update(kw)
        d[ep] = s
        _save(d)
        return s


def _log(ep: str, text: str, waiting: str | None = None):
    with _lock:
        d = _load()
        s = d.get(ep) or {"on": False, "log": []}
        if not s["log"] or s["log"][-1]["text"] != text:
            s["log"] = (s["log"] + [{"at": now_ist(), "text": text}])[-200:]
        s["status_text"] = text
        s["waiting_for_you"] = waiting
        d[ep] = s
        _save(d)


def start(ep: str) -> dict:
    r = _open_run(ep)
    if r and r["status"] == "replied" and r.get("fixes"):
        runner._update(r["run_id"], fixes=0)  # the editor pressed Try again: Claude may be asked to fix it again
    _set(ep, on=True, errors=0, started_at=now_ist(), paused_at=None, status_text="Starting…", waiting_for_you=None)
    _log(ep, "Auto-run started by the editor.")
    ensure_thread()
    return state(ep)


def pause(ep: str) -> dict:
    _set(ep, on=False, paused_at=now_ist())
    _log(ep, "Auto-run paused by the editor. A task already talking to Claude finishes its current message; nothing new starts.")
    return state(ep)


def ensure_thread():
    global _thread
    with _lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=_loop, daemon=True, name="auto-run")
        _thread.start()


def _loop():
    while True:
        eps = [ep for ep, s in _load().items() if s.get("on")]
        if not eps:
            time.sleep(TICK)
            continue
        for ep in eps:
            try:
                tick(ep)
                if _load().get(ep, {}).get("errors"):
                    _set(ep, errors=0)
            except Exception as e:  # noqa: BLE001
                # A glitch shouldn't leave the episode waiting for the editor: try again, and stop only if it keeps happening.
                n = (_load().get(ep, {}).get("errors") or 0) + 1
                if n < MAX_ERRORS:
                    _set(ep, errors=n)
                    _log(ep, f"Something went wrong ({e}). Trying again by itself.")
                    time.sleep(TICK * 6)
                else:
                    _set(ep, errors=0, on=False, paused_at=now_ist())
                    _log(ep, f"Auto-run stopped: the same problem happened {MAX_ERRORS} times ({e}).",
                         waiting="Auto-run keeps hitting a problem.")
        time.sleep(TICK)


# ------------------------------------------------------------------ one step of the loop

def _open_run(ep: str) -> dict | None:
    return next((r for r in runner.runs_for(ep) if r["status"] in runner.OPEN), None)


def _reset_passed(r: dict) -> bool:
    """Has the plan limit reset? Reads the time Claude Code gave ("resets 3pm", "resets at 15:00"); otherwise retries every 30 minutes."""
    hint = (r.get("reset_hint") or "").lower()
    paused = datetime.fromisoformat(r.get("paused_at") or r.get("finished_at") or r.get("started_at"))
    now = datetime.now(IST)
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", hint)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) == "pm" and h < 12:
            h += 12
        if m.group(3) == "am" and h == 12:
            h = 0
        if h < 24:
            at = paused.replace(hour=h, minute=mi, second=0, microsecond=0)
            if at <= paused:
                at += timedelta(days=1)
            return now >= at + timedelta(minutes=2)
    return now >= paused + timedelta(minutes=LIMIT_RETRY_MIN)


def score_gaps(ep: str, run_id: str) -> list[str]:
    """Doc 03: a 20-point gap between the preliminary and the authoritative score goes to the editor."""
    from . import merge
    r = runner.get(run_id)
    c = merge.combine(merge._merge_run(ep, r, {}))
    eid = store.load_eid(ep)
    opps = {o["opportunity_id"]: o for o in eid.get("content_opportunities") or []}
    out = []
    for coll, fmt in (("reels", "REEL"), ("carousels", "CAROUSEL"), ("compilations", "COMPILATION")):
        for a in c["proposal"].get(coll) or []:
            auth = [s for s in a.get("scoring_references") or [] if s.get("scoring_role") == "AUTHORITATIVE"]
            o = opps.get(a.get("opportunity_id"))
            if not auth or not o:
                continue
            pre = next((f.get("scoring_reference") for f in o.get("format_recommendations") or [] if f.get("format") == fmt), None)
            try:
                gap = abs(float(auth[-1]["total_score"]) - float(pre["total_score"]))
            except (TypeError, KeyError, ValueError):
                continue
            if gap >= SCORE_GAP:
                out.append(f"{a.get(coll[:-1] + '_id')}: authoritative {auth[-1]['total_score']} vs preliminary {pre['total_score']}")
    return out


def _fix(ep: str, r: dict, probs: list[str], what: str) -> bool:
    """Send what went wrong back to Claude in the same conversation, up to runner.MAX_FIXES times. True if asked."""
    if not probs or (r.get("fixes") or 0) >= runner.MAX_FIXES:
        return False
    try:
        runner.ask_to_fix(r["run_id"], probs)
    except runner.RunProblem:
        return False
    _log(ep, f"{r['task_id']}: {what}, so Claude was asked to fix it.")
    return True


RESTARTS = 1  # a task whose work can't go in after Claude's fixes is set aside and done again this many times


def _cut_left_unfinished(r: dict) -> bool:
    """A cut the editor approved whose replies never mark the task COMPLETED."""
    if r.get("component") != "Production Engine" or "confirmed it looks right" not in (r.get("evidence_text") or ""):
        return False
    d = runner.runs_dir() / r["run_id"]
    replies = " ".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(d.glob("reply_*.md")))
    return not re.search(r'"production_status"\s*:\s*"COMPLETED"', replies)


def _cut_failed(r: dict) -> bool:
    ev = (r.get("production") or {}).get("evidence") or {}
    return bool(ev) and (not ev.get("outputs") or ev.get("exit_code") not in (0, None))


def _give_up(ep: str, r: dict, why: str, waiting: str):
    """Claude's fixes didn't get the work in. Set the task aside and do the step again from the start, so the editor
    isn't handed a task to sort out; only if that already happened for this step does it go to the to-do."""
    step = r.get("step") or {}
    again = [x for x in runner.runs_for(ep) if x.get("status") == "discarded" and runner._same_step(x.get("step") or {}, step)
             and "Auto-run:" in (x.get("message") or "")]
    if len(again) < RESTARTS:
        try:
            runner.discard(r["run_id"], f"Auto-run: {why} Set aside to do the step again.")
            _log(ep, f"{r['task_id']}: {why} Setting it aside and doing the step again from the start.")
            return
        except runner.RunProblem:
            pass
    _log(ep, f"{r['task_id']}: {why}", waiting=waiting)


def _auto_merge(ep: str, r: dict) -> bool:
    from . import merge
    st = cfg.load()
    if not st["auto_run"].get("MERGE"):
        _log(ep, f"{r['task_id']} is back. Auto-merge is off, so it waits for you.", waiting=f"Review and merge {r['task_id']}.")
        return False
    if not actions.convention_of(ep):
        _log(ep, f"{r['task_id']} is back, but no versioning convention is chosen for {ep}.",
             waiting="Choose the versioning convention in Review and merge (asked once per episode).")
        return False
    gaps = score_gaps(ep, r["run_id"])
    if gaps:
        _log(ep, "Score disagreement of 20 points or more: " + "; ".join(gaps), waiting=f"Review {r['task_id']}: the scores disagree.")
        return False
    from . import production as production_mod
    if production_mod.refused(r):
        # Claude won't finish a cut the editor approved because of something it sees. That's the editor's call: ask once,
        # on the to-do, instead of sending the same request back again (Dean reel 1, TSK_0109).
        _log(ep, f"{r['task_id']}: Claude found something in the video and won't finish it without your decision.",
             waiting=f"{r['task_id']}: decide about what Claude found in the video.")
        return False
    if _cut_left_unfinished(r) and not r.get("asked_to_finish"):
        # The editor said the video looks right, but Claude left the cut IN_PROGRESS (Dean reel 1, TSK_0108). Merging that
        # makes the plan cut the reel all over again. Ask Claude to finish it with the frames in front of it instead.
        from . import production
        frames = production.share_frames(r["run_id"])
        runner._update(r["run_id"], asked_to_finish=True)
        if _fix(ep, r, ["The editor watched the whole video and said it looks right, and the automatic checks are clean, "
                        "but the production task is still not COMPLETED and the output isn't registered."
                        + production.frames_note(frames)], "the video is made but its records weren't finished"):
            return False
    info = merge.info(ep, r["run_id"])
    if info["conflicts"] or info["unknown"]:
        # Anything the console can't place goes back to Claude to restate, like any other failed check
        probs = [f"Two replies disagree: {c_}. Restate the record once, in its final form." for c_ in info["conflicts"][:20]] + \
                [f"Your reply has a top-level part '{k}' ({n}) that the handoff format has no place for. Put that information in the "
                 f"records the task's output format allows, or leave it out." for k, n in info["unknown"].items()]
        if _fix(ep, r, probs, "Claude's reply didn't match the expected format"):
            return False
        _give_up(ep, r, "the replies disagree or hold parts the console can't merge.", f"Review {r['task_id']}.")
        return False
    params = {"run_id": r["run_id"], "reject": {}, "apply_requests": [q["key"] for q in info["requests"] if q["can_apply"]],
              "reason": "Auto-merge: proposal check rules 22/28/44 PASS and validation clean (auto-run switched on by the editor)"}
    try:
        pv = actions.preview(ep, "merge_task", params)
    except actions.ActionError as e:
        # e.g. the proposal check (rules 22/28/44) or a timestamp later than the reply: Claude can fix those itself
        probs = [ln.lstrip("- ").strip() for ln in str(e).splitlines()[1:] if ln.strip() and "PASS" not in ln.split(";")[0]]
        if probs and _fix(ep, r, [str(e).splitlines()[0]] + probs, "Claude's work didn't pass a check"):
            return False
        _give_up(ep, r, f"it can't be merged automatically: {str(e)[:400]}", f"Review {r['task_id']}.")
        return False
    if not pv["can_confirm"]:
        probs = [f"{p_.get('path') or p_.get('object') or ''}"
                 + (f" (rule {p_['rule']})" if p_.get("rule") else "") + f": {str(p_.get('message') or '')[-300:]}"
                 + (f" (schema: {p_['schema_path']})" if p_.get("schema_path") else "")
                 for p_ in (pv.get("validation") or {}).get("new_problems") or []]
        if probs and _fix(ep, r, probs, f"{len(probs)} of Claude's records didn't pass the checks"):
            return False
        _give_up(ep, r, "the merge would add validator errors.", f"Review {r['task_id']}: validator errors.")
        return False
    out = actions.confirm(ep, pv["preview_id"])
    if not out.get("ok"):
        _log(ep, f"{r['task_id']}: storing the merge failed: {out.get('message')}", waiting=f"Review {r['task_id']}.")
        return False
    _log(ep, f"Merged {r['task_id']} into EID v{out['new_eid_version']:04d}.")
    return True


def tick(ep: str):
    st = cfg.load()
    r = _open_run(ep)
    if r:
        s = r["status"]
        if s in ("starting", "running", "executing"):
            _log(ep, f"{r.get('task_id') or 'A task'}: {r.get('message') or 'running'}")
            return
        if s == "replied":
            _auto_merge(ep, r)
            return
        if s == "paused_limit":
            if st.get("auto_resume_after_limit") and _reset_passed(r):
                _log(ep, f"Plan limit should have reset: resuming {r['task_id']}.")
                runner.resume(r["run_id"])
            else:
                _log(ep, f"{r['task_id']} is paused at the plan limit ({r.get('reset_hint') or 'reset time not given'}). It resumes by itself after the reset.")
            return
        if s == "no_json" and not r.get("corrections"):
            _log(ep, f"{r['task_id']}: the reply had no JSON block, so the correction message was sent (DEF-003).")
            runner.correct(r["run_id"])
            return
        if s == "interrupted":
            # the console was closed while Claude worked: nothing is lost, carry on from its last answer
            try:
                runner.resume(r["run_id"])
                _log(ep, f"{r['task_id']}: carrying on where Claude stopped when the console closed.")
                return
            except runner.RunProblem:
                pass
        if s in ("interrupted", "failed_turn", "needs_you", "no_json"):
            _give_up(ep, r, f"Claude's task stopped ({(r.get('message') or s)[:200]}).", f"{r.get('task_id')}: look at the last reply.")
            return
        if s == "awaiting_execution":
            from . import production
            probs = (r.get("production") or {}).get("problems") or []
            if probs:
                _give_up(ep, r, "its video script has commands the console won't run (" + "; ".join(probs)[:300] + ").",
                         "The video script for this reel tried to do something the console doesn't allow. Press Try "
                         "again and Claude writes it again.")
                return
            else:
                # The console has checked every command in the script: it only cuts and checks the episode's own video.
                production.execute(r["run_id"])
                _log(ep, f"{r['task_id']}: cutting the video.")
                return
        if s == "awaiting_viewing" and _cut_failed(r):
            # Nothing to watch: the script stopped before making a video. Don't ask the editor; do the cut again with
            # the failure in front of Claude (Shashank, 2026-12-10: no silent stops, nothing he can't act on).
            ev = (r.get("production") or {}).get("evidence") or {}
            _give_up(ep, r, f"the video script stopped (exit code {ev.get('exit_code')}) before making a video.",
                     f"{r['task_id']}: the video couldn't be cut, even after a second try.")
            return
        if s == "awaiting_viewing":
            _log(ep, f"{r['task_id']}: the video is cut. Watch it on its piece in Pieces and say if it looks right.",
                 waiting="Watch the new video and say if it looks right.")
            return
        words = {"awaiting_execution": "read and run the production script", "awaiting_viewing": "watch the output and send the evidence",
                 "needs_you": "look at the last reply", "failed_turn": "look at Claude's problem", "interrupted": "resume the task",
                 "no_json": "decide about the reply with no JSON"}
        _log(ep, f"{r.get('task_id') or 'A task'} is waiting for you: {r.get('message') or s}",
             waiting=f"{r.get('task_id')}: {words.get(s, s)}.")
        return
    if runner._active():
        return
    p = plan.plan(ep)
    for g in p["gates"]:
        if g.get("kind") == "GUEST_WORDS" and actions.convention_of(ep):
            # Shashank's standing rule (2026-12-10): a guest's own claims are signed off as the guest's own story, every time
            oid = (g.get("targets") or {}).get("object_id")
            try:
                pv = actions.preview(ep, "guest_words_ok", {"object_id": oid})
                if pv["can_confirm"]:
                    actions.confirm(ep, pv["preview_id"])
                    _log(ep, f"{pv['summary']}, by your standing rule (the guest's words are the guest's own story).")
                    return
            except actions.ActionError as e:
                _log(ep, f"Couldn't sign off the guest's words on {oid}: {str(e)[:300]}")
    from .. import production_replace, reel_prep
    try:
        if reel_prep.pending(store.load_eid(ep)):
            # reels stopped before cutting for format and exact times: get them updated by themselves
            made = reel_prep.prepare(ep, log=lambda text: _log(ep, text))
            if made:
                _log(ep, "Asked Claude to update " + ", ".join(made) + " with the show's reel format and exact cut times.")
                return
    except (KeyError, FileNotFoundError):
        pass
    try:
        stale = production_replace.stale(store.load_eid(ep))
    except (KeyError, FileNotFoundError):
        stale = []
    for t in stale:
        # a revised piece gets a video task for its new version, by itself
        try:
            pv = actions.preview(ep, "replace_production_task", {"production_task_id": t["production_task_id"]})
            if pv["can_confirm"]:
                actions.confirm(ep, pv["preview_id"])
                _log(ep, pv["summary"] + ".")
                return
            _log(ep, f"Couldn't make a new video task for {t['target_object_id']}: "
                     + "; ".join(str(x.get("message"))[:200] for x in pv["validation"]["new_problems"][:3]))
        except actions.ActionError as e:
            _log(ep, f"Couldn't make a new video task for {t['target_object_id']}: {str(e)[:300]}")
    step = p["next"]
    if not step:
        gates = [g["title"] for g in p["gates"]]
        _log(ep, "Nothing left the engine may do on its own." + (" Waiting for you: " + "; ".join(gates) if gates else " The episode is done."),
             waiting="; ".join(gates) or None)
        return
    kind = step["kind"]
    if not st["auto_run"].get(kind):
        _log(ep, f"Next: {step['title']}. Auto-run is off for this kind of step, so it waits for you.", waiting=f"Start: {step['title']}.")
        return
    if kind == "STATUS_WRITE":
        from . import orchestration
        params = orchestration.params_for(step)
        if not params:
            _log(ep, f"Next: {step['title']}, which the console does not know how to write.", waiting=step["title"])
            return
        if not actions.convention_of(ep):
            _log(ep, f"Next: {step['title']}, but no versioning convention is chosen for {ep}.",
                 waiting="Make this status change yourself once, to choose the versioning convention.")
            return
        try:
            out = orchestration.run_write(ep, params)
        except actions.ActionError as e:
            _log(ep, f"{step['title']} stopped: {str(e)[:400]}", waiting=step["title"])
            return
        _log(ep, f"{step['title']}: stored as EID v{out['new_eid_version']:04d}.")
        return
    # Only tries since the editor last pressed Start or Try again count: before, three old failures stopped auto-run
    # again at once, so Try again could never work (Ritu, 2026-12-11).
    since = datetime.fromisoformat(state(ep).get("started_at") or "2000-01-01T00:00:00+05:30")
    tries = [r for r in runner.runs_for(ep) if runner._same_step(r.get("step") or {}, step)
             and datetime.fromisoformat(r["started_at"]) >= since]
    if len(tries) >= 3 and all(r["status"] == "failed" for r in tries[:3]):
        _log(ep, f"{step['title']} failed to start 3 times in a row, so auto-run stopped trying. {tries[0].get('message') or ''}"[:500],
             waiting=f"{step['title']}: it keeps failing to start.")
        _set(ep, on=False, paused_at=now_ist())
        return
    try:
        nr = runner.start(ep, step)
    except runner.RunProblem as e:
        _log(ep, f"Could not start {step['title']}: {e}", waiting=step["title"])
        return
    _log(ep, f"Started {nr.get('task_id') or 'a task'}: {step['title']}.")


def resume_after_restart():
    """When the console starts, carry on with any episode that had auto-run on."""
    if any(s.get("on") for s in _load().values()):
        ensure_thread()
