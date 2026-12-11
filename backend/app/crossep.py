"""Compilations across episodes: one 10 to 12 minute YouTube video on a single train of thought, with each guest's view.

Shashank, 2026-12-11: "when Podcast Brain has more than 2 episodes in its memory, it should be able to see their
transcripts, see if there are any ideas in both of them that can be merged and then suggest a compilation of those
podcasts into one video talking about a singular train of thought with perspectives from different guests". His
answers: cross-episode only (a compilation from one episode is unnecessary), run when he presses a button, 10 to 12
minutes in the YouTube format with a title card that fades after about 4 seconds, the first moment is the question
and the rest are answers, matched by context, not by the words.

How it works, in three steps the editor starts himself:
1. Find ideas: Claude reads every episode's transcript (each line carries its segment ID, time and speaker) and
   suggests ideas two or more guests speak to, with the moments in each episode.
2. Plan: for the idea he picks, Claude orders the moments into one cut list (opening question, then answers) by
   segment ID. The console turns segment IDs into exact times from the dossier, so no time is ever typed by Claude,
   and checks the length. He can ask for changes in his own words; the plan is made again with them.
3. Cut: the console cuts the video itself with FFmpeg (no script from Claude): 1920x1080, title card that fades out
   at 4 s, each guest's name when they first appear, the show's caption look, soft music under the voices, and a
   timestamps list for YouTube.

Everything is kept in `Podcast Brain/Cross-episode Compilations/`, outside every episode's dossier: the dossier and
its validator are single-episode by design (Doc 02 §35 leaves cross-episode work to a later library). Nothing here
writes to an episode."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

from . import captions, carousel_images, config, music, store, timing
from .engine import settings as cfg

IST = ZoneInfo("Asia/Kolkata")
FOLDER = "Cross-episode Compilations"
MIN_S, MAX_S = 10 * 60, 12 * 60          # his length: 10 to 12 minutes
SHORTEST_S = 3 * 60                       # below this a plan isn't a compilation at all
TITLE_CARD_S = 4.0                        # the title card fades out after about 4 seconds
W, H = 1920, 1080
FPS = 30
MAX_FIX_TURNS = 2                         # times a plan goes back to Claude to fix its length or IDs

_lock = threading.RLock()
_job: dict = {"thread": None}


class CrossProblem(Exception):
    pass


def now() -> str:
    return datetime.datetime.now(IST).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ storage

def root() -> Path:
    d = config.library() / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state_path() -> Path:
    return root() / "compilations.json"


def load() -> dict:
    p = _state_path()
    if p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            st = {}
    else:
        st = {}
    st.setdefault("scans", [])
    st.setdefault("compilations", [])
    return st


def save(st: dict):
    with _lock:
        tmp = _state_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_state_path())


def _update(kind: str, oid: str, **kw):
    with _lock:
        st = load()
        for x in st[kind]:
            if x["id"] == oid:
                x.update(kw)
        save(st)


def _get(kind: str, oid: str) -> dict:
    x = next((x for x in load()[kind] if x["id"] == oid), None)
    if not x:
        raise CrossProblem("That compilation isn't in the list any more.")
    return x


# ------------------------------------------------------------------ the episodes

def _video_sha(video: Path) -> str | None:
    imp = video.with_name(video.name + ".import.json")
    if imp.exists():
        try:
            return json.loads(imp.read_text(encoding="utf-8")).get("sha256")
        except ValueError:
            pass
    h = hashlib.sha256()
    with video.open("rb") as f:
        h.update(f.read(8 << 20))   # the first 8 MB is enough to tell two different videos apart
    return "head:" + h.hexdigest()


def _names(ep: str, eid: dict) -> dict[str, str]:
    """speaker_id -> the name to show: Himeesh for the host, the guest's name typed for this episode for the guest."""
    people = cfg.people_for(ep)
    out = {}
    for s in eid.get("speakers") or []:
        role = (s.get("speaker_role") or "").upper()
        if role == "HOST":
            out[s["speaker_id"]] = people["host"]
        elif role == "GUEST":
            out[s["speaker_id"]] = people["guest"] or s.get("display_name") or "Guest"
        else:
            out[s["speaker_id"]] = s.get("display_name") or "Someone"
    return out


def guest_of(ep: str, eid: dict) -> str:
    """The guest's name typed for this episode, else the guest speaker's name in the dossier."""
    return cfg.people_for(ep)["guest"] or next((s.get("display_name") for s in eid.get("speakers") or []
                                                if (s.get("speaker_role") or "").upper() == "GUEST" and s.get("display_name")), "")


