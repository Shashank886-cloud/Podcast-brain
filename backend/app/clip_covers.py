"""Clip covers: Instagram reel covers (thumbnails) for the show's clips page.

Shashank, 2026-12-15: "give the clips to the bot, its transcript and the bot understands the emotional angle of the
clip and based on it, gives a well defined thumbnail". His rules: Instagram covers only (the clip itself is never
edited); at most 4 words of text, which must make the viewer curious or need to watch; Himeesh's and the guest's
expressions match the mood ("agar baat serious hai, to expression serious rehna chahiye"); a picture of what the clip
is about goes behind them only when it is something recognisable (his example: Putin and a mushroom cloud behind a
serious host and guest, "World War 3?"); one theme across the clips page, so a reel on Discover reads as Himeesh's.

How it works (one job at a time, like compilations):
1. Clips are dropped in `Clip Covers/Clips Inbox/` (or a folder set on the page, e.g. a synced Google Drive folder).
   Check for new clips lists them.
2. Make covers: the clip is transcribed on this computer (the existing Whisper worker, fast model); Claude looks at
   every new photo in `People Photos/<Name>/` once and tags its expression and angle; then Claude reads the clip's
   transcript, the photo tags and the cover guide and plans three covers (mood, the line behind it, layout, a hook of
   at most 4 words, which photo of each person). The console checks the plan and sends problems back once.
3. A recognisable topic gets a freely licensed background picture (the show's B-roll Library, then Wikimedia
   Commons, credit kept), found with the same search as reel b-roll.
4. Three half-size drafts are drawn in the house style. The editor swaps photos, backgrounds or words, then picks one:
   the full 1080x1920 cover is saved in `Clip Covers/Final Covers/`.

Nothing here writes to an episode. Everything lives in `Podcast Brain/Clip Covers/`.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import config
from .engine import settings as cfg

IST = ZoneInfo("Asia/Kolkata")
FOLDER = "Clip Covers"
W, H = 1080, 1920                  # Instagram reel cover
SAFE_TOP, SAFE_BOTTOM = 240, 1680  # the profile grid shows only the middle 3:4 (1080x1440)
DRAFT = 0.5                        # drafts are drawn at half size
MAX_WORDS = 4                      # his golden rule
OPTIONS = 3
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
PHOTO = (".jpg", ".jpeg", ".png", ".webp")
FONTS = Path(__file__).parent / "fonts"
GUIDE = Path(__file__).with_name("clip_covers_guide.md")
DEVA = re.compile(r"[ऀ-ॿ]")
MAX_FIX_TURNS = 1
TAG_BATCH = 30
SEG_MODEL = "u2net_human_seg.onnx"
SEG_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
SEG_BYTES = 175_997_641
SEG_SIZE = "about 176 MB"

MOODS = {   # mood -> accent colour, and the photo expressions that fit it, best first
    "serious": ((229, 56, 59), ("serious", "intense", "thoughtful", "neutral", "sad")),
    "shocking": ((255, 214, 10), ("shocked", "surprised", "intense", "serious")),
    "controversial": ((255, 84, 0), ("intense", "serious", "confident", "surprised")),
    "emotional": ((78, 168, 222), ("sad", "thoughtful", "serious", "smiling")),
    "inspiring": ((255, 159, 28), ("confident", "smiling", "thoughtful", "neutral")),
    "funny": ((128, 237, 153), ("laughing", "smiling", "surprised")),
    "curious": ((0, 209, 255), ("thoughtful", "surprised", "confident", "neutral")),
}
EXPRESSIONS = ("serious", "intense", "thoughtful", "sad", "neutral", "confident", "smiling", "laughing", "surprised", "shocked")
LAYOUTS = ("duo", "solo", "quote")

# Three starting directions for the house look. One is used for every cover, so the grid reads as one show; the mood
# changes only the accent. Shashank picks one (and it gets refined with him); "Ink" until then.
STYLES = {
    "Ink": {"base": (11, 11, 14), "text": (255, 255, 255), "tag": (255, 255, 255), "rim": (255, 255, 255), "rim_px": 6,
            "highlight": "colour", "bg_dim": 0.42, "bg_grey": 0.55, "font": "Inter-ExtraBold", "light": False,
            "about": "Near-black, white type, one bright accent word: a quiet, serious look like a documentary."},
    "Signal": {"base": None, "text": (255, 255, 255), "tag": (255, 255, 255), "rim": None, "rim_px": 8,
               "highlight": "box", "bg_dim": 0.5, "bg_grey": 1.0, "font": "PBCaptions-ExtraBold", "light": False,
               "about": "A deep field in the mood's colour, heavy type, the key word in a bright box: loud and instantly recognisable."},
    "Paper": {"base": (242, 236, 226), "text": (22, 19, 16), "tag": (22, 19, 16), "rim": (255, 255, 255), "rim_px": 0,
              "highlight": "colour", "bg_dim": 0.0, "bg_grey": 1.0, "font": "Manrope", "light": True,
              "about": "Warm off-white, dark editorial type, faces with a soft shadow: calm and premium."},
}

_lock = threading.RLock()
_running: set[str] = set()
_job: dict = {"thread": None}
IN_FLIGHT = {"working": "failed"}


class CoverProblem(Exception):
    pass


def now() -> str:
    return datetime.datetime.now(IST).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ folders and state

def root() -> Path:
    d = config.library() / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    return d


def photos_dir() -> Path:
    d = root() / "People Photos"
    d.mkdir(parents=True, exist_ok=True)
    (d / host()).mkdir(exist_ok=True)
    return d


def final_dir() -> Path:
    d = root() / "Final Covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    d = root() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def host() -> str:
    return (cfg.load().get("people") or {}).get("host") or "Himeesh"


def _state_path() -> Path:
    return root() / "covers.json"


def load() -> dict:
    p = _state_path()
    st = {}
    if p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            st = {}
    st.setdefault("settings", {})
    st["settings"].setdefault("inbox", "")
    st["settings"].setdefault("style", "Ink")
    st["settings"].setdefault("brand", host().upper())
    st.setdefault("clips", [])
    st.setdefault("photos", {})
    st.setdefault("cutouts", {"status": "off", "message": ""})
    return st


def save(st: dict):
    with _lock:
        tmp = _state_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_state_path())


def _clip(st: dict, cid: str) -> dict:
    c = next((c for c in st["clips"] if c["id"] == cid), None)
    if not c:
        raise CoverProblem("That clip isn't in the list any more.")
    return c


def _update(cid: str, **kw):
    with _lock:
        st = load()
        _clip(st, cid).update(kw)
        save(st)


def get(cid: str) -> dict:
    return _clip(load(), cid)


def inbox() -> Path:
    s = load()["settings"]
    if s.get("inbox"):
        return Path(s["inbox"])
    d = root() / "Clips Inbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fingerprint(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        h.update(f.read(8 << 20))   # the first 8 MB tells two files apart
    h.update(str(p.stat().st_size).encode())
    return h.hexdigest()[:20]


def _rel(p: Path) -> str:
    return str(p.resolve().relative_to(root().resolve()))


def file_path(rel: str) -> Path:
    p = (root() / rel).resolve()
    if root().resolve() not in p.parents or not p.is_file():
        raise CoverProblem("No such file.")
    return p


# ------------------------------------------------------------------ settings

def set_settings(*, inbox_path: str | None = None, style: str | None = None, brand: str | None = None) -> dict:
    with _lock:
        st = load()
        s = st["settings"]
        if inbox_path is not None:
            v = inbox_path.strip()
            if v and not Path(v).expanduser().is_dir():
                raise CoverProblem("That folder doesn't exist on this computer. Copy its full path from Finder.")
            s["inbox"] = str(Path(v).expanduser()) if v else ""
        if style is not None:
            if style not in STYLES:
                raise CoverProblem("That look isn't one of the three.")
            s["style"] = style
        if brand is not None:
            b = brand.strip()
            if len(b) > 24:
                raise CoverProblem("Keep the name on the cover to 24 letters or fewer.")
            s["brand"] = b
        save(st)
    if style is not None or brand is not None:
        redraw_all()
    return status()


# ------------------------------------------------------------------ clips

def check_inbox() -> dict:
    """List clips dropped in the inbox that aren't on the page yet (matched by their content, not their name)."""
    d = inbox()
    if not d.is_dir():
        raise CoverProblem("The clips folder can't be found. Check the folder on this page.")
    files = sorted((p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO and not p.name.startswith(".")),
                   key=lambda p: p.stat().st_mtime)
    added = 0
    with _lock:
        st = load()
        known = {c["sha"] for c in st["clips"]}
        for p in files:
            try:
                sha = _fingerprint(p)
            except OSError:
                continue
            if sha in known:
                continue
            n = 1 + max([c["number"] for c in st["clips"]] or [0])
            st["clips"].insert(0, {"id": f"clip-{n}", "number": n, "name": p.stem, "file": str(p.resolve()), "sha": sha,
                                   "added_at": now(), "status": "new", "message": "Waiting for you to press Make covers.",
                                   "transcript": None, "guest": "", "plan": None, "options": [], "backgrounds": [],
                                   "changes": [], "final": None})
            known.add(sha)
            added += 1
        save(st)
    return {"added": added, **status()}