def episodes() -> list[dict]:
    """Every episode, with whether it can take part: a transcript with times (to find ideas) and its own video (to cut)."""
    out = []
    shas: dict[str, list[str]] = {}
    for ep in store.episode_ids():
        try:
            eid = store.load_eid(ep)
        except Exception:  # noqa: BLE001 - an episode without a dossier yet
            continue
        segs = eid.get("transcript_segments") or []
        timed = sum(1 for s in segs if s.get("start_ms") is not None)
        guest = guest_of(ep, eid)
        video = carousel_images.episode_video(ep)
        row = {"episode_id": ep, "guest": guest, "segments": len(segs), "timed": timed, "video": video.name if video else None,
               "can_find": timed >= 20, "can_cut": bool(video), "problem": None}
        if not segs:
            row["problem"] = "Its transcript isn't ready yet."
        elif timed < 20:
            row["problem"] = "Its transcript has no times, so its moments can't be found in the video."
        elif not video:
            row["problem"] = "Its video isn't here yet, so its moments can be suggested but not cut."
        if video:
            shas.setdefault(_video_sha(video), []).append(ep)
        out.append(row)
    for eps in shas.values():
        if len(eps) > 1:   # the same file attached to two episodes: one of them has the wrong video
            for row in out:
                if row["episode_id"] in eps:
                    others = ", ".join(e for e in eps if e != row["episode_id"])
                    row["can_cut"] = False
                    row["problem"] = (f"It has the same video as {others}. One of them has the wrong video attached: add this "
                                      "episode's own master cut on its Files page before cutting.")
    return out


def _speech_lines(ep: str, eid: dict) -> tuple[list[dict], dict]:
    """The transcript in order, each line with its exact times (from the dossier) and speaker name."""
    tl = timing.Timeline(eid)
    names = _names(ep, eid)
    rows = []
    for s in tl.order:
        t = tl.times[s["segment_id"]]
        if t["start_ms"] is None:
            continue
        text = (s.get("original_text") or "").strip()
        rows.append({"id": s["segment_id"], "start_ms": t["start_ms"], "end_ms": t["end_ms"], "text": text,
                     "speaker": names.get(s.get("speaker_id")) if s.get("speaker_id") else None,
                     "speech": s.get("segment_type") not in ("NON_SPEECH", "OTHER")})
    return rows, {r["id"]: i for i, r in enumerate(rows)}


def _clock(ms: float) -> str:
    s = int(ms // 1000)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def transcript_file(ep: str, eid: dict) -> str:
    rows, _ = _speech_lines(ep, eid)
    lines = [f"# {ep}: {cfg.people_for(ep)['host']} talks with {guest_of(ep, eid) or 'a guest'}",
             "# Each line: [segment ID | start-end] speaker: words as spoken", ""]
    for r in rows:
        who = r["speaker"] if r["speech"] and r["speaker"] else "(not speech)"
        lines.append(f"[{r['id']} | {_clock(r['start_ms'])}-{_clock(r['end_ms'] or r['start_ms'])}] {who}: {r['text']}")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ talking to Claude

def _relay_mode() -> bool:
    return os.environ.get("PB_WORKER") == "relay"


def _claude() -> str | None:
    from .engine import runner
    return runner.claude_bin()


def ask(folder: Path, text: str, *, wait_s: int = 6 * 3600) -> str:
    """One question to Claude, read-only, in a folder holding the transcripts. Uses the editor's Claude plan through
    Claude Code (never an API key); in relay mode a helper answers through files, as for episode tasks."""
    if _relay_mode():
        n = len(list(folder.glob("message_*.md"))) + 1
        (folder / f"message_{n:02d}.md").write_text(text, encoding="utf-8")
        reply, done = folder / f"reply_{n:02d}.md", folder / f"reply_{n:02d}.done"
        end = time.time() + wait_s
        while time.time() < end:
            if reply.exists() and done.exists():
                return reply.read_text(encoding="utf-8")
            time.sleep(2)
        raise CrossProblem("No answer from Claude within 6 hours.")
    exe = _claude()
    if not exe:
        raise CrossProblem("Claude Code isn't set up on this computer, so Claude can't read the episodes.")
    tools = "Read,Grep,Glob"
    args = [exe, "-p", "--output-format", "json", "--tools", tools, "--allowedTools", tools,
            "--permission-mode", "dontAsk", "--strict-mcp-config"]
    model = (cfg.load().get("models") or {}).get("Compilation Intelligence")
    if model:
        args += ["--model", model]
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["TZ"] = "Asia/Kolkata"
    p = subprocess.run(args, input=text, capture_output=True, text=True, cwd=folder, env=env, timeout=60 * 60)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except ValueError:
        out = {}
    res = out.get("result") or ""
    if out.get("is_error") or (p.returncode != 0 and not res):
        msg = res or p.stderr or "Claude Code stopped without an answer."
        from .engine.runner import LIMIT_RE
        if LIMIT_RE.search(msg + p.stderr):
            raise CrossProblem("Your Claude plan's usage limit was reached. Press the button again after it resets.")
        raise CrossProblem("Claude Code reported a problem: " + msg.strip()[-400:])
    return res


JSON_RE = re.compile(r"```json\s*\n(.*?)```", re.S)


def last_json(reply: str) -> dict:
    blocks = JSON_RE.findall(reply or "")
    for b in reversed(blocks):
        try:
            return json.loads(b)
        except ValueError:
            continue
    try:
        return json.loads(reply.strip())
    except ValueError:
        raise CrossProblem("Claude's answer had no list in the expected shape.")


def _prepare_folder(folder: Path, eps: list[str]) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "transcripts").mkdir(exist_ok=True)
    names = []
    for ep in eps:
        name = f"transcripts/{ep}.txt"
        (folder / name).write_text(transcript_file(ep, store.load_eid(ep)), encoding="utf-8")
        names.append(name)
    from . import playbook
    (folder / "show_taste.md").write_text(playbook.text(), encoding="utf-8")
    return names