def remove(cid: str) -> dict:
    """Take a clip off the page (its files stay where they are)."""
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        st["clips"] = [x for x in st["clips"] if x["id"] != cid]
        save(st)
    return status()


# ------------------------------------------------------------------ jobs

def busy() -> dict | None:
    with _lock:
        st = load()
        changed = False
        for c in st["clips"]:
            if c["status"] == "working" and c["id"] not in _running:
                c["status"], c["message"] = "failed", "It stopped before it finished. Press Make covers again."
                changed = True
        if changed:
            save(st)
        return next((c for c in st["clips"] if c["status"] == "working"), None)


def recover():
    """At start-up: a job this console was doing when it closed stopped with it."""
    if _state_path().exists():
        busy()


def _plain_error(e: Exception) -> str:
    if isinstance(e, CoverProblem):
        return str(e)
    with (root() / "errors.log").open("a", encoding="utf-8") as f:
        f.write(f"\n{now()}\n{traceback.format_exc()}")
    return f"Something went wrong ({type(e).__name__}). The details are in Clip Covers/errors.log."


def make(cid: str, *, background: bool = True) -> dict:
    """Transcribe (if needed), tag new photos, plan three covers and draw them."""
    with _lock:
        if busy():
            raise CoverProblem("Claude is already making covers. Wait for it to finish.")
        st = load()
        c = _clip(st, cid)
        if not Path(c["file"]).is_file():
            raise CoverProblem("The clip's file isn't in the folder any more.")
        _running.add(cid)
        c.update(status="working", started_at=now(), message="Starting…")
        save(st)
    _start([cid], background)
    return get(cid)


def make_all_new(*, background: bool = True) -> dict:
    with _lock:
        if busy():
            raise CoverProblem("Claude is already making covers. Wait for it to finish.")
        st = load()
        todo = [c["id"] for c in reversed(st["clips"]) if c["status"] == "new" and Path(c["file"]).is_file()]
        if not todo:
            raise CoverProblem("There are no new clips. Drop clips in the folder and press Check for new clips.")
        for c in st["clips"]:
            if c["id"] in todo:
                c.update(status="working" if c["id"] == todo[0] else "new",
                         message="Starting…" if c["id"] == todo[0] else "Waiting for the clips before it.")
        _running.update(todo)
        save(st)
    _start(todo, background)
    return status()


def _start(ids: list[str], background: bool):
    def go():
        for cid in ids:
            try:
                _update(cid, status="working", message="Starting…")
                _make(cid)
            except Exception as e:  # noqa: BLE001 - a job never dies without saying why
                _update(cid, status="failed", message=_plain_error(e))
            finally:
                with _lock:
                    _running.discard(cid)
    if background:
        t = threading.Thread(target=go, daemon=True)
        _job["thread"] = t
        t.start()
    else:
        go()


def _make(cid: str):
    c = get(cid)
    work = root() / "work" / cid
    work.mkdir(parents=True, exist_ok=True)
    if not c.get("transcript"):
        _update(cid, message="Writing down what is said in the clip (on this computer, a few minutes)…")
        _update(cid, transcript=transcribe(Path(c["file"]), work))
    _update(cid, message="Claude is looking at the photos of Himeesh and the guests…")
    tag_photos(work)
    _update(cid, message="Claude is reading the clip and planning three covers…")
    plan = _plan(cid, work)
    _update(cid, message="Finding a picture of what the clip is about…" if plan["topic"].get("recognisable") else "Drawing the covers…")
    bgs = find_backgrounds(plan, work)
    with _lock:
        st = load()
        c = _clip(st, cid)
        c["plan"], c["backgrounds"], c["guest"] = plan, bgs, plan.get("guest") or c.get("guest") or ""
        c["options"] = [_option_from(o, i + 1, bgs, plan, c["guest"], st) for i, o in enumerate(plan["options"])]
        c["final"] = None
        save(st)
    for o in get(cid)["options"]:
        draw_option(cid, o["n"])
    _update(cid, status="ready", finished_at=now(),
            message=f"Three covers are ready. The mood: {plan['mood']}. Swap anything, then pick one.")


# ------------------------------------------------------------------ transcribing