SHOW_RULES = """THE SHOW
- The host of every episode is {host}. The guests: {guests}.
- On screen everything is in plain words: never show segment IDs, record codes or episode numbers to the viewer.
- Whatever a guest says is their own view and usable as it is. There is no fact-checking.
- The transcripts are in the guest's own language (often Hindi and English mixed, written in Devanagari). Match ideas by
  meaning, not by words: the same question can be asked in different words, or in another language, in each episode.
- show_taste.md is the show's playbook for reels. Its taste applies here too: a moment must teach something new, say a
  known thing differently or make the viewer curious, and it needs enough context to stand on its own."""


def _rules(eps: list[str]) -> str:
    guests = "; ".join(f"{ep}: {guest_of(ep, store.load_eid(ep)) or 'not named yet'}" for ep in eps)
    return SHOW_RULES.format(host=cfg.people_for(eps[0])["host"], guests=guests)


def scan_prompt(eps: list[str], files: list[str], before: list[dict]) -> str:
    seen = "\n".join(f"- {s['title']}" for s in before[:20]) or "- none yet"
    return f"""You are Podcast Brain's compilation editor. Read these episode transcripts in this folder:
{chr(10).join('- ' + f for f in files)}

TASK
Find ideas, questions or trains of thought that guests from DIFFERENT episodes each speak to, so that one horizontal
YouTube video of 10 to 12 minutes can open on the question and then let each guest answer it in turn. Each suggestion
must use at least two episodes. An idea only one guest talks about is not a suggestion.

{_rules(eps)}

WHAT A GOOD SUGGESTION HAS
- One single train of thought: the viewer could say in one sentence what the video is about.
- An opening question: a moment where {cfg.people_for(eps[0])['host']} asks it (or close to it) in one of the episodes.
- Real answers from each guest; ideally enough together to fill 10 to 12 minutes, but a strong idea with less is still
  worth suggesting (give its real length). Perspectives that agree, add to or push against each other are best.
  Count the minutes honestly from the times on the lines.
- Moments given as ranges of segment IDs from the transcripts (first and last ID of each range, both inclusive),
  starting and ending on whole sentences.

Suggestions already made before (don't repeat them unless the episodes changed):
{seen}

ANSWER
Up to 5 suggestions, best first. If no idea is shared well enough, give an empty list and say why in "note".
End your answer with one ```json block in exactly this shape:
```json
{{"note": "one line about what you found",
  "suggestions": [
    {{"title": "a plain working title",
      "question": "the question the video answers, in plain words",
      "why": "one or two sentences: why these guests together make it worth watching",
      "minutes": 11,
      "opening": {{"episode_id": "EP_0000", "from": "SEG_0000", "to": "SEG_0000", "says": "what the host asks there"}},
      "moments": [{{"episode_id": "EP_0000", "from": "SEG_0000", "to": "SEG_0000", "says": "what the guest says there, one line"}}]
    }}]}}
```"""