def transcribe(video: Path, work: Path) -> list[dict]:
    from . import transcribe as tr
    with tr._lock:
        if any(j["status"] in ("waiting", "running") for j in tr._jobs.values()):
            raise CoverProblem("An episode is being transcribed right now. Make covers again once it has finished.")
    eng = tr.engine()
    if not eng:
        raise CoverProblem("Automatic transcription isn't set up on this computer.")
    out = work / "transcript.json"
    worker = os.environ.get("PB_TRANSCRIBE_WORKER") or str(tr.WORKER)
    cmd = [sys.executable, worker, "--media", str(video), "--out", str(out), "--engine", eng,
           "--model", tr.MODELS["fast"][eng], "--language", "hi", "--prompt", tr.STYLE_PROMPT]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3 * 3600)
    if p.returncode != 0 or not out.exists():
        tail = [json.loads(x).get("message") for x in p.stdout.splitlines() if x.startswith("{") and '"error"' in x]
        raise CoverProblem("The clip couldn't be transcribed. " + (tail[-1] if tail and tail[-1] else (p.stderr or "")[-300:]))
    segs = json.loads(out.read_text(encoding="utf-8")).get("segments") or []
    return [{"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": (s.get("text") or "").strip()}
            for s in segs if (s.get("text") or "").strip()]


def _clock(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def transcript_text(c: dict) -> str:
    return "\n".join(f"[{_clock(t['start'])}-{_clock(t['end'])}] {t['text']}" for t in c.get("transcript") or [])


# ------------------------------------------------------------------ photos

def people() -> list[dict]:
    """Each person's folder in People Photos, with how many photos it has and how many Claude has looked at."""
    st = load()
    out = []
    for d in sorted(photos_dir().iterdir(), key=lambda d: (d.name != host(), d.name.lower())):
        if not d.is_dir() or d.name.startswith("."):
            continue
        files = [p for p in d.iterdir() if p.suffix.lower() in PHOTO and not p.name.startswith(".")]
        tagged = sum(1 for k, v in st["photos"].items() if v.get("person") == d.name and v.get("expression"))
        out.append({"name": d.name, "photos": len(files), "tagged": min(tagged, len(files)), "host": d.name == host()})
    return out


def scan_photos() -> dict:
    """Every photo in People Photos, by fingerprint. Photos removed from the folders are dropped from the list."""
    with _lock:
        st = load()
        seen = {}
        for d in photos_dir().iterdir():
            if not d.is_dir() or d.name.startswith("."):
                continue
            for p in d.iterdir():
                if p.suffix.lower() not in PHOTO or p.name.startswith("."):
                    continue
                try:
                    key = _fingerprint(p)
                except OSError:
                    continue
                rec = st["photos"].get(key) or {}
                rec.update(person=d.name, file=_rel(p))
                seen[key] = rec
        st["photos"] = seen
        save(st)
    return seen


def _small(key: str, rec: dict, dest: Path) -> Path:
    out = dest / f"{key}.jpg"
    if not out.exists():
        im = ImageOps.exif_transpose(Image.open(root() / rec["file"])).convert("RGB")
        im.thumbnail((768, 768))
        im.save(out, quality=85)
    return out


def face_box(img: Image.Image) -> tuple[float, float, float, float] | None:
    """The largest face in a photo, as shares of the photo: x, y, w, h."""
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except ImportError:
        return None
    clf = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))
    if clf.empty():
        return None
    g = img.convert("L")
    g.thumbnail((800, 800))
    a = cv2.equalizeHist(np.array(g))
    hits = clf.detectMultiScale(a, scaleFactor=1.1, minNeighbors=6, minSize=(int(g.height * 0.06),) * 2)
    if len(hits) == 0:
        return None
    x, y, w, h = max(hits, key=lambda r: r[2] * r[3])
    return (x / g.width, y / g.height, w / g.width, h / g.height)


def tag_photos(work: Path) -> int:
    """Claude looks at each photo it hasn't seen and records the expression, angle and gaze."""
    photos = scan_photos()
    todo = {k: v for k, v in photos.items() if not v.get("expression")}
    for k, v in photos.items():
        if "face" not in v:
            try:
                v["face"] = face_box(ImageOps.exif_transpose(Image.open(root() / v["file"])))
            except OSError:
                v["face"] = None
    with _lock:
        st = load()
        for k, v in photos.items():
            if k in st["photos"]:
                st["photos"][k]["face"] = v.get("face")
        save(st)
    if not todo:
        return 0
    folder = work / "photo_tags"
    (folder / "photos").mkdir(parents=True, exist_ok=True)
    keys = list(todo)
    done = 0
    for i in range(0, len(keys), TAG_BATCH):
        batch = keys[i:i + TAG_BATCH]
        names = []
        for k in batch:
            _small(k, todo[k], folder / "photos")
            names.append(f"- photos/{k}.jpg (this is {todo[k]['person']})")
        reply = _ask(folder, TAG_PROMPT.format(files="\n".join(names), expressions=", ".join(EXPRESSIONS)))
        got = {x.get("key") or Path(str(x.get("file") or "")).stem: x for x in _json(reply).get("photos") or []}
        with _lock:
            st = load()
            for k in batch:
                t = got.get(k)
                if not t or k not in st["photos"]:
                    continue
                expr = str(t.get("expression") or "").lower()
                st["photos"][k].update(expression=expr if expr in EXPRESSIONS else "neutral",
                                       angle=str(t.get("angle") or "")[:40], gaze=str(t.get("gaze") or "")[:40],
                                       usable=t.get("usable") is not False, note=str(t.get("note") or "")[:160])
                done += 1
            save(st)
    return done


TAG_PROMPT = """You are tagging photos for a podcast's Instagram reel covers. Look at each photo below with the Read tool
(it shows images). Each photo is of one known person; the name is given.

{files}

For each photo give:
- expression: one of {expressions}
- angle: front, three-quarter left, three-quarter right, profile left or profile right (which way the face turns)
- gaze: camera, off camera left, off camera right, down or up
- usable: false if the face is blurred, cut off, hidden or tiny, or the photo has someone else in front; true otherwise
- note: a few words on what makes it strong or weak for a cover (for example "hand on chin, intense, well lit")

Answer with one JSON block and nothing after it:
```json
{{"photos": [{{"key": "<file name without .jpg>", "expression": "...", "angle": "...", "gaze": "...", "usable": true, "note": "..."}}]}}
```"""