def plan_prompt(eps: list[str], files: list[str], sug: dict, changes: list[str]) -> str:
    ch = ""
    if changes:
        ch = "\nTHE EDITOR ASKED FOR THESE CHANGES (newest last; follow every one of them):\n" + "\n".join(f"- {c}" for c in changes) + "\n"
    return f"""You are Podcast Brain's compilation editor. The editor picked this idea for a compilation across episodes:
```json
{json.dumps(sug, ensure_ascii=False, indent=1)}
```
The transcripts are in this folder:
{chr(10).join('- ' + f for f in files)}

TASK
Plan the exact cut list of one horizontal YouTube video of 10 to 12 minutes (600 to 720 seconds in total) on this single
train of thought.
- The video opens on the question: the "opening" is the moment where the host asks it. Keep it short and clear.
- Then the guests' answers, as "parts", in the order that tells the train of thought best. Alternate between guests
  where it flows; each part is one complete thought, starting and ending on whole sentences. The host's short
  follow-up inside an answer can stay when it's needed for context.
- Don't repeat a point. Leave out lines that aren't speech (music, noise).
- Every range is the first and last segment ID (both inclusive), taken exactly from the transcripts.
- Each part has a short chapter name in plain words for the YouTube timestamps.
- "title" is the YouTube title in plain words; "card" is the title card shown over the first 4 seconds (at most 8 words).
- If the episodes truly don't have 10 minutes on this idea, make the best shorter video (the editor is fine with that)
  and say why in "short_reason". Never pad it with moments that are off the idea.

{_rules(eps)}
{ch}
End your answer with one ```json block in exactly this shape:
```json
{{"title": "...", "card": "...", "short_reason": "",
  "opening": {{"episode_id": "EP_0000", "from": "SEG_0000", "to": "SEG_0000"}},
  "parts": [{{"episode_id": "EP_0000", "from": "SEG_0000", "to": "SEG_0000", "chapter": "..."}}]}}
```"""


# ------------------------------------------------------------------ turning segment IDs into times

def resolve(rng: dict, cache: dict) -> dict:
    """A range of segment IDs -> exact start and end in that episode's video, from the dossier. Raises on a bad ID."""
    ep = rng.get("episode_id")
    if ep not in cache:
        if ep not in store.episode_ids():
            raise CrossProblem(f"{ep} is not an episode.")
        cache[ep] = _speech_lines(ep, store.load_eid(ep))
    rows, pos = cache[ep]
    a, b = rng.get("from"), rng.get("to")
    if a not in pos or b not in pos:
        raise CrossProblem(f"{ep} has no timed segment {a if a not in pos else b}.")
    i, j = pos[a], pos[b]
    if j < i:
        i, j = j, i
    span = rows[i:j + 1]
    end = span[-1]["end_ms"] or span[-1]["start_ms"]
    if end <= span[0]["start_ms"]:
        raise CrossProblem(f"{ep} {a} to {b} has no length.")
    speakers = [r["speaker"] for r in span if r["speech"] and r["speaker"]]
    return {"episode_id": ep, "from": a, "to": b, "start_ms": span[0]["start_ms"], "end_ms": end,
            "speaker": max(set(speakers), key=speakers.count) if speakers else None,
            "lines": [{"start_ms": r["start_ms"], "end_ms": r["end_ms"] or r["start_ms"], "text": r["text"], "speaker": r["speaker"]}
                      for r in span if r["speech"] and r["text"]]}


def check_plan(p: dict) -> tuple[dict, list[str]]:
    """The plan with exact times filled in, and the problems to send back to Claude (empty = good)."""
    cache: dict = {}
    problems = []
    out = {"title": (p.get("title") or "").strip(), "card": (p.get("card") or "").strip(),
           "short_reason": (p.get("short_reason") or "").strip(), "opening": None, "parts": []}
    try:
        out["opening"] = resolve(p.get("opening") or {}, cache)
        host = cfg.people_for(out["opening"]["episode_id"])["host"]
        if out["opening"]["speaker"] != host:   # his choice: the video opens on Himeesh asking it on camera
            problems.append(f"The opening must be {host} asking the question; {out['opening']['from']} to "
                            f"{out['opening']['to']} is mostly {out['opening']['speaker'] or 'not speech'}.")
    except CrossProblem as e:
        problems.append(f"The opening question: {e}")
    for n, part in enumerate(p.get("parts") or [], 1):
        try:
            r = resolve(part, cache)
            r["chapter"] = (part.get("chapter") or "").strip()
            out["parts"].append(r)
        except CrossProblem as e:
            problems.append(f"Part {n}: {e}")
    if not out["title"]:
        problems.append("The plan has no title.")
    if not out["parts"]:
        problems.append("The plan has no parts.")
    if len({x["episode_id"] for x in out["parts"]}) < 2 and out["parts"]:
        problems.append("Every part comes from one episode; a compilation here always uses two or more episodes.")
    seen = []
    for n, x in enumerate(out["parts"], 1):
        for m, y in seen:
            if x["episode_id"] == y["episode_id"] and x["start_ms"] < y["end_ms"] and y["start_ms"] < x["end_ms"]:
                problems.append(f"Parts {m} and {n} overlap in {x['episode_id']}.")
        seen.append((n, x))
    total = length_s(out)
    out["seconds"] = round(total)
    if out["parts"] and total > MAX_S + 15:
        problems.append(f"It runs {_clock(total * 1000)}; it must be at most 12 minutes. Drop or shorten parts.")
    # Shorter than 10 minutes is fine when the guests don't share more on the idea (Shashank, 2026-12-11), but
    # only once Claude has said so: a short plan without a reason goes back to be filled out first.
    if out["parts"] and total < MIN_S - 15 and not out["short_reason"]:
        problems.append(f"It runs {_clock(total * 1000)}; aim for 10 to 12 minutes. Add parts if the episodes have more "
                        "on this idea; if they don't, keep it shorter and say why in short_reason.")
    if out["parts"] and total < SHORTEST_S:
        problems.append(f"It runs only {_clock(total * 1000)}; a compilation needs at least {SHORTEST_S // 60} minutes.")
    return out, problems


def length_s(plan: dict) -> float:
    rs = ([plan["opening"]] if plan.get("opening") else []) + (plan.get("parts") or [])
    return sum((r["end_ms"] - r["start_ms"]) / 1000 for r in rs)


def chapters(plan: dict) -> list[dict]:
    """YouTube timestamps: the question at 0:00, then a line wherever a part starts."""
    out, t = [], 0.0
    if plan.get("opening"):
        out.append({"at_s": 0, "text": "The question"})
        t += (plan["opening"]["end_ms"] - plan["opening"]["start_ms"]) / 1000
    for p in plan.get("parts") or []:
        who = p.get("speaker") or ""
        label = f"{who}: {p.get('chapter')}" if who and p.get("chapter") else (p.get("chapter") or who or "Part")
        out.append({"at_s": round(t), "text": label})
        t += (p["end_ms"] - p["start_ms"]) / 1000
    if out:
        out[0]["at_s"] = 0
    return out


def youtube_text(plan: dict) -> str:
    return "\n".join(f"{_clock(c['at_s'] * 1000)} {c['text']}" for c in chapters(plan))


# ------------------------------------------------------------------ background jobs

def busy() -> dict | None:
    st = load()
    for kind in ("scans", "compilations"):
        for x in st[kind]:
            if x.get("status") in ("finding", "planning", "cutting"):
                return x
    return None


def _start(fn, *args):
    t = threading.Thread(target=fn, args=args, daemon=True)
    _job["thread"] = t
    t.start()


def recover():
    """At start-up: a job the console was doing when it closed stopped with it. Say so; the button starts it again."""
    if not (config.library() / FOLDER / "compilations.json").exists():
        return
    with _lock:
        st = load()
        changed = False
        for kind in ("scans", "compilations"):
            for x in st[kind]:
                if x.get("status") in ("finding", "planning", "cutting"):
                    x["status"] = {"finding": "failed", "planning": "plan_failed", "cutting": "cut_failed"}[x["status"]]
                    x["message"] = "It stopped when the console closed. Press the button again to start it again."
                    changed = True
        if changed:
            save(st)


def _new_id(prefix: str, items: list[dict]) -> str:
    n = 1 + max([int(x["id"].split("-")[-1]) for x in items if x["id"].startswith(prefix)] or [0])
    return f"{prefix}-{n}"


def find_ideas(*, background: bool = True) -> dict:
    """Step 1: read every episode's transcript and suggest compilations across them."""
    if busy():
        raise CrossProblem("Claude is already working on a compilation. Wait for it to finish.")
    eps = [e["episode_id"] for e in episodes() if e["can_find"]]
    if len(eps) < 2:
        raise CrossProblem("This needs two or more episodes with a finished transcript. "
                           f"There {'is' if len(eps) == 1 else 'are'} {len(eps) or 'none'} now.")
    with _lock:
        st = load()
        sid = _new_id("ideas", st["scans"])
        st["scans"].insert(0, {"id": sid, "status": "finding", "started_at": now(), "episodes": eps, "suggestions": [],
                               "message": f"Claude is reading {len(eps)} episode transcripts…"})
        save(st)
    (_start if background else (lambda f, *a: f(*a)))(_find, sid)
    return _get("scans", sid)


def _find(sid: str):
    try:
        scan = _get("scans", sid)
        folder = root() / "work" / sid
        files = _prepare_folder(folder, scan["episodes"])
        before = [s for x in load()["scans"] if x["id"] != sid for s in x.get("suggestions") or []]
        out = last_json(ask(folder, scan_prompt(scan["episodes"], files, before)))
        cache: dict = {}
        good = []
        for n, s in enumerate(out.get("suggestions") or [], 1):
            try:
                opening = resolve(s.get("opening") or {}, cache)
                moments = [dict(resolve(m, cache), says=m.get("says") or "") for m in s.get("moments") or []]
            except CrossProblem:
                continue   # a suggestion that names a segment that isn't there is left out, not guessed at
            if len({m["episode_id"] for m in moments}) < 2:
                continue
            for m in [opening] + moments:
                m.pop("lines", None)
            good.append({"n": n, "title": s.get("title") or "Untitled idea", "question": s.get("question") or "",
                         "why": s.get("why") or "", "minutes": s.get("minutes"), "opening": dict(opening, says=(s.get("opening") or {}).get("says", "")),
                         "moments": moments, "episodes": sorted({m["episode_id"] for m in moments}),
                         "guests": [guest_of(e, store.load_eid(e)) or e for e in sorted({m["episode_id"] for m in moments})]})
        msg = (f"{len(good)} idea{'s' if len(good) != 1 else ''} found across the episodes." if good
               else "No idea is shared well enough by two guests yet. " + (out.get("note") or ""))
        _update("scans", sid, status="done", finished_at=now(), suggestions=good, note=out.get("note") or "", message=msg.strip())
    except Exception as e:  # noqa: BLE001
        _update("scans", sid, status="failed", finished_at=now(), message=_plain_error(e))