def ordered_photos(person: str, mood: str, st: dict | None = None) -> list[str]:
    """The person's usable photos, the ones whose expression fits the mood first."""
    st = st or load()
    fits = MOODS.get(mood, MOODS["curious"])[1]
    mine = [(k, v) for k, v in st["photos"].items() if v.get("person") == person and v.get("usable", True)]
    rank = {e: i for i, e in enumerate(fits)}
    mine.sort(key=lambda kv: (rank.get(kv[1].get("expression"), 99), kv[1].get("face") is None, kv[1]["file"]))
    return [k for k, _ in mine]


# ------------------------------------------------------------------ talking to Claude

def _ask(folder: Path, text: str) -> str:
    from . import crossep
    try:
        return crossep.ask(folder, text)
    except crossep.CrossProblem as e:
        raise CoverProblem(str(e).replace("read the episodes", "plan the covers"))


def _json(reply: str) -> dict:
    from . import crossep
    try:
        return crossep.last_json(reply)
    except crossep.CrossProblem:
        raise CoverProblem("Claude's answer wasn't in the expected shape. Press Make covers again.")


PLAN_PROMPT = """You plan Instagram reel covers for {host}'s podcast clips page. Read cover_guide.md first: it is the show's
cover playbook. Then read transcript.txt (what is said in this clip, with times; often Hindi and English mixed, in
Devanagari) and photos.json (the photos of each person you may use, tagged by expression and angle).

The host is always {host}. The guests we have photos of: {guests}. {guest_hint}

Work out:
1. mood: the clip's emotional angle, one of {moods}.
2. why: one plain sentence on why, and line: the words from the transcript that carry it (as said).
3. guest: which of the guests above speaks in this clip ("" if none of them).
4. topic: is the clip about something instantly recognisable that a picture can show (a named famous person, a real
   event, a well-known place, company or object)? If yes, recognisable: true, about: a few words, and searches: one or
   two short English searches for a freely licensed photo of it (a person's full name; an event or object in plain
   words, e.g. "nuclear explosion mushroom cloud"). Personal stories, mindset and advice clips are not: recognisable false.
5. options: exactly {n} different covers. Each has:
   - layout: duo ({host} and the guest side by side), solo (the guest alone, large) or quote (one face, the words large)
   - hook: AT MOST {max_words} WORDS, in Roman script (English, or everyday Hinglish like the show's captions; never
     Devanagari). It must make the viewer curious or feel they need to watch. A question is one way, not the only way.
     It may ask, but must never claim something the clip doesn't say. No hashtags, no emojis.
   - highlight: the one word of the hook to set in the accent colour
   - host_photo and guest_photo: keys from photos.json whose expression fits the mood (serious clip: serious faces).
     Use "" when the layout doesn't show that person or there's no photo of them.
   - why: a few words on the psychology this option uses
   Make the three options genuinely different (different hook angle, and a different layout or photo).
{changes}
Answer with one JSON block and nothing after it:
```json
{{"mood": "...", "why": "...", "line": "...", "guest": "...",
  "topic": {{"recognisable": false, "about": "", "searches": []}},
  "options": [{{"layout": "duo", "hook": "...", "highlight": "...", "host_photo": "...", "guest_photo": "...", "why": "..."}}]}}
```"""


def words(hook: str) -> list[str]:
    return [w for w in re.split(r"\s+", hook.strip()) if re.search(r"\w", w)]


def hook_problem(hook: str) -> str | None:
    h = (hook or "").strip()
    if not h:
        return "The words are empty."
    if DEVA.search(h):
        return "The words must be in Roman script (English or Hinglish), not Devanagari."
    if len(words(h)) > MAX_WORDS:
        return f"{len(words(h))} words: the cover takes at most {MAX_WORDS}."
    if len(h) > 34:
        return "Too long to read on a small cover: keep it under 34 letters."
    return None


def check_plan(p: dict, st: dict) -> list[str]:
    probs = []
    if p.get("mood") not in MOODS:
        probs.append(f"mood must be one of {', '.join(MOODS)}.")
    names = {x["name"] for x in people()}
    if p.get("guest") and p["guest"] not in names:
        probs.append(f"guest \"{p['guest']}\" isn't one of the people with photos.")
    opts = p.get("options") or []
    if len(opts) != OPTIONS:
        probs.append(f"Give exactly {OPTIONS} options.")
    for i, o in enumerate(opts, 1):
        if o.get("layout") not in LAYOUTS:
            probs.append(f"Option {i}: layout must be duo, solo or quote.")
        hp = hook_problem(o.get("hook") or "")
        if hp:
            probs.append(f"Option {i} hook \"{o.get('hook')}\": {hp}")
        for role, person in (("host_photo", host()), ("guest_photo", p.get("guest"))):
            k = o.get(role)
            if k and (k not in st["photos"] or st["photos"][k]["person"] != person):
                probs.append(f"Option {i}: {role} \"{k}\" isn't a photo of {person or 'the guest'} in photos.json.")
    t = p.get("topic") or {}
    if t.get("recognisable") and not [s for s in t.get("searches") or [] if str(s).strip()]:
        probs.append("topic: give one or two searches for the recognisable topic.")
    return probs


def _plan(cid: str, work: Path) -> dict:
    c = get(cid)
    st = load()
    folder = work / "plan"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "transcript.txt").write_text(f"# Clip: {c['name']}\n" + transcript_text(c) + "\n", encoding="utf-8")
    (folder / "cover_guide.md").write_text(GUIDE.read_text(encoding="utf-8"), encoding="utf-8")
    tags = {k: {kk: v.get(kk) for kk in ("person", "expression", "angle", "gaze", "note")}
            for k, v in st["photos"].items() if v.get("usable", True) and v.get("expression")}
    (folder / "photos.json").write_text(json.dumps(tags, ensure_ascii=False, indent=1), encoding="utf-8")
    guests = [x["name"] for x in people() if not x["host"]]
    changes = ""
    if c.get("changes"):
        changes = "\nThe editor asked for these changes (follow them):\n" + "\n".join(f"- {x}" for x in c["changes"]) + "\n"
    hint = (f"The editor says the guest is {c['guest']}." if c.get("guest")
            else f"The clip's file name is \"{c['name']}\", which may name the guest.")
    text = PLAN_PROMPT.format(host=host(), guests=", ".join(guests) or "(none yet)", guest_hint=hint, moods=", ".join(MOODS),
                              n=OPTIONS, max_words=MAX_WORDS, changes=changes)
    plan = _json(_ask(folder, text))
    for _ in range(MAX_FIX_TURNS):
        probs = check_plan(plan, st)
        if not probs:
            break
        plan = _json(_ask(folder, "Your plan has these problems. Fix them and answer with the whole plan again as one JSON block:\n"
                          + "\n".join(f"- {x}" for x in probs)))
    probs = check_plan(plan, st)
    hard = [x for x in probs if "hook" in x or "layout" in x or "exactly" in x or "mood" in x]
    if hard:
        raise CoverProblem("Claude's plan still broke the cover rules: " + " ".join(hard[:3]) + " Press Make covers again.")
    if plan.get("guest") not in {x["name"] for x in people()}:
        plan["guest"] = c.get("guest") or ""
    plan["topic"] = {"recognisable": bool((plan.get("topic") or {}).get("recognisable")),
                     "about": str((plan.get("topic") or {}).get("about") or ""),
                     "searches": [str(s).strip() for s in (plan.get("topic") or {}).get("searches") or [] if str(s).strip()][:2]}
    return plan


# ------------------------------------------------------------------ backgrounds

def find_backgrounds(plan: dict, work: Path, fetch=None) -> list[dict]:
    """For each search: up to three freely licensed pictures on disk, the show's own B-roll Library first."""
    from . import reel_broll
    if not plan["topic"]["recognisable"]:
        return []
    out = []
    d = work / "backgrounds"
    d.mkdir(parents=True, exist_ok=True)
    for i, q in enumerate(plan["topic"]["searches"]):
        got = []
        cands = [x for x in reel_broll.from_library(q) if x["type"] == "image"] + reel_broll.from_commons(q, "image", fetch)
        for j, cand in enumerate(cands):
            if len(got) >= 3:
                break
            dest = d / f"{i}-{j}.jpg"
            try:
                if cand["source"] == "library":
                    Image.open(cand["file"]).convert("RGB").save(dest, quality=90)
                else:
                    raw = d / f"{i}-{j}.download"
                    reel_broll._download(cand["url"], raw)
                    try:
                        im = Image.open(raw)
                        im.thumbnail((2000, 2000))
                        im.convert("RGB").save(dest, quality=90)
                    finally:
                        raw.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001 - this picture just isn't used
                dest.unlink(missing_ok=True)
                continue
            got.append({"file": _rel(dest), "credit": cand.get("credit") or {}, "source": cand["source"]})
        out.append({"search": q, "pictures": got})
    return out


def _option_from(o: dict, n: int, bgs: list[dict], plan: dict, guest: str, st: dict) -> dict:
    mood = plan["mood"]
    hp = o.get("host_photo") if o.get("host_photo") in st["photos"] else ""
    gp = o.get("guest_photo") if o.get("guest_photo") in st["photos"] else ""
    if not hp:
        hp = (ordered_photos(host(), mood, st) or [""])[0]
    if not gp and guest:
        gp = (ordered_photos(guest, mood, st) or [""])[0]
    return {"n": n, "layout": o.get("layout") if o.get("layout") in LAYOUTS else "duo", "hook": (o.get("hook") or "").strip(),
            "highlight": (o.get("highlight") or "").strip(), "why": o.get("why") or "", "host_photo": hp, "guest_photo": gp,
            "bg": [0 if b["pictures"] else None for b in bgs], "draft": None}


# ------------------------------------------------------------------ editing an option

def _opt(c: dict, n: int) -> dict:
    o = next((o for o in c.get("options") or [] if o["n"] == n), None)
    if not o:
        raise CoverProblem("That cover isn't there any more.")
    return o


def _editable(cid: str) -> tuple[dict, dict]:
    st = load()
    c = _clip(st, cid)
    if c["status"] == "working":
        raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
    if not c.get("options"):
        raise CoverProblem("This clip has no covers yet. Press Make covers.")
    return st, c


def swap_photo(cid: str, n: int, who: str) -> dict:
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        person = host() if who == "host" else c.get("guest")
        if not person:
            raise CoverProblem("Pick who the guest is first.")
        keys = ordered_photos(person, c["plan"]["mood"], st)
        if not keys:
            raise CoverProblem(f"There are no photos of {person} yet. Add some to People Photos/{person}.")
        field = "host_photo" if who == "host" else "guest_photo"
        cur = o.get(field)
        o[field] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        save(st)
    draw_option(cid, n)
    return get(cid)


def swap_background(cid: str, n: int, which: int) -> dict:
    """Next picture for one of the topic searches; past the last one, that picture is left out."""
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        bgs = c.get("backgrounds") or []
        if not (0 <= which < len(bgs)) or not bgs[which]["pictures"]:
            raise CoverProblem("There's no other picture for that.")
        cur = o["bg"][which]
        k = len(bgs[which]["pictures"])
        o["bg"][which] = 0 if cur is None else (cur + 1 if cur + 1 < k else None)
        save(st)
    draw_option(cid, n)
    return get(cid)


def set_words(cid: str, n: int, hook: str, highlight: str | None = None) -> dict:
    p = hook_problem(hook)
    if p:
        raise CoverProblem(p)
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        o["hook"] = hook.strip()
        if highlight is not None:
            o["highlight"] = highlight.strip()
        if o["highlight"] and o["highlight"].lower() not in [w.lower() for w in words(o["hook"])]:
            o["highlight"] = ""
        save(st)
    draw_option(cid, n)
    return get(cid)


def set_layout(cid: str, n: int, layout: str) -> dict:
    if layout not in LAYOUTS:
        raise CoverProblem("That layout isn't one of duo, solo or quote.")
    with _lock:
        st, c = _editable(cid)
        _opt(c, n)["layout"] = layout
        save(st)
    draw_option(cid, n)
    return get(cid)


def set_guest(cid: str, guest: str) -> dict:
    """Who the guest in this clip is. The covers keep their words; the guest's photos change."""
    names = {x["name"] for x in people() if not x["host"]}
    if guest and guest not in names:
        raise CoverProblem("There's no photo folder for that guest.")
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        c["guest"] = guest
        if c.get("plan"):
            keys = ordered_photos(guest, c["plan"]["mood"], st) if guest else []
            for i, o in enumerate(c["options"]):
                o["guest_photo"] = keys[i % len(keys)] if keys else ""
        save(st)
    for o in get(cid).get("options") or []:
        draw_option(cid, o["n"])
    return get(cid)


def ask_for_changes(cid: str, text: str, *, background: bool = True) -> dict:
    t = (text or "").strip()
    if not t:
        raise CoverProblem("Write what should change.")
    with _lock:
        st = load()
        c = _clip(st, cid)
        c.setdefault("changes", []).append(t)
        save(st)
    return make(cid, background=background)