def _plain_error(e: Exception) -> str:
    if isinstance(e, CrossProblem):
        return str(e)
    (root() / "errors.log").open("a", encoding="utf-8").write(f"\n{now()}\n{traceback.format_exc()}")
    return f"Something went wrong ({type(e).__name__}). The details are in Cross-episode Compilations/errors.log."


def pick(scan_id: str, n: int, *, background: bool = True) -> dict:
    """Step 2: the editor picks one suggestion; Claude plans its cut list."""
    if busy():
        raise CrossProblem("Claude is already working on a compilation. Wait for it to finish.")
    scan = _get("scans", scan_id)
    sug = next((s for s in scan.get("suggestions") or [] if s["n"] == n), None)
    if not sug:
        raise CrossProblem("That idea isn't in the list any more.")
    with _lock:
        st = load()
        cid = _new_id("compilation", st["compilations"])
        st["compilations"].insert(0, {"id": cid, "number": int(cid.split("-")[-1]), "status": "planning", "started_at": now(),
                                      "suggestion": sug, "from_scan": scan_id, "changes": [], "plan": None, "versions": [],
                                      "message": "Claude is planning the cut list…"})
        save(st)
    (_start if background else (lambda f, *a: f(*a)))(_plan, cid)
    return _get("compilations", cid)


def ask_for_changes(cid: str, text: str, *, background: bool = True) -> dict:
    if busy():
        raise CrossProblem("Claude is already working on a compilation. Wait for it to finish.")
    text = (text or "").strip()
    if not text:
        raise CrossProblem("Write what you'd like changed.")
    c = _get("compilations", cid)
    _update("compilations", cid, changes=(c.get("changes") or []) + [text], status="planning",
            message="Claude is planning the cut list again with your changes…")
    (_start if background else (lambda f, *a: f(*a)))(_plan, cid)
    return _get("compilations", cid)


def _plan(cid: str):
    try:
        c = _get("compilations", cid)
        sug = c["suggestion"]
        eps = sorted({m["episode_id"] for m in sug["moments"]} | {sug["opening"]["episode_id"]})
        folder = root() / "work" / cid
        files = _prepare_folder(folder, eps)
        brief = {k: sug[k] for k in ("title", "question", "why")}
        brief["opening"] = {k: sug["opening"][k] for k in ("episode_id", "from", "to", "says")}
        brief["moments"] = [{k: m[k] for k in ("episode_id", "from", "to", "says")} for m in sug["moments"]]
        text = plan_prompt(eps, files, brief, c.get("changes") or [])
        for turn in range(MAX_FIX_TURNS + 1):
            raw = last_json(ask(folder, text))
            plan, problems = check_plan(raw)
            if not problems:
                break
            text = ("The console checked your plan and found these problems. Fix them and give the whole plan again, "
                    "in the same ```json shape:\n" + "\n".join(f"- {p}" for p in problems))
        else:
            raise CrossProblem("Claude's plan still had problems after fixing it twice: " + "; ".join(problems))
        plan["episodes"] = eps
        plan["youtube"] = youtube_text(plan)
        _update("compilations", cid, status="planned", plan=plan, planned_at=now(),
                message=f"Planned: {_clock(plan['seconds'] * 1000)} long, {len(plan['parts'])} parts. Check it and press Cut this video.")
    except Exception as e:  # noqa: BLE001
        _update("compilations", cid, status="plan_failed", message=_plain_error(e))


# ------------------------------------------------------------------ cutting

def cut(cid: str, *, background: bool = True) -> dict:
    """Step 3: the console cuts the planned video itself."""
    if busy():
        raise CrossProblem("Claude is already working on a compilation. Wait for it to finish.")
    c = _get("compilations", cid)
    if not c.get("plan"):
        raise CrossProblem("This compilation has no plan yet.")
    if not shutil.which("ffmpeg"):
        raise CrossProblem("FFmpeg isn't installed on this computer, so videos can't be cut.")
    rows = {e["episode_id"]: e for e in episodes()}
    for ep in c["plan"]["episodes"]:
        if not rows.get(ep, {}).get("can_cut"):
            raise CrossProblem(f"{rows.get(ep, {}).get('guest') or ep}'s episode can't be cut: "
                               f"{rows.get(ep, {}).get('problem') or 'it is missing.'}")
    _update("compilations", cid, status="cutting", message="Cutting the video…", cut_started_at=now())
    (_start if background else (lambda f, *a: f(*a)))(_cut, cid)
    return _get("compilations", cid)