def pick(cid: str, n: int) -> dict:
    """The full-size cover, saved in Final Covers with the credits for its pictures."""
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
    img = render(c, o, scale=1.0, st=st)
    name = re.sub(r"[^\w\- ]+", "", c["name"]).strip() or c["id"]
    dest = final_dir() / f"{name} cover.png"
    img.save(dest, optimize=True)
    credits = [f"{(p['credit'].get('title') + ' by ') if p['credit'].get('title') else 'By '}{p['credit'].get('author') or 'unknown'}"
               f" ({p['credit'].get('license') or 'own library'}) {p['credit'].get('url') or ''}".strip()
               for p in _bg_pictures(c, o)]
    cred = final_dir() / f"{name} cover credits.txt"
    if credits:
        cred.write_text("Pictures used on this cover:\n" + "\n".join(credits) + "\n", encoding="utf-8")
    else:
        cred.unlink(missing_ok=True)
    with _lock:
        st = load()
        c = _clip(st, cid)
        c.update(final=_rel(dest), picked=n, status="picked", picked_at=now(),
                 message=f"Cover {n} is saved in Clip Covers/Final Covers as \"{dest.name}\".")
        save(st)
    return get(cid)


# ------------------------------------------------------------------ drawing

_fonts: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    key = (name, size)
    if key not in _fonts:
        f = ImageFont.truetype(str(FONTS / f"{name}.ttf"), size)
        try:
            names = [x.decode() if isinstance(x, bytes) else x for x in f.get_variation_names()]
            f.set_variation_by_name("ExtraBold" if "ExtraBold" in names else names[-1])
        except OSError:
            pass   # a font with one weight
        _fonts[key] = f
    return _fonts[key]


def _mix(a, b, t: float):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def palette(style: str, mood: str) -> dict:
    s = dict(STYLES.get(style) or STYLES["Ink"])
    accent = MOODS.get(mood, MOODS["curious"])[0]
    if s["base"] is None:
        s["base"] = _mix(accent, (8, 8, 12), 0.8)
    if s["rim"] is None:
        s["rim"] = accent
    if s["light"]:
        accent = _mix(accent, (0, 0, 0), 0.25)   # a little deeper on a light background, so it reads
    s["accent"] = accent
    return s


def _fit(img: Image.Image, w: int, h: int, focus=(0.5, 0.4)) -> Image.Image:
    r = max(w / img.width, h / img.height)
    im = img.resize((max(w, round(img.width * r)), max(h, round(img.height * r))), Image.LANCZOS)
    left = int((im.width - w) * focus[0])
    top = int((im.height - h) * focus[1])
    return im.crop((left, top, left + w, top + h))


def _bg_pictures(c: dict, o: dict) -> list[dict]:
    out = []
    for i, b in enumerate(c.get("backgrounds") or []):
        k = (o.get("bg") or [None] * 9)[i] if i < len(o.get("bg") or []) else None
        if k is not None and k < len(b["pictures"]):
            out.append(b["pictures"][k])
    return out


def _treat(im: Image.Image, pal: dict, w: int, h: int) -> Image.Image:
    """A background picture in the house look: toned towards the base colour so faces and words stay on top."""
    im = im.convert("RGB")
    grey = ImageOps.grayscale(im).convert("RGB")
    if pal["light"]:
        out = Image.blend(im, grey, pal["bg_grey"])
        return Image.blend(out, Image.new("RGB", im.size, pal["base"]), 0.45)
    if pal["highlight"] == "box":   # Signal: a duotone in the mood's colour
        toned = ImageOps.colorize(ImageOps.grayscale(im), black=(0, 0, 0), white=_mix(pal["accent"], (255, 255, 255), 0.35))
        return Image.blend(toned, Image.new("RGB", im.size, pal["base"]), pal["bg_dim"])
    out = Image.blend(im, grey, pal["bg_grey"])
    return Image.blend(out, Image.new("RGB", im.size, pal["base"]), pal["bg_dim"])


def _background(c: dict, o: dict, pal: dict, w: int, h: int) -> Image.Image:
    canvas = Image.new("RGB", (w, h), pal["base"])
    pics = [p for p in _bg_pictures(c, o)]
    layers = []
    for p in pics:
        try:
            layers.append(_treat(Image.open(root() / p["file"]), pal, w, h))
        except OSError:
            continue
    if len(layers) == 1:
        canvas = _fit(layers[0], w, h, (0.5, 0.3))
    elif len(layers) >= 2:   # two pictures: one each side, melting into each other in the middle
        a, b = _fit(layers[0], w, h, (0.5, 0.3)), _fit(layers[1], w, h, (0.5, 0.3))
        a = _fit(layers[0], int(w * 0.62), h, (0.5, 0.3))
        b = _fit(layers[1], int(w * 0.62), h, (0.5, 0.3))
        canvas.paste(a, (0, 0))
        mask = Image.linear_gradient("L").rotate(90, expand=True).transpose(Image.FLIP_LEFT_RIGHT).resize(b.size)
        canvas.paste(b, (w - b.width, 0), mask)
    else:   # no topic: a soft light in the mood's colour behind the faces
        glow = Image.new("RGB", (w, h), pal["accent"])
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).ellipse((-w * 0.2, h * 0.12, w * 1.2, h * 0.75), fill=70 if not pal["light"] else 55)
        canvas = Image.composite(glow, canvas, m.filter(ImageFilter.GaussianBlur(w * 0.18)))
    # the bottom fades into the base colour so the words always read
    fade = Image.linear_gradient("L").resize((w, h))
    fade = fade.point(lambda v: 0 if v < 120 else int(min(255, (v - 120) * 255 / 100)))
    canvas = Image.composite(Image.new("RGB", (w, h), pal["base"]), canvas, fade)
    top = Image.linear_gradient("L").rotate(180).resize((w, h)).point(lambda v: 0 if v < 215 else int((v - 215) * 4))
    return Image.composite(Image.new("RGB", (w, h), pal["base"]), canvas, top)


def seg_model() -> Path | None:
    p = models_dir() / SEG_MODEL
    return p if p.exists() and p.stat().st_size > 1_000_000 else None


def cutout(key: str, rec: dict) -> Image.Image | None:
    """The person on a transparent background: a cut-out PNG as it is, else the on-computer cut-out model (cached),
    else None (the photo is then shown in a frame)."""
    src = root() / rec["file"]
    im = ImageOps.exif_transpose(Image.open(src))
    if im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 20:
        return im.convert("RGBA")
    cache = root() / "work" / "cutouts" / f"{key}.png"
    if cache.exists():
        return Image.open(cache)
    model = seg_model()
    if not model:
        return None
    mask = _segment(im.convert("RGB"), model)
    if mask is None:
        return None
    out = im.convert("RGBA")
    out.putalpha(mask)
    cache.parent.mkdir(parents=True, exist_ok=True)
    out.save(cache)
    return out


_session: dict = {}


def _segment(im: Image.Image, model: Path) -> Image.Image | None:
    try:
        import numpy as np  # noqa: PLC0415
        import onnxruntime as ort  # noqa: PLC0415
    except ImportError:
        return None
    if str(model) not in _session:
        _session[str(model)] = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    sess = _session[str(model)]
    x = np.asarray(im.resize((320, 320), Image.LANCZOS), dtype=np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0][0, 0]
    out = (out - out.min()) / max(1e-6, float(out.max() - out.min()))
    mask = Image.fromarray((out * 255).astype("uint8"), "L").resize(im.size, Image.LANCZOS)
    return mask.point(lambda v: 0 if v < 25 else min(255, int((v - 25) * 1.2)))


def _place_person(canvas: Image.Image, key: str, st: dict, pal: dict, *, cx: float, face_top: float, face_h: float,
                  s: float, bottom: float | None = None):
    """One person, sized and placed by their face: cut out with a rim in the house look, or in a framed panel."""
    rec = st["photos"].get(key)
    if not rec:
        return
    try:
        cut = cutout(key, rec)
        photo = ImageOps.exif_transpose(Image.open(root() / rec["file"]))
    except OSError:
        return
    face = rec.get("face") or (0.35, 0.12, 0.3, 0.3)
    if cut is not None:
        box = cut.getchannel("A").getbbox()
        if not box:
            return
        r = (face_h * s) / max(1.0, face[3] * cut.height)
        im = cut.resize((max(1, round(cut.width * r)), max(1, round(cut.height * r))), Image.LANCZOS)
        fx = (face[0] + face[2] / 2) * im.width
        x, y = round(cx * s - fx), round(face_top * s - face[1] * im.height)
        a = im.getchannel("A")
        if pal["rim_px"]:
            rim = a.filter(ImageFilter.MaxFilter(1 + 2 * max(1, round(pal["rim_px"] * s / 2))))
            canvas.paste(Image.new("RGB", im.size, pal["rim"]), (x, y), rim)
        sh = a.filter(ImageFilter.GaussianBlur(max(2, 24 * s))).point(lambda v: int(v * 0.55))
        canvas.paste(Image.new("RGB", im.size, (0, 0, 0)), (x + round(10 * s), y + round(18 * s)), sh)
        canvas.paste(im.convert("RGB"), (x, y), a)
        return
    # no cut-out: a portrait panel cropped around the face
    pw = round(face_h * 2.3 * s)
    ph = round(pw * 1.3)
    fx, fy, fw, fh = (face[0] * photo.width, face[1] * photo.height, face[2] * photo.width, face[3] * photo.height)
    k = (face_h * s) / max(1.0, fh)
    im = photo.convert("RGB").resize((max(1, round(photo.width * k)), max(1, round(photo.height * k))), Image.LANCZOS)
    left = round((fx + fw / 2) * k - pw / 2)
    top = round(fy * k - (face_top - (face_top - face_h * 0.55)) * s * 0 - ph * 0.22)
    left = max(0, min(left, im.width - pw)) if im.width >= pw else 0
    top = max(0, min(top, im.height - ph)) if im.height >= ph else 0
    panel = _fit(im.crop((left, top, left + min(pw, im.width), top + min(ph, im.height))), pw, ph)
    m = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, ph - 1), round(36 * s), fill=255)
    x, y = round(cx * s - pw / 2), round(face_top * s - ph * 0.22)
    if bottom is not None:
        y = min(y, round(bottom * s) - ph)
    edge = round(max(4, pal["rim_px"] or 4) * s)
    ImageDraw.Draw(canvas).rounded_rectangle((x - edge, y - edge, x + pw + edge, y + ph + edge), round(40 * s), fill=pal["rim"])
    canvas.paste(panel, (x, y), m)


LAYOUT_SPOTS = {   # where faces go, at full size: (face centre x, face top y, face height)
    "duo": {"host": (300, 600, 250), "guest": (790, 560, 285)},
    "solo": {"guest": (540, 470, 380)},
    "quote": {"guest": (540, 430, 250)},
}


def _layout_text(draw, hook: str, fam: str, maxw: int, max_size: int, min_size: int):
    """Best one- or two-line split of the hook, at the biggest size that fits the width."""
    ws = hook.upper().split()
    splits = [[" ".join(ws)]] + [[" ".join(ws[:i]), " ".join(ws[i:])] for i in range(1, len(ws))]
    best = None
    for lines in splits:
        size = max_size
        while size > min_size:
            f = font(fam, size)
            if max(draw.textlength(l, font=f) for l in lines) <= maxw:
                break
            size -= 4
        score = size * (1.0 if len(lines) == 1 else 0.93)   # one line is easier to read, if it's nearly as big
        if not best or score > best[0]:
            best = (score, lines, size)
    return best[1], best[2]


def render(c: dict, o: dict, scale: float = DRAFT, st: dict | None = None) -> Image.Image:
    st = st or load()
    s = scale
    w, h = round(W * s), round(H * s)
    pal = palette(st["settings"]["style"], (c.get("plan") or {}).get("mood", "curious"))
    canvas = _background(c, o, pal, w, h)
    spots = LAYOUT_SPOTS[o.get("layout") if o.get("layout") in LAYOUT_SPOTS else "duo"]
    if "host" in spots and o.get("host_photo"):
        cx, ft, fh = spots["host"]
        _place_person(canvas, o["host_photo"], st, pal, cx=cx, face_top=ft, face_h=fh, s=s, bottom=1250)
    if "guest" in spots:
        g = o.get("guest_photo") or (o.get("host_photo") if not o.get("guest_photo") and o.get("layout") != "duo" else "")
        if g:
            cx, ft, fh = spots["guest"]
            if o.get("layout") == "duo" and not o.get("host_photo"):
                cx = 540
            _place_person(canvas, g, st, pal, cx=cx, face_top=ft, face_h=fh, s=s, bottom=1250)
    # words: big, in the safe band, the highlight word in the accent
    draw = ImageDraw.Draw(canvas)
    fam = pal["font"]
    quote = o.get("layout") == "quote"
    lines, size = _layout_text(draw, o.get("hook") or "", fam, round(960 * s), round((210 if quote else 170) * s), round(70 * s))
    f = font(fam, size)
    lh = round(size * 1.02)
    block_bottom = round((SAFE_BOTTOM - 70) * s)
    y = block_bottom - lh * len(lines)
    hl = (o.get("highlight") or "").upper()
    shadow = (0, 0, 0) if not pal["light"] else None
    for line in lines:
        x = (w - draw.textlength(line, font=f)) / 2
        for word in line.split(" "):
            ww = draw.textlength(word, font=f)
            is_hl = hl and re.sub(r"\W", "", word) == re.sub(r"\W", "", hl)
            colour = pal["text"]
            if is_hl and pal["highlight"] == "box":
                pad = round(size * 0.12)
                draw.rounded_rectangle((x - pad, y + round(size * 0.04), x + ww + pad, y + lh - round(size * 0.02)),
                                       round(size * 0.12), fill=pal["accent"])
                colour = (12, 12, 12)
            elif is_hl:
                colour = pal["accent"]
            if shadow and not (is_hl and pal["highlight"] == "box"):
                draw.text((x + round(5 * s), y + round(7 * s)), word, font=f, fill=shadow)
            draw.text((x, y), word, font=f, fill=colour)
            x += ww + draw.textlength(" ", font=f)
        y += lh
    # the show's mark: the same on every cover, at the top of the grid's band
    brand = (st["settings"].get("brand") or "").upper()
    if brand:
        bf = font("Inter-ExtraBold", round(34 * s))
        spaced = " ".join(brand)
        tw = draw.textlength(spaced, font=bf)
        ty = round((SAFE_TOP + 70) * s)
        bar = round(46 * s)
        draw.text(((w - tw) / 2, ty), spaced, font=bf, fill=pal["tag"])
        draw.rectangle(((w - tw) / 2 - bar - round(18 * s), ty + round(17 * s), (w - tw) / 2 - round(18 * s), ty + round(23 * s)), fill=pal["accent"])
        draw.rectangle(((w + tw) / 2 + round(18 * s), ty + round(17 * s), (w + tw) / 2 + bar + round(18 * s), ty + round(23 * s)), fill=pal["accent"])
    # accent rule under the words: the signature line on every cover
    rw = round(120 * s)
    draw.rectangle(((w - rw) / 2, block_bottom + round(26 * s), (w + rw) / 2, block_bottom + round(36 * s)), fill=pal["accent"])
    return canvas