def _safe_name(s: str) -> str:
    s = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", s).strip().strip(".")
    return re.sub(r"\s+", " ", s)[:80] or "Compilation"


def _run(cmd: list[str], cwd: Path, log: Path, timeout: int = 3 * 3600):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n$ {' '.join(cmd)}\nexit {p.returncode}\n{p.stderr[-3000:]}\n")
    if p.returncode != 0:
        raise CrossProblem("FFmpeg stopped while cutting: " + (p.stderr.strip().splitlines() or ["no message"])[-1][:300])


def _clip(video: Path, r: dict, dest: Path, work: Path, log: Path):
    start, dur = r["start_ms"] / 1000, (r["end_ms"] - r["start_ms"]) / 1000
    fade = min(0.12, dur / 4)
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,"
          f"setsar=1,fps={FPS},format=yuv420p")
    af = f"aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d={fade:.2f},afade=t=out:st={max(0, dur - fade):.2f}:d={fade:.2f}"
    _run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{dur:.3f}",
          "-vf", vf, "-af", af, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
          "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(dest)], work, log)


def _srt_time(s: float) -> str:
    ms = max(0, round(s * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def subtitles(plan: dict) -> str:
    """Captions timed to the finished video: each spoken line, split into phrases of at most 8 words, its time shared
    out by word length (the same way the reels' captions are timed when exact word times aren't available)."""
    cues, t0 = [], 0.0
    for r in ([plan["opening"]] if plan.get("opening") else []) + plan["parts"]:
        a, b = r["start_ms"], r["end_ms"]
        for ln in r.get("lines") or []:
            s, e = max(a, ln["start_ms"]), min(b, ln["end_ms"])
            words = ln["text"].split()
            if e <= s or not words:
                continue
            chunks = [words[i:i + 8] for i in range(0, len(words), 8)]
            weights = [sum(captions._weight(w) for w in ch) for ch in chunks]
            tot, cur = sum(weights), s
            for ch, wgt in zip(chunks, weights):
                d = (e - s) * wgt / tot
                cues.append((t0 + (cur - a) / 1000, t0 + (cur + d - a) / 1000, " ".join(ch)))
                cur += d
        t0 += (b - a) / 1000
    return "\n".join(f"{i}\n{_srt_time(s)} --> {_srt_time(e)}\n{t}\n" for i, (s, e, t) in enumerate(cues, 1))


def overlays(plan: dict) -> tuple[list[str], list[str]]:
    """Extra ASS styles and events: the title card (fades out at 4 s) and each speaker's name when they first appear."""
    size = round(H * 0.075)
    styles = [f"Style: Card,{captions.FONT},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,3,"
              f"{round(size * 0.45)},0,5,{round(W * 0.12)},{round(W * 0.12)},0,1",
              f"Style: Name,{captions.FONT},{round(H * 0.046)},&H00FFFFFF,&H00FFFFFF,&H00D6535B,&H00D6535B,0,0,0,0,100,100,0,0,3,"
              f"{round(H * 0.012)},0,7,{round(W * 0.035)},{round(W * 0.035)},{round(H * 0.05)},1"]
    ev = []
    card = plan.get("card") or plan.get("title")
    if card:
        ev.append(f"Dialogue: 1,{captions._ass_time(0)},{captions._ass_time(TITLE_CARD_S)},Card,,0,0,0,,"
                  f"{{\\fad(250,700)}}{captions._esc(card)}")
    t, seen = 0.0, set()
    for r in ([plan["opening"]] if plan.get("opening") else []) + plan["parts"]:
        who = r.get("speaker")
        start = t + (TITLE_CARD_S if t == 0 else 0)   # the first name waits for the title card to go
        if who and who not in seen and (r["end_ms"] - r["start_ms"]) / 1000 > (start - t) + 2:
            seen.add(who)
            ev.append(f"Dialogue: 1,{captions._ass_time(start + 0.3)},{captions._ass_time(start + 4.3)},Name,,0,0,0,,"
                      f"{{\\fad(200,300)}}{captions._esc(who)}")
        t += (r["end_ms"] - r["start_ms"]) / 1000
    return styles, ev


def _music_track(number: int) -> Path | None:
    if not (cfg.load().get("compilation_format") or {}).get("music"):
        return None
    ts = [Path(t["path"]) for t in music.tracks()]
    if not ts:
        return None
    calm = [t for t in ts if re.search(r"calm|piano|soft|ambient", t.name, re.I)] or ts
    return calm[(number - 1) % len(calm)]


def _cut(cid: str):
    c = _get("compilations", cid)
    plan = c["plan"]
    work = root() / "work" / cid / "cut"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    log = work / "cut.log"
    try:
        videos = {ep: carousel_images.episode_video(ep) for ep in plan["episodes"]}
        pieces = ([plan["opening"]] if plan.get("opening") else []) + plan["parts"]
        names = []
        for i, r in enumerate(pieces, 1):
            _update("compilations", cid, message=f"Cutting part {i} of {len(pieces)}…")
            name = f"clip_{i:02d}.mp4"
            _clip(videos[r["episode_id"]], r, work / name, work, log)
            names.append(name)
        (work / "clips.txt").write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
        _update("compilations", cid, message="Joining the parts…")
        _run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "clips.txt", "-c", "copy", "joined.mp4"], work, log)
        srt = subtitles(plan)
        cues = captions.read_srt(srt)
        ass = captions.build_ass(cues, W, H, captions.chosen()) if cues else captions.build_ass([], W, H, captions.chosen())
        styles, events = overlays(plan)
        ass = ass.replace("\n\n[Events]\n", "\n" + "\n".join(styles) + "\n\n[Events]\n", 1) + "\n".join(events) + "\n"
        (work / "pictures.ass").write_text(ass, encoding="utf-8")
        fonts = work / "caption_fonts"
        fonts.mkdir(exist_ok=True)
        shutil.copy2(captions.FONTS / captions.FONT_FILE, fonts / captions.FONT_FILE)
        total = length_s(plan)
        track = _music_track(c.get("number") or 1)
        _update("compilations", cid, message="Adding the title card, captions" + (" and music…" if track else "…"))
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", "joined.mp4"]
        if track:
            cmd += ["-stream_loop", "-1", "-i", str(track)]
            fx = (f"[0:v]ass=pictures.ass:fontsdir=caption_fonts[v];"
                  f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.1,afade=t=in:d=1,"
                  f"afade=t=out:st={max(0, total - 2):.2f}:d=2,atrim=0:{total:.2f}[m];"
                  f"[0:a]asplit=2[voice][key];[m][key]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=400[duck];"
                  f"[voice][duck]amix=inputs=2:duration=first:normalize=0[a]")
            cmd += ["-filter_complex", fx, "-map", "[v]", "-map", "[a]"]
        else:
            cmd += ["-vf", "ass=pictures.ass:fontsdir=caption_fonts", "-map", "0:v:0", "-map", "0:a:0"]
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", "final.mp4"]
        _run(cmd, work, log, timeout=6 * 3600)
        got = _duration(work / "final.mp4")
        if not got or abs(got - total) > 3:
            raise CrossProblem(f"The finished video is {got or 0:.0f} s long but the plan is {total:.0f} s; it wasn't kept.")
        out = root() / f"{c['number']:02d} {_safe_name(plan['title'])}"
        version = 1 + len(c.get("versions") or [])
        dest = out / (f"v{version}" if version > 1 else "")
        dest.mkdir(parents=True, exist_ok=True)
        base = _safe_name(plan["title"])
        shutil.move(str(work / "final.mp4"), dest / f"{base}.mp4")
        (dest / f"{base}.srt").write_text(srt, encoding="utf-8")
        (dest / "YouTube timestamps.txt").write_text(youtube_text(plan) + "\n", encoding="utf-8")
        (dest / "cut list.json").write_text(json.dumps({k: v for k, v in plan.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.copy2(log, dest / "cut log.txt")
        shutil.rmtree(work, ignore_errors=True)   # the clips are big; the finished video is all that's kept
        rel = str((dest / f"{base}.mp4").relative_to(root()))
        _update("compilations", cid, status="made", made_at=now(), video=rel, seconds=round(got),
                versions=(c.get("versions") or []) + [{"version": version, "video": rel, "made_at": now(), "title": plan["title"]}],
                message=f"Made: {_clock(got * 1000)} long. Watch it below.")
    except Exception as e:  # noqa: BLE001
        _update("compilations", cid, status="cut_failed", message=_plain_error(e))


def _duration(f: Path) -> float | None:
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                           capture_output=True, text=True, timeout=60)
        return float(p.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def file_path(rel: str) -> Path:
    p = (root() / rel).resolve()
    if root().resolve() not in p.parents or not p.is_file():
        raise CrossProblem("No such file.")
    return p


def status() -> dict:
    st = load()
    eps = episodes()
    return {"episodes": eps, "ready": sum(1 for e in eps if e["can_find"]) >= 2, "busy": bool(busy()),
            "latest_scan": st["scans"][0] if st["scans"] else None,
            "compilations": [{k: v for k, v in c.items()} for c in st["compilations"]],
            "folder": str(root()), "min_minutes": MIN_S // 60, "max_minutes": MAX_S // 60}