def draw_option(cid: str, n: int) -> None:
    st = load()
    c = _clip(st, cid)
    o = _opt(c, n)
    d = root() / "work" / cid / "drafts"
    d.mkdir(parents=True, exist_ok=True)
    stamp = hashlib.sha1(json.dumps([o, st["settings"], (c.get("plan") or {}).get("mood")], sort_keys=True).encode()).hexdigest()[:8]
    dest = d / f"cover-{n}-{stamp}.jpg"
    if not dest.exists():
        render(c, o, DRAFT, st).save(dest, quality=88)
        for old in d.glob(f"cover-{n}-*.jpg"):
            if old != dest:
                old.unlink(missing_ok=True)
    with _lock:
        st = load()
        _opt(_clip(st, cid), n)["draft"] = _rel(dest)
        save(st)


def redraw_all():
    for c in load()["clips"]:
        if c["status"] in ("ready", "picked") and c.get("options"):
            for o in c["options"]:
                try:
                    draw_option(c["id"], o["n"])
                except Exception:  # noqa: BLE001 - one cover that can't be drawn doesn't stop the others
                    pass


def style_samples() -> dict:
    """One sample per house look, drawn on the newest clip's first cover, for picking the look side by side."""
    st = load()
    c = next((c for c in st["clips"] if c.get("options")), None)
    if not c:
        return {}
    out = {}
    d = root() / "work" / "style-samples"
    d.mkdir(parents=True, exist_ok=True)
    for name in STYLES:
        st2 = json.loads(json.dumps(st))
        st2["settings"]["style"] = name
        dest = d / f"{name}.jpg"
        render(c, c["options"][0], 0.34, st2).save(dest, quality=85)
        out[name] = _rel(dest)
    return out


# ------------------------------------------------------------------ the cut-out model

def install_cutouts(*, background: bool = True) -> dict:
    """Download the person cut-out model once (a free model from the rembg project, run on this computer)."""
    with _lock:
        st = load()
        if seg_model():
            st["cutouts"] = {"status": "on", "message": ""}
            save(st)
            return status()
        if st["cutouts"].get("status") == "downloading" and "cutouts" in _running:
            return status()
        st["cutouts"] = {"status": "downloading", "message": f"Downloading the cut-out model ({SEG_SIZE}), once…"}
        _running.add("cutouts")
        save(st)

    def go():
        part = models_dir() / (SEG_MODEL + ".part")
        try:
            req = urllib.request.Request(SEG_URL, headers={"User-Agent": "PodcastBrain/1.0"})
            n = 0
            with urllib.request.urlopen(req, timeout=60) as r, part.open("wb") as fh:
                while chunk := r.read(1 << 20):
                    n += len(chunk)
                    if n > SEG_BYTES * 1.2:
                        raise OSError("The download was bigger than expected, so it was stopped.")
                    fh.write(chunk)
            if n < SEG_BYTES * 0.9:
                raise OSError("The download stopped part-way.")
            part.replace(models_dir() / SEG_MODEL)
            shutil.rmtree(root() / "work" / "cutouts", ignore_errors=True)
            with _lock:
                st = load()
                st["cutouts"] = {"status": "on", "message": "Cut-outs are on."}
                save(st)
            redraw_all()
        except Exception as e:  # noqa: BLE001
            part.unlink(missing_ok=True)
            with _lock:
                st = load()
                st["cutouts"] = {"status": "failed", "message": f"The cut-out model couldn't be downloaded: {e}"}
                save(st)
        finally:
            _running.discard("cutouts")
    if background:
        threading.Thread(target=go, daemon=True).start()
    else:
        go()
    return status()


# ------------------------------------------------------------------ the page

def status() -> dict:
    busy()
    st = load()
    cut = st["cutouts"]
    if seg_model():
        cut = {"status": "on", "message": ""}
    elif cut.get("status") == "downloading" and "cutouts" not in _running:
        cut = {"status": "failed", "message": "The download stopped when the console closed. Press the button again."}
    photos = st["photos"]
    clips = []
    for c in st["clips"]:
        x = {k: v for k, v in c.items() if k != "transcript"}
        x["transcript_text"] = transcript_text(c) if c.get("transcript") else ""
        x["file_found"] = Path(c["file"]).is_file()
        for o in x.get("options") or []:
            o["host_photo_file"] = photos.get(o.get("host_photo") or "", {}).get("file")
            o["guest_photo_file"] = photos.get(o.get("guest_photo") or "", {}).get("file")
            o["word_count"] = len(words(o.get("hook") or ""))
            o["pictures"] = _bg_pictures(c, o)
        clips.append(x)
    return {"folder": str(root()), "inbox": str(inbox()), "inbox_custom": bool(st["settings"].get("inbox")),
            "photos_folder": str(photos_dir()), "final_folder": str(final_dir()), "host": host(),
            "settings": st["settings"], "styles": {k: v["about"] for k, v in STYLES.items()},
            "moods": list(MOODS), "layouts": list(LAYOUTS), "max_words": MAX_WORDS,
            "people": people(), "clips": clips, "busy": bool(busy()), "cutouts": {**cut, "size": SEG_SIZE}}
