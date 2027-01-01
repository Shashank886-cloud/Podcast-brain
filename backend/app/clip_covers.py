"""Clip covers: Instagram reel covers and YouTube thumbnails for the show's clips.

Shashank, 2026-12-15: "give the clips to the bot, its transcript and the bot understands the emotional angle of the
clip and based on it, gives a well defined thumbnail". His rules: Instagram covers only (the clip itself is never
edited); at most 6 words of text, which must make the viewer curious or need to watch; Himeesh's and the guest's
expressions match the mood ("agar baat serious hai, to expression serious rehna chahiye"); a picture of what the clip
is about goes behind them only when it is something recognisable (his example: Putin and a mushroom cloud behind a
serious host and guest, "World War 3?"); one theme across the clips page, so a reel on Discover reads as Himeesh's.

How it works (one job at a time, like compilations):
1. Clips are dropped in `Clip Covers/Clips Inbox/` (or a folder set on the page, e.g. a synced Google Drive folder).
   Check for new clips lists them.
2. Make covers: the clip is transcribed on this computer (the existing Whisper worker, fast model); Claude looks at
   every new photo in `People Photos/<Name>/` once and tags its expression and angle; then Claude reads the clip's
   transcript, the photo tags and the cover guide and plans three covers (mood, the line behind it, layout, a hook of
   at most 6 words, which photo of each person). The console checks the plan and sends problems back once.
3. The picture at the top, behind the people (his references, 2026-12-15): a generic scene made by AI when an AI
   picture tool is switched on ("for generic scenes you have full creative AI liberty"), else a stock picture; famous
   real people the clip is about only from the show's own folders ("for real people you'll pull from the folders"),
   with a freely licensed Commons photo standing in, marked, until the show adds one. Never an AI-made real person.
4. Three drafts are drawn in the house style. The editor changes photos, pictures or words, then picks one: the cover is
   saved in 4K in `Clip Covers/Final Covers/` (Instagram 2160x3840, YouTube 3840x2160).

The YouTube thumbnail follows the designer's master prompt (2026-12-22, word for word in clip_covers_master_prompt.md,
which Claude reads with every plan and every change): clip_covers_youtube.py draws it, clip_covers_story.py finds the two
pictures at the bottom that tell the story, and clip_covers_edits.py changes only what the editor asks for.

Nothing here writes to an episode. Everything lives in `Podcast Brain/Clip Covers/`.
"""
from __future__ import annotations

import concurrent.futures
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
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import config
from . import stopping
from .engine import settings as cfg

IST = ZoneInfo("Asia/Kolkata")
FOLDER = "Clip Covers"
W, H = 1080, 1920                  # Instagram reel cover
SAFE_TOP, SAFE_BOTTOM = 240, 1680  # the profile grid shows only the middle 3:4 (1080x1440)
DRAFT = 0.5                        # reel drafts are drawn at half size
DRAFTS = {"instagram": DRAFT, "youtube": 1.0}   # a YouTube draft at full size is quick, and sharp on the page
MAX_WORDS = 6                      # Shashank, 2026-12-29: "in thumbnail texts remove the 4-5 words limit, raise it to 6". A name in quote marks counts as one
MAX_LETTERS = 44
OPTIONS = 3
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
PHOTO = (".jpg", ".jpeg", ".png", ".webp")
FONTS = Path(__file__).parent / "fonts"
GUIDE = Path(__file__).with_name("clip_covers_guide.md")
MASTER = Path(__file__).with_name("clip_covers_master_prompt.md")   # the designer's rules for YouTube thumbnails
TEXTS = Path(__file__).with_name("clip_covers_text_prompt.md")      # Shashank's rules for the words, the same for every cover
DEVA = re.compile(r"[ऀ-ॿ]")
MAX_FIX_TURNS = 1
TAG_BATCH = 30
STILLS = "From clips"      # in each person's folder: the stills the bot took itself (clip_covers_stills.py)
UNKNOWN = "Guest of "      # a guest whose name isn't known yet is filed as "Guest of <clip>" until someone types it
SEG_MODEL = "u2net_human_seg.onnx"
SEG_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
SEG_BYTES = 175_997_641
SEG_SHA256 = "01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"
SEG_SIZE = "about 176 MB"

MOODS = {   # mood -> accent colour, and the photo expressions that fit it, best first
    "serious": ((229, 56, 59), ("serious", "intense", "thoughtful", "neutral", "sad")),
    "shocking": ((255, 214, 10), ("shocked", "surprised", "intense", "serious")),
    "controversial": ((255, 84, 0), ("intense", "serious", "confident", "surprised")),
    "emotional": ((78, 168, 222), ("sad", "thoughtful", "serious", "intense")),
    "inspiring": ((255, 159, 28), ("confident", "smiling", "thoughtful", "neutral")),
    "funny": ((128, 237, 153), ("laughing", "smiling", "surprised")),
    "curious": ((0, 209, 255), ("thoughtful", "surprised", "confident", "neutral")),
}
EXPRESSIONS = ("serious", "intense", "thoughtful", "sad", "neutral", "confident", "smiling", "laughing", "surprised", "shocked")
LAYOUTS = ("duo", "solo", "scene")

# The house look, "Blueprint" (Shashank, 2026-12-15): premium and classy branding for Himeesh Madaan, taken from his
# book The Manifestation Blueprint: deep black, the book's yellow, clean tall capitals (Oswald, open licence) and a clean
# background. Himeesh's name sits at the top like the book's author line, and every cover has the book's yellow band,
# here carrying "FT. <guest>". Topic pictures are turned black-and-white so the only colours are the brand's.
STYLES = {
    "Blueprint": {"base": (10, 10, 11), "text": (246, 244, 240), "band": (240, 192, 47), "band_text": (10, 10, 11),
                  "name": (240, 192, 47), "glow": (70, 58, 30), "desat": 1.0, "tint": 0.0, "dim": 0.45, "rim": False,
                  "about": "Black, the yellow of Himeesh's book, clean tall capitals and the yellow band on every cover."},
}
# The payoff line's colour says what the clip is about (Shashank, 2026-12-15: "red when it comes to love/relationships,
# green for money ... blue for anything that talks about mindset"; deeper, classy shades, and the book's yellow for
# everything else). The name and the band never change, so the grid stays one show.
PILLARS = {
    "relationships": {"colour": (206, 58, 74), "label": "Relationships", "about": "love, relationships, family, human connection"},
    "money": {"colour": (30, 170, 112), "label": "Money", "about": "money mindset, entrepreneurship, business, finance"},
    "mindset": {"colour": (64, 122, 222), "label": "Mindset", "about": "mindset, psychology, the brain, thought processes"},
    "other": {"colour": (240, 192, 47), "label": "Everything else", "about": "anything else: news, health, career stories, spirituality"},
}
BRAND = "HIMEESH MADAAN"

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
    from . import clip_covers_templates
    p = _state_path()
    st = {} if p.exists() else {"drawn": DRAW_VERSION}
    if p.exists():
        try:
            st = json.loads(_when_free(lambda: p.read_text(encoding="utf-8")))
        except ValueError:
            st = {}
    st.setdefault("settings", {})
    st["settings"].setdefault("inbox", "")
    if st["settings"].get("makes") not in MAKES:
        st["settings"]["makes"] = "both"
    st["settings"]["style"] = "Blueprint"
    if st["settings"].get("typeface") not in TYPEFACES:
        st["settings"]["typeface"] = DEFAULT_TYPEFACE
    if st["settings"].get("template") not in clip_covers_templates.TEMPLATES:
        st["settings"]["template"] = clip_covers_templates.DEFAULT
    if st["settings"].get("brand") in (None, host().upper()):   # the earlier default was the first name alone
        st["settings"]["brand"] = BRAND
    st.setdefault("clips", [])
    for c in st["clips"]:                # listed before their names were tidied (tidy_name)
        if c.get("name") != tidy_name(c.get("name")):
            c["name"] = tidy_name(c.get("name"))
        if (c.get("guest") or "").startswith(UNKNOWN) and c["guest"] != c["guest"].rstrip(" ."):
            c["guest"] = c["guest"].rstrip(" .")
    st.setdefault("photos", {})
    st.setdefault("cutouts", {"status": "off", "message": ""})
    st.setdefault("pace", {})          # how long each step takes on this computer (clip_covers_progress.py)
    return st


def _when_free(go):
    """Windows refuses to replace a file while the page is reading it, and the other way round: a moment later it works."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return go()
        except PermissionError:
            time.sleep(wait)
    return go()


def save(st: dict):
    with _lock:
        tmp = _state_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        _when_free(lambda: tmp.replace(_state_path()))


def tidy_name(name) -> str:
    """A clip's name without spaces around it. "clip 7 .mp4" gave a guest's folder ending in a space, which Windows can't make, so no
    photo of Sharry Mann was saved and his covers showed Himeesh alone (2026-12-28)."""
    return " ".join(str(name or "").split()) or "clip"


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

def set_settings(*, inbox_path: str | None = None, style: str | None = None, brand: str | None = None,
                 typeface: str | None = None, makes: str | None = None, template: str | None = None) -> dict:
    from . import clip_covers_templates as templates
    with _lock:
        st = load()
        s = st["settings"]
        if template is not None:
            s["template"] = templates.known(template)    # for every clip without a template of its own
        if makes is not None:
            if makes not in MAKES:
                raise CoverProblem("Choose Reel cover, YouTube thumbnail or Both.")
            s["makes"] = makes                       # for clips added from now on, and those nobody started or set apart yet
            for c in st["clips"]:
                if c["status"] in ("new", "failed") and not c.get("makes_own") and not c.get("options") and not c.get("texts"):
                    c["makes"] = makes
        if inbox_path is not None:
            v = inbox_path.strip()
            if v and not Path(v).expanduser().is_dir():
                raise CoverProblem("That folder doesn't exist on this computer. Copy its full path from Finder.")
            s["inbox"] = str(Path(v).expanduser()) if v else ""
        if style is not None:
            if style not in STYLES:
                raise CoverProblem("That look isn't available.")
            s["style"] = style
        if typeface is not None:
            if typeface not in TYPEFACES:
                raise CoverProblem("That font isn't one of the choices.")
            s["typeface"] = typeface
        if brand is not None:
            b = brand.strip()
            if len(b) > 24:
                raise CoverProblem("Keep the name on the cover to 24 letters or fewer.")
            s["brand"] = b
        save(st)
    if style is not None or brand is not None or typeface is not None:
        redraw_all()
    return status()


# ------------------------------------------------------------------ clips

def next_number(st: dict) -> int:
    """A number no clip has had, also none that has left the page: its folder still holds the pictures of its earlier covers."""
    had = [int(m[1]) for d in (root() / "work").glob("clip-*") if (m := re.fullmatch(r"clip-(\d+)", d.name))]
    return 1 + max([0, *had, *(c["number"] for c in st["clips"])])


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
            n = next_number(st)
            st["clips"].insert(0, {"id": f"clip-{n}", "number": n, "name": tidy_name(p.stem), "file": str(p.resolve()), "sha": sha,
                                   "added_at": now(), "status": "new", "message": "Waiting for you to press Write texts.",
                                   "transcript": None, "guest": "", "plan": None, "options": [], "backdrop": None,
                                   "changes": [], "makes": st["settings"]["makes"]})
            known.add(sha)
            added += 1
        save(st)
    return {"added": added, **status()}


def remove(cid: str) -> dict:
    """Take a clip off the page. Its covers are kept (clip_covers_earlier.py) and its files stay where they are."""
    from . import clip_covers_earlier as earlier
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        earlier.keep(cid)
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
                if c.get("editing"):       # a change to covers that exist: they are still there
                    c["status"], c["editing"] = c["editing"]["status"], None
                    c["message"] = "The last change stopped before it finished. Ask for it again."
                else:
                    c["status"], c["message"] = "failed", "It stopped before it finished. Press Make covers again."
                changed = True
        if changed:
            save(st)
        return next((c for c in st["clips"] if c["status"] == "working"), None)


def recover():
    """At start-up: a job this console was doing when it closed stopped with it."""
    if _state_path().exists():
        busy()
        threading.Thread(target=_refresh_drafts, daemon=True).start()


def _plain_error(e: Exception) -> str:
    if isinstance(e, CoverProblem):
        return str(e)
    with (root() / "errors.log").open("a", encoding="utf-8") as f:
        f.write(f"\n{now()}\n{traceback.format_exc()}")
    return f"Something went wrong ({type(e).__name__}). The details are in Clip Covers/errors.log."


def make(cid: str, *, background: bool = True) -> dict:
    """Three covers in one go, without the menu of texts: transcribe (if needed), tag new photos, plan them and draw them."""
    from . import clip_covers_templates as templates
    with _lock:
        if busy():
            raise CoverProblem("Claude is already making covers. Wait for it to finish.")
        st = load()
        c = _clip(st, cid)
        if not Path(c["file"]).is_file():
            raise CoverProblem("The clip's file isn't in the folder any more.")
        _running.add(cid)
        c.update(status="working", started_at=now(), message="Starting…", want="covers", final=None, template=templates.for_clip(c, st))   # as chosen now
        save(st)
    _start([cid], background)
    return get(cid)


def make_all_new(*, background: bool = True) -> dict:
    todo = [c["id"] for c in reversed(load()["clips"]) if c["status"] == "new" and Path(c["file"]).is_file()]
    if not todo:
        raise CoverProblem("There are no new clips. Drop clips in the folder and press Check for new clips.")
    return make_these(todo, background=background)


def make_these(todo: list[str], *, background: bool = True, want: str | None = None) -> dict:
    """Make covers for these clips, one after the other, or write their texts. want: "covers" or "texts"; without it, what each was asked for."""
    from . import clip_covers_templates as templates
    with _lock:
        if busy():
            raise CoverProblem("Claude is already making covers. Wait for it to finish.")
        st = load()
        for c in st["clips"]:
            if c["id"] in todo:
                c.update(template=templates.for_clip(c, st), status="working" if c["id"] == todo[0] else "new",
                         message="Starting…" if c["id"] == todo[0] else "Waiting for the clips before it.",
                         want=want or c.get("want") or "covers")
        _running.update(todo)
        save(st)
    _start(todo, background)
    return status()


def _start(ids: list[str], background: bool, job=None):
    """Run a job (what each clip was asked for, unless another is given) for these clips, one after the other."""
    from . import clip_covers_learning as learning
    from . import clip_covers_progress as progress
    from . import clip_covers_texts as texts

    def go():
        stopping.listen()
        stopped = False
        for i, cid in enumerate(ids):
            try:
                _update(cid, status="working", message="Starting…")
                stopping.check()
                (job or (texts._write if get(cid).get("want") == "texts" else _make))(cid)
                progress.end(cid, finished=True)
            except stopping.Stopped:
                _as_before(cid)
            except Exception as e:  # noqa: BLE001 - a job never dies without saying why
                was = get(cid).get("editing")
                if was:                        # a change to finished covers: they stay as they were
                    _update(cid, status=was["status"], editing=None, message="That wasn't finished. " + _plain_error(e))
                else:
                    _update(cid, status="failed", message=_plain_error(e))
            finally:
                progress.end(cid)
                with _lock:
                    stopped = stopping.asked()
                    _running.difference_update(ids[i:] if stopped else [cid])
                    stopping.clear()
            if stopped:                        # the clips after it don't start either
                for later in ids[i + 1:]:
                    _update(later, message="Stopped before it started. Press Write texts when you want it.")
                break
        stopping.listen(False)
        if not stopped:
            learning.maybe()
    if background:
        t = threading.Thread(target=go, daemon=True)
        _job["thread"] = t
        t.start()
    else:
        go()


def stop() -> dict:
    """Stop what is running, and the clips waiting for it. It takes a few seconds: the page says so until it has."""
    with _lock:
        if not busy():
            raise CoverProblem("Nothing is running any more.")
        stopping.ask()
    return status()


def _as_before(cid: str) -> None:
    """The editor stopped the job: everything it had before is still there."""
    c = get(cid)
    was = c.get("editing") or {"status": "ready" if c.get("options") else "choosing" if c.get("texts") else "new"}
    _update(cid, status=was["status"], editing=None, final=None,
            message="Stopped. " + ("Everything is as it was before." if c.get("options") or c.get("texts") else "Press Write texts to start again."))


def _step(cid: str, name: str, message: str) -> None:
    """A job's next step: what the page says it is doing, and the time left."""
    from . import clip_covers_progress as progress
    stopping.check()
    progress.step(cid, name)
    _update(cid, message=message)


def seconds_of(video: Path) -> float:
    """How long a clip is, or 0 when it can't be read."""
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                    capture_output=True, text=True).stdout.strip())
    except (OSError, ValueError):
        return 0.0


def to_prepare(c: dict) -> list[str]:
    """The steps a clip still needs before anything can be planned for it."""
    return (["words"] if must_listen(c) else []) + ([] if c.get("stills") else ["stills", "look"])


def must_listen(c: dict) -> bool:
    """Whether a clip still has to be written down, or once more: what was written before 2026-12-28 can lack whole passages, and
    shows it by a line that breaks off in the middle of a letter or lasts a whole half minute."""
    said = c.get("transcript")
    return not said or not c.get("heard_in_pieces") and any("\ufffd" in t["text"] or t["end"] - t["start"] >= 28 for t in said)


def _prepare(cid: str, work: Path) -> str | None:
    """What every job needs first: what is said in the clip, and tagged photos of both. Returns a sentence for the editor when something
    is missing (often nothing), or None when the page has to ask who the host is: the job goes on after the answer."""
    from . import clip_covers_progress as progress
    from . import clip_covers_stills
    c = get(cid)
    if must_listen(c):
        _step(cid, "words", WRITING_DOWN)
        _update(cid, transcript=transcribe(Path(c["file"]), work, lambda x: _heard(cid, x)), heard_in_pieces=True)
    if not c.get("stills"):
        _step(cid, "stills", f"Taking stills of {host()} and the guest from the clip…")
    try:
        unseen = clip_covers_stills.take(cid, work)
    except clip_covers_stills.AskWho as e:
        progress.end(cid)
        _update(cid, status="asking", editing=None, faces=[f["file"] for f in e.faces],
                message=f"Which one is {host()}? Click once: the face is remembered from then on, and the work goes on.")
        return None
    except Exception as e:  # noqa: BLE001 - covers can still be made with the photos that are there
        _plain_error(e)
        if not load()["photos"]:
            raise CoverProblem("No stills could be taken from this clip. Add photos to People Photos and try again.")
        unseen = " No stills could be taken from this clip, so only the photos that were already there are used."
    _step(cid, "look", f"Claude is looking at the photos of {host()} and the guest…")
    tag_photos(work)
    return unseen


def _make(cid: str):
    from . import clip_covers_earlier as earlier
    from . import clip_covers_names as names
    from . import clip_covers_progress as progress
    from . import clip_covers_stills
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    from . import clip_covers_viewer as viewer
    c = get(cid)
    work = root() / "work" / cid
    work.mkdir(parents=True, exist_ok=True)
    template = templates.for_clip(c)
    looks = "instagram" in formats_of(c) or templates.PICTURES[template]          # beside a quote there is no picture to find
    progress.begin(cid, to_prepare(c) + ["plan", "moments", *(["pictures"] if looks else []), "draw", *(["viewer"] if "youtube" in formats_of(c) else [])],
                   (c.get("makes") or "both") + ("" if template == "prints" else f"-{template}"), seconds_of(Path(c["file"])))
    unseen = _prepare(cid, work)
    if unseen is None:
        return
    c = get(cid)
    _step(cid, "plan", "Claude is working out what the clip is really about and planning the covers…")
    plan = _plan(cid, work)
    count = len(plan["options"])
    _step(cid, "moments", "Looking for the right faces in the moments the covers are about…")
    with concurrent.futures.ThreadPoolExecutor(1, **stopping.helpers()) as pool:         # the pictures take longest: they are looked for meanwhile
        pictures = pool.submit(_find_pictures, cid, plan, work, plan.get("guest") or c.get("guest") or "", quiet=True)
        try:
            # the mockups the editor chose from have the faces of these moments already
            if not c.get("final") and clip_covers_stills.at_moments(cid, work, [o.get("moment") for o in plan["options"]]):
                tag_photos(work)
        except Exception as e:  # noqa: BLE001 - the photos that are there will do
            _plain_error(e)
        if looks:
            _step(cid, "pictures", "Finding the two pictures that tell the story…" if any(o["template"] == "prints" for o in plan["options"])
                  else "Finding a strong picture for each cover…")
        bd = pictures.result()
    guest = plan.get("guest") or c.get("guest") or ""
    none = [str(n) for n, o in enumerate(plan["options"], 1) if template == "quote" and not o.get("own_words") and not o.get("quote")]
    if none:
        unseen += (f" No line of the guest's was short and strong enough for a quote on cover {_and(none)}, so a headline stands there. "
                   "Type a quote with Edit words.")
    _step(cid, "draw", "Drawing the covers…")
    with _lock:
        earlier.keep(cid)                              # the covers these replace can be loaded back
        st = load()
        c = _clip(st, cid)
        c["plan"], c["backdrop"], c["guest"] = plan, bd, guest
        c["pillar"] = plan["pillar"]
        used = {"host": set(), "guest": set()}
        c["options"] = [_option_from(o, i + 1, bd, plan, c, st, used) for i, o in enumerate(plan["options"])]
        save(st)
    for o in get(cid)["options"]:
        draw_option(cid, o["n"])
    try:
        _fit_phones(cid, work)
        _fit_photos(cid)
        if "youtube" in formats_of(get(cid)):
            _step(cid, "viewer", "A stranger is looking at the thumbnails: can they tell what the clip is about?")
            unseen += viewer.check(cid, work)
    except stopping.Stopped:                           # they are drawn, so they stay
        unseen += " You stopped the last check, so look them over yourself."
    clip_covers_story.clear_old(get(cid))
    _update(cid, status="ready", editing=None, final=None, choosing=False, directed=None, finished_at=now(),
            message=f"{COUNTED.get(count, count)} cover{' is' if count == 1 else 's are'} ready. The mood: {plan['mood']}; the topic: {PILLARS[plan['pillar']]['label'].lower()}. "
                    f"Swap anything, then pick one.{names.reminder(plan.get('checked_names') or [])}{unseen}{_missing(get(cid))}")


COUNTED = {1: "One", 2: "Two", 3: "Three"}


def _find_pictures(cid: str, plan: dict, work: Path, guest: str, have: dict | None = None, each: list[str] | None = None, quiet: bool = False) -> dict:
    """The pictures each format needs: the one behind the people on the reel cover, and what the template of each cover (the planned one, unless
    others are given) shows on the YouTube thumbnail. have: what was found before, when a clip now needs the other format too. quiet: another step is
    on the page while this runs."""
    from . import clip_covers_progress as progress
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    say = (lambda *a, **k: None) if quiet else _update
    if not quiet:
        progress.step(cid, "pictures")
    bd = {"scene": [], "famous": [], "support": [], **(have or {})}
    looked = set(bd.get("looked") or [])
    formats = formats_of(get(cid))
    if "instagram" in formats and "instagram" not in looked:
        if plan["backdrop"]["scene"] or plan["backdrop"]["famous"]:
            say(cid, message="Making the picture behind the people on the reel cover…")
        bd.update(find_backdrop(plan, work))
    if "youtube" in formats and "youtube" not in looked:
        other = templates.for_clip(get(cid))
        sides = [templates.PICTURES[t] for t in each or [o.get("template") or other for o in plan["options"]]]
        if any(sides):
            say(cid, message="Finding the two pictures that tell the story…" if ("left", "right") in sides else "Finding a strong picture to put behind them…")
        bd["notes"] = []
        bd["support"] = clip_covers_story.find(plan, work / "backdrop", guest, notes=bd["notes"], sides=sides)
    bd["looked"] = sorted(looked | set(formats))
    return bd


def _missing(c: dict) -> str:
    """What the editor can add for a better result, in plain words."""
    from . import clip_covers_templates as templates
    out = ""
    if (c.get("guest") or "").startswith(UNKNOWN):
        out += " The guest's name wasn't in the clip: type it under Guest and it goes on the covers."
    bd = c.get("backdrop") or {}
    if "instagram" in formats_of(c):
        who = [f["name"] for f in bd.get("famous") or [] if not any(p["source"] == "folder" for p in f["pictures"])]
        if who:
            out += (f" Add your own photo of {', '.join(who)} to People Photos (a folder named after them): a freely "
                    "licensed stand-in is used until then.")
        if "instagram" in (bd.get("looked") or []) and not bd.get("scene") and ((c.get("plan") or {}).get("backdrop") or {}).get("scene"):
            out += " No good picture could be made for the reel covers, so they are plain black at the top."
    if "youtube" in formats_of(c):
        gone = {o["n"]: ["behind them" if side == "full" else side for side in templates.PICTURES[templates.of(o)]
                         if (o.get("wanted") or {}).get(side) and not o.get(side)] for o in c["options"]}
        if any(gone.values()):
            where = ", ".join(f"cover {n} ({' and '.join(sides)})" for n, sides in gone.items() if sides)
            out += f" No good picture was found for {where}: put in your own with Use my own."
            out += "".join(" " + x for x in bd.get("notes") or [])
        out += _without_flow(c)
    return out


def _without_flow(c: dict) -> str:
    """Which covers have to do without a picture from Google Flow because it failed. Shashank only noticed by looking (2026-12-29)."""
    from . import clip_covers_templates as templates
    from . import tools
    bad = tools.flow_trouble()
    if not bad or bad["when"] < str(c.get("started_at") or "") and tools.ready("ai_image"):
        return ""
    lost = [str(o["n"]) for o in c["options"] if any(((o.get("wanted") or {}).get(side) or {}).get("show") and not o["wanted"][side].get("who") and (o.get(side) or {}).get("source") not in ("ai", "own")
                                                     for side in templates.PICTURES[templates.of(o)])]
    return f" Google Flow didn't make the pictures for cover {_and(lost)}: {bad['text']}" if lost else ""


# ------------------------------------------------------------------ transcribing

WRITING_DOWN = "Writing down what is said in the clip…"


def _heard(cid: str, x: dict) -> None:
    """One progress line of the transcriber: how far into the clip it is, or that it is still getting ready."""
    from . import clip_covers_progress as progress
    if x.get("stage") == "download":
        progress.hold(cid)
        _update(cid, message="Downloading the speech model (about 1.6 GB, only the first time)…")
    elif x.get("stage") == "listen":
        if not x.get("done"):
            _update(cid, message=WRITING_DOWN)
        progress.heard(cid, x.get("done") or 0, x.get("total") or 0)


_hearing = threading.Lock()              # one transcriber at a time: two would fill the graphics card


def transcribe(video: Path, work: Path, heard=None, *, words: bool = False) -> list[dict]:
    """What is said in a clip, with times. heard gets each progress line of the transcriber as it comes. It listens in short pieces and without
    the example sentence episodes get: both made it skip fast talk, and with it the best stories of a clip (transcribe_worker.pieces).
    words: each line also has its words with their own times, and each piece is heard in the language spoken in it (the Reels Cutter cuts at them and makes captions of them)."""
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
           "--model", tr.MODELS["fast"][eng], "--language", "auto" if words else "hi", "--prompt", "", "--pieces", "12", *(["--words"] if words else [])]
    while not _hearing.acquire(timeout=1):
        stopping.check()
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        with stopping.running(p):
            return _transcribed(p, out, heard)
    finally:
        _hearing.release()


def _transcribed(p: subprocess.Popen, out: Path, heard) -> list[dict]:
    errors: list[str] = []
    reads = threading.Thread(target=lambda: errors.append(p.stderr.read()), daemon=True)
    reads.start()
    stuck = threading.Timer(3 * 3600, p.kill)
    stuck.daemon = True
    stuck.start()
    why = ""
    try:
        for line in p.stdout:
            try:
                x = json.loads(line)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("stage") == "error":
                why = x.get("message") or ""
            elif isinstance(x, dict) and heard:
                heard(x)
        p.wait()
    finally:
        stuck.cancel()
        if p.poll() is None:
            p.kill()
    reads.join(10)
    stopping.check()
    if p.returncode != 0 or not out.exists():
        raise CoverProblem("The clip couldn't be transcribed. " + (why or "".join(errors)[-300:]))
    segs = json.loads(out.read_text(encoding="utf-8")).get("segments") or []
    return [{"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": (s.get("text") or "").strip(),
             **({"words": [{"start": round(float(w["start"]), 2), "end": round(float(w["end"]), 2), "word": w["word"].strip()} for w in s["words"] if w["word"].strip()]} if s.get("words") else {})}
            for s in segs if (s.get("text") or "").strip()]


def _clock(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def transcript_text(c: dict) -> str:
    return "\n".join(f"[{_clock(t['start'])}-{_clock(t['end'])}] {t['text']}" for t in c.get("transcript") or [])


# ------------------------------------------------------------------ photos

def _photos_in(d: Path) -> list[Path]:
    """The photos in a person's folder: the ones someone put there, then the stills the bot took from clips."""
    return [p for sub in (d, d / STILLS) if sub.is_dir() for p in sorted(sub.iterdir())
            if p.suffix.lower() in PHOTO and not p.name.startswith(".") and p.is_file()]


def fits_clip(v: dict, c: dict) -> bool:
    """Whether a photo may be used on this clip's covers. A photo someone added goes anywhere; a still only with clips of the
    same guest, so the clothes and the studio on both sides always match."""
    s = v.get("still")
    return not s or s.get("clip") == c.get("sha") or bool(c.get("guest")) and s.get("guest") == c["guest"]


def clean_name(name: str) -> str:
    """A person's name that can be a folder's name too."""
    n = " ".join(re.sub(r'[/\\:*?"<>|\x00-\x1f]+', " ", name or "").split()).strip(". ")[:60].strip()
    if not re.search(r"\w", n):
        raise CoverProblem("Type the guest's name.")
    return n


def shown_guest(c: dict) -> str:
    """The guest's name as it goes on a cover: nothing while it isn't known."""
    g = (c.get("guest") or "").strip()
    return "" if g.startswith(UNKNOWN) else g


def people() -> list[dict]:
    """Each person's folder in People Photos: how many photos someone added, how many stills the bot took, and how many of
    them Claude has looked at."""
    st = load()
    out = []
    for d in sorted(photos_dir().iterdir(), key=lambda d: (d.name != host(), d.name.lower())):
        if not d.is_dir() or d.name.startswith("."):
            continue
        files = _photos_in(d)
        stills = sum(1 for p in files if p.parent != d)
        tagged = sum(1 for k, v in st["photos"].items() if v.get("person") == d.name and v.get("expression"))
        out.append({"name": d.name, "photos": len(files) - stills, "stills": stills, "tagged": min(tagged, len(files)),
                    "host": d.name == host(), "unknown": d.name.startswith(UNKNOWN)})
    return out


def scan_photos() -> dict:
    """Every photo in People Photos, by fingerprint. Photos removed from the folders are dropped from the list."""
    with _lock:
        st = load()
        seen = {}
        for d in photos_dir().iterdir():
            if not d.is_dir() or d.name.startswith("."):
                continue
            for p in _photos_in(d):
                try:
                    key = _fingerprint(p)
                except OSError:
                    continue
                if key in seen and p.parent != d:     # someone put that same still in the folder themselves: theirs counts
                    continue
                rec = st["photos"].get(key) or {}
                rec.update(person=d.name, file=_rel(p))
                if p.parent == d:
                    rec.pop("still", None)       # moved out of "From clips": now it's a photo someone chose
                else:
                    rec.setdefault("still", {"clip": "", "guest": d.name if d.name != host() else ""})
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


FACE_MODEL = Path(__file__).parent / "models" / "face_detection_yunet_2023mar.onnx"   # OpenCV's YuNet, MIT licence
FACE_VERSION = 4   # bump when the face measure changes, so stored faces are measured again
SMALL_FACE = 360   # px: a face shorter than this is enlarged about 2.5 times on a 4K thumbnail and looks soft


def face_box(img: Image.Image) -> tuple[float, float, float, float] | None:
    """The largest face in a photo, as shares of the photo: x, y, w, h. Measured from the eyes and the mouth (OpenCV's
    YuNet finds them), so two faces with the same box height really are the same size on the cover, whichever way the
    head turns and however much hair is around it (Shashank: "kabhi koi bada chhota nahi hona chahiye"). The box runs
    from the forehead to the chin: 2.8 times the eyes-to-mouth distance. Falls back to OpenCV's older face finder."""
    got = _face_landmarks(img)
    if got:
        return got
    return _face_box_haar(img)


def _find_face(img: Image.Image):
    """(YuNet's row for the largest face, the size it was found at), or None."""
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except ImportError:
        return None
    if not FACE_MODEL.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return None
    g = img.convert("RGB")
    g.thumbnail((960, 960))
    a = np.array(g)[:, :, ::-1].copy()
    det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (g.width, g.height), 0.75, 0.3, 50)
    _, faces = det.detect(a)
    if faces is None or len(faces) == 0:
        return None
    return max(faces, key=lambda r: r[2] * r[3]), g.size


def _face_landmarks(img: Image.Image):
    got = _find_face(img)
    if not got:
        return None
    f, (gw, gh) = got
    eyes = ((f[4] + f[6]) / 2, (f[5] + f[7]) / 2)
    mouth = ((f[10] + f[12]) / 2, (f[11] + f[13]) / 2)
    d = max(1.0, float(((mouth[0] - eyes[0]) ** 2 + (mouth[1] - eyes[1]) ** 2) ** 0.5))
    h, wd = 2.8 * d, 2.2 * d
    cx = (eyes[0] + mouth[0]) / 2
    top = eyes[1] - 1.0 * d
    return (float((cx - wd / 2) / gw), float(top / gh), float(wd / gw), float(h / gh))


TURNED = 0.18      # how far the nose sits off the middle of the eyes (1: as far as the eyes are apart) when someone looks to one side


def head_turn(f) -> float:
    """Which way a found face points, + is to the right of the picture: how far the nose is from the middle between the eyes."""
    return (float(f[8]) - float(f[4] + f[6]) / 2) / (abs(float(f[6] - f[4])) or 1.0)


def facing_of(img: Image.Image) -> str:
    """Which side of the picture a face points to. Only for a photo the editor has just put in; Claude's own look at the photo
    replaces it at the next Make covers."""
    got = _find_face(img)
    off = head_turn(got[0]) if got else 0.0
    return "picture-right" if off > TURNED else "picture-left" if off < -TURNED else "straight"


def looks_over(v: dict) -> bool:
    """Whether someone in a photo looks to one side, as if at the person beside them: the head turned, the eyes level. Shashank,
    2026-12-24: "it should be a rule of thumb ... it should look like they are looking at each other in the thumbnails"."""
    t = v.get("turn")
    turned = abs(t) >= TURNED if t is not None else v.get("facing") in ("picture-left", "picture-right")
    return turned and v.get("gaze") not in ("camera", "up", "down")


def measure(rec: dict) -> None:
    """Where the face is in a photo, how many pixels tall it is, whether the photo cuts the head off, and which way it turns."""
    rec["face"], rec["face_px"], rec["head_cut"], rec["turn"], rec["face_v"] = None, 0, False, None, FACE_VERSION
    try:
        im = ImageOps.exif_transpose(Image.open(root() / rec["file"]))
        f, seen = face_box(im), _find_face(im)
    except OSError:
        return
    if seen:
        rec["turn"] = round(head_turn(seen[0]), 2)
    if f:
        rec["face"], rec["face_px"], rec["head_cut"] = f, round(f[3] * im.height), bool(f[1] - 0.45 * f[3] < 0)


def _face_box_haar(img: Image.Image):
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
    return (float(x / g.width), float(y / g.height), float(w / g.width), float(h / g.height))


FACING = ("picture-left", "picture-right", "straight")


def tag_photos(work: Path) -> int:
    """Claude looks at each photo it hasn't seen and records the expression, angle and gaze."""
    photos = scan_photos()
    todo = {k: v for k, v in photos.items() if not v.get("expression") or v.get("facing") not in FACING or "talking" not in v}
    for k, v in photos.items():
        if "face" not in v or v.get("face_v") != FACE_VERSION:
            measure(v)
    with _lock:
        st = load()
        for k, v in photos.items():
            if k in st["photos"]:
                st["photos"][k].update({f: v.get(f) for f in ("face", "face_px", "head_cut", "turn", "face_v")})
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
                                       facing=str(t.get("facing") or "").lower() if str(t.get("facing") or "").lower() in FACING else "straight",
                                       talking=t.get("talking") is True,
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
- facing: which side OF THE PICTURE the person's nose and eyes point to, as you look at the picture (not the person's
  own left or right): picture-left, picture-right or straight. The cover puts two people side by side looking at
  each other, so this must be right.
- talking: true if the person is mid-sentence (mouth open, clearly speaking), false if listening or reacting with the
  mouth closed
- usable: false if the eyes are closed or half closed in a blink, the face is blurred, cut off, hidden or tiny, the photo
  has someone else in front, captions or graphics lie over the person's head, shoulders or chest, or it is
  plainly a different person from the other photos given that name (a photo filed in the wrong folder); true otherwise
- note: a few words on what makes it strong or weak for a cover (for example "hand on chin, intense, well lit")

Answer with one JSON block and nothing after it:
```json
{{"photos": [{{"key": "<file name without .jpg>", "expression": "...", "angle": "...", "gaze": "...", "facing": "...", "talking": true, "usable": true, "note": "..."}}]}}
```"""


def ordered_photos(person: str, mood: str, st: dict | None = None, role: str = "", c: dict | None = None) -> list[str]:
    """The person's usable photos, best for the cover first (Shashank: "faces should look at each other, must feel like
    they are talking; reaction according to the emotion of the clip"):
    - the expression fits the clip's emotion (a serious or emotional clip never gets a smile or a laugh);
    - the guest is mid-sentence and Himeesh is listening and reacting (role "guest" or "host");
    - turned to the side with level eyes, so the two look at each other: before anything but the wrong emotion;
    - the whole head in the photo, and the face large enough to stay sharp in 4K;
    - photos someone added before stills, and stills from this clip (c) before those from another with the same guest.
    A photo in which no face can be found is never used: nobody can tell where to put it."""
    st = st or load()
    fits = MOODS.get(mood, MOODS["curious"])[1]
    mine = [(k, v) for k, v in st["photos"].items() if v.get("person") == person and v.get("usable", True)
            and (c is None or fits_clip(v, c)) and v.get("face", True)]
    rank = {e: i for i, e in enumerate(fits)}

    def key(kv):
        v = kv[1]
        wrong = v.get("expression") in WRONG_FOR.get(mood, ())
        role_miss = (role == "guest" and v.get("talking") is False) or (role == "host" and v.get("talking") is True)
        soft = 0 < (v.get("face_px") or 0) < SMALL_FACE
        still = v.get("still")
        away = 0 if not still else 1 if c and still.get("clip") == c.get("sha") else 2
        return (wrong, not looks_over(v), rank.get(v.get("expression"), 99) + 2 * role_miss
                + 3 * bool(v.get("head_cut")) + soft + away, v["file"])
    mine.sort(key=key)
    return [k for k, _ in mine]


def photo_tags(names: tuple | None = None, c: dict | None = None) -> dict:
    """What Claude is told about each usable photo (of these people, or of everyone) that may go on this clip's covers."""
    fields = ("person", "expression", "angle", "gaze", "facing", "talking", "face_px", "head_cut", "note")

    def origin(v: dict) -> str:
        s = v.get("still")
        return "added by the editor" if not s else "this clip" if c and s.get("clip") == c.get("sha") else "another clip with this guest"

    def more(v: dict) -> dict:
        t = (v.get("still") or {}).get("t")
        return {"looks": "at the other person" if looks_over(v) else "at the camera, up, down or away",
                **({"taken_at": _clock(t)} if t is not None and origin(v) == "this clip" else {})}
    return {k: {**{f: v.get(f) for f in fields}, **more(v), "from": origin(v)} for k, v in load()["photos"].items()
            if v.get("usable", True) and v.get("expression") and (names is None or v.get("person") in names)
            and (c is None or fits_clip(v, c)) and v.get("face", True)}


# expressions that read as the wrong emotion for a mood, whatever else fits
WRONG_FOR = {"serious": ("smiling", "laughing"), "emotional": ("smiling", "laughing"),
             "shocking": ("smiling", "laughing"), "controversial": ("smiling", "laughing"),
             "funny": ("sad", "serious")}


# ------------------------------------------------------------------ talking to Claude

def _ask(folder: Path, text: str, minutes: int = 60) -> str:
    from . import crossep
    try:
        return crossep.ask(folder, text, run=stopping.run, sleep=stopping.sleep, limit_s=minutes * 60)
    except subprocess.TimeoutExpired:
        raise CoverProblem(f"Claude gave no answer within {minutes} minutes. Try again.")
    except crossep.CrossProblem as e:
        raise CoverProblem(str(e).replace("read the episodes", "plan the covers"))


def _json(reply: str) -> dict:
    from . import crossep
    try:
        return crossep.last_json(reply)
    except crossep.CrossProblem:
        raise CoverProblem("Claude's answer wasn't in the expected shape. Press Make covers again.")


# Shashank, 2026-12-28, about "No advice for younger me": "the text should put mass appeal first always ... if we talk about the guest, the people may
# not really care about that but when we bring the viewer in as the stake, there is a higher chance of getting clicks, and also, something
# like "Oh This happens to sherry mann too??" that emotion".
MASS_APPEAL = """Mass appeal first, always: the VIEWER is at stake, not the guest. Somebody who has never heard of the guest reads the words and thinks of
     their own life. Two ways do it: speak to the viewer ("You celebrate everyone except yourself"), or let the guest say what
     anybody could say about themselves ("I wish 20-year-old me knew this"), so that people think "this happens to them too?". The test:
     could a stranger in the street say it about their own life, or be asked it? News about the guest fails it ("No advice for younger me",
     "His reject became my hit"): turn it round to what it means for the viewer, or leave it out. And it stays true to the clip: never
     let the guest regret, learn or advise something they don't."""


PLAN_PROMPT = """You plan the covers for one clip of {host}'s podcast: an Instagram reel cover and a YouTube thumbnail. Read
cover_guide.md first: it is the show's cover playbook. Read master_prompt.md too: the designer's own rules for the YouTube
thumbnail (the playbook says how they apply here). Then read text_prompt.md: Shashank's rules for the words, which come first wherever they say something else about them. Then read transcript.txt (what is said in this clip, with times; often
Hindi and English mixed, in Devanagari) and photos.json (the photos of each person you may use, tagged by expression and
angle).

The host is always {host}. The guests we have photos of: {guests}. {guest_hint}

First work out what this clip is REALLY about. It decides more than anything else on the thumbnail: two clips of one
interview, out on the same day in the same design, got 366,000 and 1,500 views, and the difference was the moment they showed.
   subject: {{"is": "...", "known": "...", "why": "..."}}
     is: what a viewer would say this clip is about: the song, film, person, place, event, product or figure, by its REAL
     NAME, spelled the way its audience knows it (the song “3 Peg”, not "a hit song"). The transcript was written down by a
     machine that garbles names: put them right from what you know, and never make one up. known: what most viewers already
     know about it ("" if nothing). why: why someone who has never heard of the guest would stop for it.
   feeling: the core emotion of the clip and the belief behind it, in one line, before any word is written. The words, both faces and the pictures of
     each cover all have to make a viewer feel it. A fact that makes nobody feel anything is not enough.
   moments: the strongest TRUE moments of the clip, 4 to 6 of them, the strongest first, each {{"time": "1:42", "until": "2:19",
     "what": "...", "pull": "..."}}: when it is told, what happens or is said there in one plain sentence, and the question it
     leaves open. Strong: a person, place, event, thing or figure people know; something nobody expects; one concrete story.
     Weak: advice, a general topic, an opinion anybody could have.

   names: every name you use in a hook, each {{"name": "Aate Di Chiri", "what": "song", "by": "Sharry Mann"}}. what: song, film, show, book,
     person, place, company or event; by: who made it ("" if nobody did). The bot looks up how they are really spelled.

Then work out:
1. mood: the clip's emotional angle, one of {moods}.
   pillar: what the clip is about, one of: {pillars}. This sets the colour of the cover's words.
2. why: one plain sentence on why, and line: the words from the transcript that carry it (as said).
3. guest: which of the guests above speaks in this clip ("" if none of them).
4. backdrop: for the REEL COVER, the picture at the top, behind the people.
   - famous: up to two well-known REAL people the clip is about (full names, e.g. "Vladimir Putin"), when the clip
     is really about them, or when they are the best known example of what it says. They come from the show's own photo folders, never from AI. [] if none.
   - scene_ideas: THREE different ideas for the CURIOSITY PICTURE at the top of the reel cover, behind the guest and
     {host}, made by AI (Shashank: "it should be relevant to the context, something that grabs the attention").
     Each is {{"picture": "...", "from": "..."}}:
       * "from" quotes the words in the transcript the picture comes from (a short exact quote).
       * The picture is built from the CONCRETE things the guest actually names: objects, places, roles, numbers,
         events (an offer letter, a graduation gown, a box-office board, a hospital bed, a stock chart, a wedding).
         It shows exactly what the hook says, literally: a stranger who sees the two together gets it in one second, with nothing to work out.
       * Show the stakes or the tension (the cost, a before and after, something about to go wrong), not a calm
         symbol. Never a generic cliche unless the clip is literally about it: no hourglass, clock, light bulb, chess
         piece, crossroads, road sign, staircase, sunset, brain, or lone silhouette on a hill.
       * One clear subject in the centre, readable on a phone; a dark, moody background; cinematic light; vivid and
         real-looking, not a cartoon. Anonymous people (from behind, faces hidden or out of focus) and hands are
         fine; NEVER a real or famous person, never the guest or {host}, and no text, lettering or numbers drawn in.
     Best idea first. [] only when the clip names nothing that can be shown.
   - scene_search: 2 to 4 plain English words to find a stock photo of the same scene if AI can't make it.
5. options: exactly {n} different covers, about THREE DIFFERENT moments from your list, never three wordings of one. This time the
   YouTube thumbnails are made in the "{template}" design, {focus}. Give the
   other designs' pictures too: the editor can switch a finished thumbnail to another design, with the same words. Each option has:
   - moment: {{"time": "1:42", "until": "2:19", "what": "..."}}: the moment this cover is about. Its words, its pictures and both
     faces all tell this one moment.
   - layout: duo ({host} and the guest together), solo (the guest alone, large) or scene (the backdrop leads; people smaller)
   - hook: at most {max_words} words, as many as the thought needs (this replaces the 3 to 5, and the 7, in text_prompt.md); plain, concrete and felt. Someone who sees only this thumbnail, for one second and without its title, must
     be able to say what the clip is about, and want to know the rest.
     {mass}
     Be concrete, and NAME what nearly everyone knows: a person, a song, a place, a figure. A name most people don't know says nothing to them. The name of a song, film, book or show goes in quote marks and counts as one word (Another singer rejected “3 Peg”). Names keep their own language, in Latin letters; every other word is in simple ENGLISH, even when the clip is in Hindi (translate the idea into
     natural English). One Hindi word everybody knows may stay when it is felt more (MAA, PAISA); no Hinglish sentences and no Devanagari.
     It has to sound like something a person would say out loud. When the words don't hold the thought, say it another way; never drop a
     word that is missed ("Pizza dough became song", "The line nearly cut").
     Tell a small story and leave its question open. Never a vague claim ("Five minutes, billion views": of what?), a general
     topic ("The secret of success"), words that could stand on any clip, or a teaser that hides what it is about ("Nobody knows
     this"). It may ask, but must never claim something the clip doesn't say. When the moment is a tale about somebody else (two sons of a drunk
     father), nobody may take it for {host}'s, the guest's or their family's own: say whose story it is, or choose another moment. No hashtags, no emojis. Sentence case.
   - lines: the hook broken into 2 or 3 short lines the way one would say it, words that belong together on one line and the
     accent on a line of its own (["A news story", "became", "“3 Peg”"]).
   - accent: the payoff word of the hook, copied exactly: ONE word (two only if they can't be split, like "20s" is
     one and "₹50 crore" is two; a name in quote marks is taken whole). Short words go biggest. On the YouTube thumbnail they go HUGE in the middle, white on
     a deep red block, with the words before them small above and the words after them below ("I became a STAR
     by accident"), so they can be anywhere in the hook; pick the word that carries the story. On the reel cover the
     last 1 or 2 words go on the second line.
   - host_photo and guest_photo: keys from photos.json. The two must feel like they're in a conversation:
     the guest_photo is mid-sentence (talking: true) and the host_photo is {host} listening and reacting (talking:
     false); both look at each other ("looks" says "at the other person"), never at the camera, up or down; and both
     faces show the clip's emotion: a serious or emotional clip gets serious, pained or thoughtful faces and never a
     smile or a laugh, a funny clip gets laughing ones. "" when the layout doesn't show that person.
     Every option uses a DIFFERENT host_photo and a DIFFERENT guest_photo from the other options (Shashank: "every
     cover option should use different images of Himeesh and the guest"), so the three covers look different.
     Take photos with a large face (face_px of 400 or more is best), and never one with head_cut true while another fits.
     "from" says where a photo comes from: one "added by the editor" goes first when its expression fits, then the
     stills from "this clip" (its real reactions; "taken_at" says when, so take those from this option's moment), then "another
     clip with this guest".
   - guest_face and host_face: the expression this moment asks for, each one of {expressions}: what the guest shows while
     telling it, and how {host} takes it (a funny turn: smiling and laughing; a shock: intense and shocked). The bot then looks
     through exactly this part of the video for these two faces.
{ideas}
   - why: a few words on the psychology this option uses
   Make the three options genuinely different (a different hook angle, and a different layout or photo).
{changes}
Answer with one JSON block and nothing after it:
```json
{{"subject": {{"is": "...", "known": "...", "why": "..."}}, "feeling": "...",
  "moments": [{{"time": "0:00", "until": "0:00", "what": "...", "pull": "..."}}], "names": [{{"name": "...", "what": "...", "by": "..."}}],
  "mood": "...", "pillar": "...", "why": "...", "line": "...", "guest": "...",
  "backdrop": {{"famous": [], "scene_ideas": [{{"picture": "...", "from": "..."}}], "scene_search": ""}},
  "options": [{{"moment": {{"time": "0:00", "until": "0:00", "what": "..."}}, "layout": "duo", "hook": "...", "lines": ["..."],
    "accent": "...", "host_photo": "...", "guest_photo": "...", "host_face": "...", "guest_face": "...",
    "story": "two sides", "left_picture": {{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}},
    "right_picture": {{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}},
{quote_shape}    "full_picture": {{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}}, "why": "..."}}]}}
```"""


def plain(s: str) -> str:
    """Only the words, for comparing two texts."""
    return " ".join(re.sub(r"[^\w₹%$]+", " ", s.lower()).split())


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


NAMED = re.compile(r'[“"]([^“”"]+)[”"]')      # the name of a song, a film or a book, in quote marks


def words(hook: str) -> list[str]:
    """The words of a headline. A name in quote marks counts as one, however many it has (up to four): “3 Peg” is one thing to a
    viewer who knows it."""
    h = NAMED.sub(lambda m: " (name) " if len(m[1].split()) <= 4 else m[0], (hook or "").strip())
    return [w for w in re.split(r"\s+", h) if re.search(r"\w", w)]


def curly(text: str) -> str:
    """Typed quote marks as they are printed: "3 Peg" becomes “3 Peg”."""
    return re.sub(r'"([^"]+)"', r"“\1”", text or "")


def seconds(at) -> float | None:
    """A time as it stands in the transcript ("1:42") or a number of seconds; None when it is neither."""
    if isinstance(at, (int, float)) and not isinstance(at, bool):
        return at if at >= 0 else None
    parts = str(at or "").strip().split(":")
    if not all(re.fullmatch(r"\d+(\.\d+)?", x) for x in parts) or len(parts) > 3:
        return None
    out = 0.0
    for x in parts:
        out = out * 60 + float(x)
    return out


# Shashank, 2026-12-15: "avoid hinglish texts, use only english". Common Hindi words written in Roman letters, so a
# Hinglish hook is caught and sent back (words that are also English, like "to", "main" or "log", are left out).
HINDI_WORDS = set("""hai hain hoon tha thi nahi nahin nai kya kyun kyon kyu kaise kaisa kaisi kahan kab kaun gaya gayi
gaye ek aur mein mera meri mere tera teri tere tum tumhara aap apna apni apne yeh ye woh wo ka ki ke ko se bhi kuch bahut
paisa paise zindagi pyaar pyar kaash mauka poora pura karo karna karte kiya hota hoti bas sirf abhi kabhi sach jhooth
duniya lekin toh wala wali wale bhai yaar hum maine humne tune raha rahi rahe sakta sakti chahiye""".split())


# Shashank's text master prompt, 2026-12-28: "Use Hindi or Hinglish selectively when a culturally familiar phrase creates stronger
# relatability". One of these may stand in an English headline; the small words of a Hindi sentence (kya, hai, ka) may not.
FAMILIAR = {"paisa", "paise", "zindagi", "pyaar", "pyar", "duniya", "bhai", "yaar", "sach", "jhooth"}


def hook_problem(hook: str) -> str | None:
    h = (hook or "").strip()
    if not words(h):
        return "The words are empty."
    if DEVA.search(h):
        return "The words must be in English, not Devanagari. Write a name in Latin letters."
    hindi = [w for w in words(h) if w.lower().strip("?!.,'\"") in HINDI_WORDS]
    if len(hindi) > 1 or hindi and (len(words(h)) == 1 or hindi[0].lower().strip("?!.,'\"") not in FAMILIAR):
        return f"The words must be in English, with one familiar Hindi word at most, not Hinglish ({', '.join(hindi)})."
    if len(words(h)) > MAX_WORDS:
        return f"{len(words(h))} words: the cover takes at most {MAX_WORDS}."
    if len(h) > MAX_LETTERS:
        return f"Too long to read on a small cover: keep it under {MAX_LETTERS} letters."
    return None


def _caps_text(s: str) -> str:
    """Capitals, but a decade stays "20s", not "20S"."""
    import re  # noqa: PLC0415
    return re.sub(r"(\d)S\b", r"\1s", (s or "").upper())


def accent_split(hook: str, accent: str) -> tuple[str, str]:
    """(first line, accent line). The accent is the hook's last word(s); if it isn't, the last word is."""
    ws = (hook or "").split()
    if not ws:
        return "", ""
    acc = (accent or "").split()
    n = len(acc) if acc and [w.lower() for w in ws[-len(acc):]] == [w.lower() for w in acc] and len(acc) < len(ws) else 0
    if len(ws) == 1:
        return "", ws[0]
    if not n:
        n = 2 if len(ws) >= 4 else 1
    return " ".join(ws[:len(ws) - n]), " ".join(ws[len(ws) - n:])


def check_plan(p: dict, st: dict, c: dict | None = None, *, parts: bool = True) -> list[str]:
    """What is wrong with a plan, for this clip's template. parts: also the pictures or the quote that template needs."""
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    template = templates.for_clip(c, st) if c else templates.DEFAULT
    probs = []
    if p.get("mood") not in MOODS:
        probs.append(f"mood must be one of {', '.join(MOODS)}.")
    if p.get("pillar") not in PILLARS:
        probs.append(f"pillar must be one of {', '.join(PILLARS)}.")
    if c and not (isinstance(p.get("subject"), dict) and str(p["subject"].get("is") or "").strip()):
        probs.append('subject needs "is": what the clip is really about, by its real name.')
    names = {x["name"] for x in people()}
    if p.get("guest") and p["guest"] not in names:
        probs.append(f"guest \"{p['guest']}\" isn't one of the people with photos.")
    opts = p.get("options") or []
    if len(opts) != how_many(c):
        probs.append(f"Give exactly {OPTIONS} options.")
    if c:
        probs += _moment_problems(opts, c)
    for i, o in enumerate(opts, 1):
        if o.get("layout") not in LAYOUTS:
            probs.append(f"Option {i}: layout must be duo, solo or scene.")
        hp = "" if o.get("own_words") else hook_problem(o.get("hook") or "")      # the editor's own stay as they are
        if hp:
            probs.append(f"Option {i} hook \"{o.get('hook')}\": {hp}")
        for role, person in (("host_photo", host()), ("guest_photo", p.get("guest"))):
            k = o.get(role)
            if k and (k not in st["photos"] or st["photos"][k]["person"] != person):
                probs.append(f"Option {i}: {role} \"{k}\" isn't a photo of {person or 'the guest'} in photos.json.")
            elif k and st["photos"][k].get("expression") in WRONG_FOR.get(mood_of(o, p), ()):
                probs.append(f"Option {i}: {role} \"{k}\" is {st['photos'][k]['expression']}, which is the wrong emotion "
                             f"for a {mood_of(o, p)} moment.")
            elif k and c and not looks_over(st["photos"][k]) and _looking_over(st, person, mood_of(o, p), c) >= OPTIONS:
                probs.append(f"Option {i}: {role} \"{k}\" doesn't look at the other person. Take one whose \"looks\" is \"at the other person\".")
        if parts:
            mine = "prints" if template == "prints" and o.get("story") != "two sides" else templates.fitting(o, template)
            probs += clip_covers_story.problems(o, i) if mine == "prints" else templates.problems(o, i, mine, templates.said_in(c))
    return probs


def how_many(c: dict | None) -> int:
    """How many covers are made: one for each mockup the editor chose, else three."""
    return len((c or {}).get("final") or []) or OPTIONS


def mood_of(o: dict, plan: dict | None) -> str:
    """The feeling of one cover: its own when it was chosen from the menu of texts, else the clip's."""
    return o["mood"] if o.get("mood") in MOODS else (plan or {}).get("mood") or "curious"


def _looking_over(st: dict, person: str, mood: str, c: dict) -> int:
    """How many photos of someone could face the other person on this clip's covers."""
    return sum(looks_over(v) and v.get("person") == person and v.get("usable", True) and v.get("face", True) and fits_clip(v, c)
               and v.get("expression") not in WRONG_FOR.get(mood, ()) for v in st["photos"].values())


def _moment_problems(opts: list, c: dict) -> list[str]:
    """Three covers show three different moments of the clip, not three wordings of one."""
    end = max((t["end"] for t in c.get("transcript") or []), default=0)
    out, at = [], {}
    for i, o in enumerate(opts, 1):
        m = o.get("moment") if isinstance(o.get("moment"), dict) else {}
        t = seconds(m.get("time", m.get("start")))
        if t is None or end and t > end + 5:
            out.append(f"Option {i}: moment needs \"time\", when it starts in the transcript (\"1:42\").")
            continue
        same = next((j for j, x in at.items() if abs(x - t) < (5 if end >= 60 else 1)), None)
        if same and not o.get("own_words"):
            out.append(f"Option {i} shows the same moment as option {same}. Take three different moments.")
        at[i] = t
    return out


def _tidy_moment(o: dict, c: dict) -> None:
    """The planned moment as seconds, and the expressions it asks for."""
    m = o.get("moment") if isinstance(o.get("moment"), dict) else {}
    start, until = seconds(m.get("time", m.get("start"))), seconds(m.get("until", m.get("end")))
    end = max((t["end"] for t in c.get("transcript") or []), default=0)
    ok = start is not None and start <= end + 5
    o["moment"] = {"start": float(start), "end": float(until) if until and start < until <= start + 90 else start + 12.0,
                   "what": str(m.get("what") or "").strip()[:300]} if ok else None
    for who in ("guest_face", "host_face"):
        o[who] = str(o.get(who) or "").lower() if str(o.get(who) or "").lower() in EXPRESSIONS else ""
    lines = o.get("lines")
    o["lines"] = [curly(str(x)).strip() for x in lines][:5] if isinstance(lines, list) else []


HOOKS_PROMPT = """These cover hooks for a podcast clip break a rule. transcript.txt in this folder is what is said in the clip.
The clip: {why}

Write a new hook for each one below, keeping its idea and using only what is actually said. Simple English, and AT MOST
{max_words} words: count them. The name of a song, film, book or show stays as it is, in quote marks (“3 Peg”), and counts as one
word. Name the ONE payoff word, copied from the hook (it is drawn huge).

{items}

Answer with one JSON block: {{"options": [{{"n": 1, "hook": "...", "accent": "..."}}]}}"""


def _fix_hooks(plan: dict, folder: Path, typed: dict) -> None:
    """A headline that still breaks a rule after Claude fixed its plan gets asked for on its own: one of five words ended a
    whole job after four minutes (Sharry Mann, clip 7, 2026-12-22)."""
    opts = plan.get("options") or []
    for _ in range(2):
        bad = {n: o for n, o in enumerate(opts, 1) if n not in typed and hook_problem(o.get("hook") or "")}
        if not bad:
            return
        items = "\n".join(f'- Option {n}: "{o.get("hook")}". {hook_problem(o.get("hook") or "")}' for n, o in bad.items())
        try:
            reply = _json(_ask(folder, HOOKS_PROMPT.format(why=plan.get("why") or "", items=items, max_words=MAX_WORDS)))
        except CoverProblem:
            return
        for x in reply.get("options") or []:
            hook, accent = str(x.get("hook") or "").strip(), str(x.get("accent") or "").strip()
            if x.get("n") in bad and not hook_problem(hook):
                bad[x["n"]].update(hook=hook, accent=accent if accent and accent.lower() in hook.lower() else hook.split()[-1])


def _plan(cid: str, work: Path) -> dict:
    from . import clip_covers_learning as learning
    from . import clip_covers_names
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    from . import clip_covers_texts as texts
    c = get(cid)
    st = load()
    template = templates.for_clip(c, st)
    folder = work / "plan"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "transcript.txt").write_text(f"# Clip: {c['name']}\n" + transcript_text(c) + "\n", encoding="utf-8")
    (folder / "cover_guide.md").write_text(GUIDE.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "master_prompt.md").write_text(MASTER.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "text_prompt.md").write_text(TEXTS.read_text(encoding="utf-8"), encoding="utf-8")
    mine = (host(), c["guest"]) if c.get("guest") else None
    (folder / "photos.json").write_text(json.dumps(photo_tags(mine, c), ensure_ascii=False, indent=1), encoding="utf-8")
    guests = [c["guest"]] if c.get("guest") else [x["name"] for x in people() if not x["host"] and not x["unknown"]]
    changes = ""
    if c.get("changes"):
        changes = "\nThe editor asked for these changes (follow them):\n" + "\n".join(f"- {x}" for x in c["changes"]) + "\n"
    # "Never change my supplied headline without permission": words the editor typed stay on their cover
    changes += learning.for_prompt()
    typed = {o["n"]: o for o in c.get("options") or [] if o.get("own_words") and not o.get("from_menu")}
    chosen = c.get("final") or []
    if chosen:                                         # the mockups the editor chose: their words, faces and feeling stay as they saw them
        typed = {}
        changes += texts.for_plan(chosen)
    if typed:
        changes += ("\nThe editor wrote these headlines. Use them letter for letter, each on its own option, and plan the rest of "
                    "that option around them:\n" + "\n".join(f'- Option {n}: "{o["hook"]}" (payoff "{o.get("accent")}")'
                                                             for n, o in typed.items()) + "\n")

    def with_typed(plan: dict) -> dict:
        for n, o in enumerate(plan.get("options") or [], 1):
            o["hook"], o["accent"] = curly(str(o.get("hook") or "")), curly(str(o.get("accent") or ""))
            o.pop("said", None)                        # whether a line is said is looked up, never taken from the plan
            if n <= len(chosen):
                texts.keep(o, chosen[n - 1])
            if n in typed:
                o.update(hook=typed[n]["hook"], accent=typed[n].get("accent") or "", own_words=True, said=typed[n].get("said"))
        return plan
    hint = (f"The clip's file name is \"{c['name']}\", which may name the guest." if not c.get("guest")
            else f"The guest is {c['guest']}." if shown_guest(c)
            else f"The guest's name isn't known: answer \"{c['guest']}\" as the guest, and never write that in a hook.")
    text = PLAN_PROMPT.format(host=host(), guests=", ".join(guests) or "(none yet)", guest_hint=hint, moods=", ".join(MOODS),
                              n=how_many(c), max_words=MAX_WORDS, mass=MASS_APPEAL, changes=changes, template=templates.TEMPLATES[template]["label"],
                              focus=templates.FOCUS[template],
                              ideas="\n".join(f"   - {templates.ask_for(k)}" for k in templates.TEMPLATES if k != "quote" or template == "quote"),
                              quote_shape=f"    {templates.SHAPE['quote']},\n" if template == "quote" else "",
                              pillars="; ".join(f"{k} ({v['about']})" for k, v in PILLARS.items()), expressions=", ".join(EXPRESSIONS))
    plan = with_typed(_json(_ask(folder, text)))
    fixed = set(typed) | set(range(1, len(chosen) + 1))
    plan["checked_names"] = clip_covers_names.put_right(plan, fixed)
    for _ in range(MAX_FIX_TURNS):
        probs = check_plan(plan, st, c)
        if not probs:
            break
        plan = with_typed(_json(_ask(folder, text + "\n\nYour last answer was:\n```json\n" + json.dumps(plan, ensure_ascii=False)
                                     + "\n```\nYour plan has these problems. Fix them and answer with the whole plan again as one JSON block:\n"
                                     + "\n".join(f"- {x}" for x in probs))))
        plan["checked_names"] = clip_covers_names.put_right(plan, fixed)
    _fix_hooks(plan, folder, fixed)
    hard = [x for x in check_plan(plan, st, c, parts=False) if "hook" in x or "layout" in x or "exactly" in x or x.startswith("mood")]
    if plan.get("pillar") not in PILLARS:
        plan["pillar"] = "other"
    if hard:
        raise CoverProblem("Claude's plan still broke the cover rules: " + " ".join(hard[:3]) + " Press Make covers again.")
    if plan.get("guest") not in {x["name"] for x in people()}:
        plan["guest"] = c.get("guest") or ""
    b = plan.get("backdrop") or {}
    ideas = []
    for x in b.get("scene_ideas") or ([{"picture": b.get("scene")}] if b.get("scene") else []):
        pic = str((x or {}).get("picture") if isinstance(x, dict) else x or "").strip()[:500]
        if pic:
            ideas.append({"picture": pic, "from": str((x or {}).get("from") if isinstance(x, dict) else "").strip()[:200]})
    plan["backdrop"] = {"famous": [str(x).strip() for x in b.get("famous") or [] if str(x).strip()][:2],
                        "scene_ideas": ideas[:3], "scene": ideas[0]["picture"] if ideas else "",
                        "scene_search": str(b.get("scene_search") or "").strip()[:60]}
    s = plan.get("subject") if isinstance(plan.get("subject"), dict) else {}
    plan["subject"] = {k: str(s.get(k) or "").strip()[:200] for k in ("is", "known", "why")}
    for o in plan["options"]:
        _tidy_moment(o, c)
        clip_covers_story.tidy(o)
        templates.tidy(o, templates.said_in(c))
        o["template"] = templates.fitting(o, template)
    for kind in ("quote", "full"):                     # what these designs can't do without is asked for once more, on its own
        mine = {n: o for n, o in enumerate(plan["options"], 1) if o["template"] == kind}
        if mine:
            templates.fill(mine, kind, folder, c, plan.get("why") or "")
    if template == "quote":
        for o in plan["options"]:
            templates.put_quote(o)
    if not chosen and "youtube" in formats_of(c):      # the pictures of a mockup were looked at before it was shown
        _clear_pictures(plan, c, folder.parent)
    return plan


def _clear_pictures(plan: dict, c: dict, work: Path) -> None:
    """Another picture for each cover where a stranger doesn't see at once why it is there (clip_covers_glance.py)."""
    from . import clip_covers_glance as glance
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    items = {n: {"hook": o["hook"], "about": f"It is about: {(o.get('moment') or {}).get('what') or o.get('why') or ''}",
                 "places": {side: (o.get(f"{side}_picture") or {}).get("show") for side in templates.PICTURES[o["template"]]
                            if (o.get(f"{side}_picture") or {}).get("show")}}
             for n, o in enumerate(plan["options"], 1)}
    for n, new in glance.clear({n: x for n, x in items.items() if x["places"]}, work, c)[0].items():
        o = plan["options"][n - 1]
        o.update({f"{side}_picture": p for side, p in new.items()})
        clip_covers_story.tidy(o)
        templates.tidy(o, templates.said_in(c))


# ------------------------------------------------------------------ the backdrop

def _library_photos_of(name: str) -> list[Path]:
    """A famous person's photos from the show's own folders: People Photos/<name>, then the B-roll Library."""
    from . import reel_broll
    out = []
    for d in photos_dir().iterdir():
        if d.is_dir() and d.name.lower() == name.lower():
            out += sorted(p for p in d.iterdir() if p.suffix.lower() in PHOTO and not p.name.startswith("."))
    out += [Path(x["file"]) for x in reel_broll.from_library(name) if x["type"] == "image"]
    return out


def _save_picture(src_url: str | None, src_file: Path | None, dest: Path) -> bool:
    from . import reel_broll
    try:
        if src_file:
            im = Image.open(src_file)
        else:
            raw = dest.with_suffix(".download")
            reel_broll._download(src_url, raw)
            try:
                im = Image.open(raw)
                im.load()
            finally:
                raw.unlink(missing_ok=True)
        im = ImageOps.exif_transpose(im)
        im.thumbnail((2000, 2000))
        if im.mode in ("RGBA", "LA"):
            im.convert("RGBA").save(dest.with_suffix(".png"))
            return True
        im.convert("RGB").save(dest, quality=90)
        return True
    except Exception:  # noqa: BLE001 - this picture just isn't used
        dest.unlink(missing_ok=True)
        return False


VET_PROMPT = """You check pictures before they go on the cover of a podcast clip on Instagram. Look at each picture
file listed below (open it with Read). Picture wanted: {wanted}

Approve a picture ONLY if both are true:
1. It plainly shows what is wanted (a near miss, or something that merely shares a word with it, is a no).
2. Nothing in it could embarrass the show: no political rallies, flags, uniforms, weapons, war, violence, blood, hate
   or extremist symbols, nudity, logos or brand names, and no readable text.{people}
3. It is CLEAR: the main subject is sharp and in focus with crisp detail, like a good photograph (Shashank: "we need
   images that are clear"). Reject anything soft, blurry, smeary, hazy or low-detail, and any AI glitches: melted or
   smudged faces, warped hands, extra limbs, garbled shapes, a watermark.{star}

Files: {files}

Answer with JSON only: {{"approved": ["<file name>", ...]}} (an empty list if none pass)."""


# Google Flow puts it on every picture. The check called it a watermark and turned down all six pictures for clip 7's reel covers, which stayed
# black (2026-12-28). It is never seen there: a reel cover shows the middle half of a wide picture.
STAR = (" The small pale four-pointed star in the lower right corner of a made picture is no reason to say no: that corner is cut off on "
        "the cover.")


def _vet(d: Path, items: list[dict], wanted: str, person: bool = False) -> list[dict]:
    """Claude looks at stock or AI pictures and keeps only the ones that show what was asked for and are safe to put on a
    cover. A search can return anything (a search for an empty cinema hall once returned a 1930s rally), so nothing from
    outside the show's own folders goes on a cover unseen. If the check can't run, nothing is kept."""
    if not items:
        return []
    names = {Path(x["file"]).name: x for x in items}
    people = (" It must be a real photo of that person, and no one else should be prominent." if person
              else " There should be no recognisable people.")
    try:
        reply = _json(_ask(d, VET_PROMPT.format(wanted=wanted, people=people, files=", ".join(names),
                                             star=STAR if all(x.get("source") == "ai" for x in items) else "")))
        ok = [n for n in reply.get("approved") or [] if n in names]
    except CoverProblem:
        ok = []
    for n, x in names.items():
        if n not in ok:
            (root() / x["file"]).unlink(missing_ok=True)
    return [names[n] for n in names if n in ok]


def _famous(name: str, i: int, d: Path, fetch=None) -> dict:
    """Pictures of one famous person: the show's own folders first. Until the show adds one, a freely licensed photo
    from Wikimedia Commons stands in, marked as a stand-in on the page."""
    from . import reel_broll
    got = []
    for j, f in enumerate(_library_photos_of(name)[:4]):
        dest = d / f"famous{i}-{j}.jpg"
        if _save_picture(None, f, dest):
            dest = dest if dest.exists() else dest.with_suffix(".png")
            got.append({"file": _rel(dest), "credit": {"title": f.stem, "author": "the show's own folder", "license": ""},
                        "source": "folder", "stand_in": False})
    if not got:
        cands = []
        for j, cand in enumerate(reel_broll.from_commons(name + " portrait", "image", fetch)[:8]):
            if len(cands) >= 5:
                break
            dest = d / f"famous{i}-c{j}.jpg"
            if _save_picture(cand["url"], None, dest):
                cands.append({"file": _rel(dest), "credit": cand.get("credit") or {}, "source": "commons", "stand_in": True})
        got = _vet(d, cands, f"a clear photo of {name}", person=True)[:3]
    return {"name": name, "pictures": got,
            "folder": str(photos_dir() / name)}


AI_MIN_SIDE = 1000   # px: smaller AI pictures get stretched and look soft on a cover (Shashank, 2026-12-15)


def _big_enough(f: Path) -> bool:
    try:
        with Image.open(f) as im:
            return min(im.size) >= AI_MIN_SIDE
    except OSError:
        return False


def _scene_pictures(plan: dict, d: Path, start: int = 0, fetch=None, ai: bool = True, stock: bool = True) -> list[dict]:
    """The curiosity picture: made by AI when an AI picture tool is switched on, else stock pictures (library,
    Commons). Each new picture takes the next of Claude's ideas."""
    from . import reel_broll, tools
    b = dict(plan["backdrop"])
    ideas = b.get("scene_ideas") or []
    if ideas:
        b["scene"] = ideas[start % len(ideas)]["picture"]
    out = []
    if ai and b["scene"]:
        for tid in tools.switched_on("ai_image"):
            dest = d / f"scene-ai-{start}.png"
            got = tools.make_image(tid, b["scene"], dest, "1:1")
            if got and not _big_enough(dest):       # too small to stay clear: try the next maker
                dest.unlink(missing_ok=True)
                got = None
            if got:
                out = _vet(d, [{"file": _rel(dest), "credit": {"title": b["scene"][:80], "author": tools.one(tid)["name"],
                                                               "license": f"AI-made, about ${got['cost']:.2f}"}, "source": "ai"}],
                           b["scene"])
                break
    q = b["scene_search"] or (b["scene"][:60] if b["scene"] else "")
    if q and not out and stock:
        own, stock = [], []
        for x in [x for x in reel_broll.from_library(q) if x["type"] == "image"][:3]:   # the show's own library
            dest = d / f"scene-{start}-l{len(own)}.jpg"
            if _save_picture(None, Path(x["file"]), dest):
                own.append({"file": _rel(dest), "credit": x.get("credit") or {}, "source": "library"})
        if len(own) < 3:
            for j, cand in enumerate(reel_broll.from_commons(q, "image", fetch)[:8]):
                if len(stock) >= 5:
                    break
                dest = d / f"scene-{start}-c{j}.jpg"
                if _save_picture(cand.get("url"), None, dest):
                    stock.append({"file": _rel(dest), "credit": cand.get("credit") or {}, "source": cand["source"]})
        out = (own + _vet(d, stock, b["scene"] or q))[:3]
    return out


def find_backdrop(plan: dict, work: Path, fetch=None) -> dict:
    d = work / "backdrop"
    d.mkdir(parents=True, exist_ok=True)
    b = plan["backdrop"]
    scene = []
    if b["scene"] or b["scene_search"]:
        # one AI picture for each of Claude's ideas, so each cover option gets its own (Shashank, 2026-12-15)
        for i in range(len(b.get("scene_ideas") or []) or (1 if b["scene"] else 0)):
            # a free model's first try is often turned down by the check (made-up text on a newspaper, Sharry test
            # 2026-12-16): one more try per idea, so each option keeps a picture of its own idea
            scene += (_scene_pictures(plan, d, start=i, fetch=fetch, stock=False)
                      or _scene_pictures(plan, d, start=i, fetch=fetch, stock=False))
        scene = scene or _scene_pictures(plan, d, fetch=fetch, ai=False)
    return {"scene": scene,
            "famous": [_famous(n, i, d, fetch) for i, n in enumerate(b["famous"])]}


# expressions that can stand in for one another
NEAR = {"smiling": ("laughing",), "laughing": ("smiling",), "surprised": ("shocked",), "shocked": ("surprised",), "serious": ("intense", "thoughtful"),
        "intense": ("serious",), "thoughtful": ("serious", "neutral"), "sad": ("thoughtful",), "neutral": ("thoughtful",), "confident": ("smiling",)}


def _fresh(person: str, mood: str, st: dict, role: str, want: str, used: set, c: dict, moment: dict | None = None, face: str = "") -> str:
    """The photo of one person for one cover. The podcast team's head, 2026-12-24: the expressions look random. So it comes from the
    very moment the cover is about, with the expression that moment asks for (face) and the eyes on the other person. Else it is the
    one Claude chose, else the best one left. A photo the editor added and Claude chose stays. Every cover option shows different
    photos of Himeesh and the guest (Shashank, 2026-12-15), as long as there are enough."""
    ranked = ordered_photos(person, mood, st, role, c) if person else []
    photos = st["photos"]

    def twin(k: str) -> bool:
        """The same face a moment earlier or later is no other photo."""
        a = photos[k].get("still") or {}
        return any(a.get("t") is not None and (b := photos.get(u, {}).get("still") or {}).get("t") is not None and a.get("clip") == b.get("clip")
                   and abs(a["t"] - b["t"]) < 4 for u in used)
    free = [k for k in ranked if k not in used]
    free = [k for k in free if not twin(k)] or free
    chosen = want if want and want not in used and (want not in photos or not twin(want) or want in free) else ""
    if chosen and not photos[chosen].get("still") and looks_over(photos[chosen]):
        return chosen

    def there(k: str) -> bool:
        s = photos[k].get("still") or {}
        return bool(moment) and s.get("clip") == c.get("sha") and moment["start"] - 2 <= (s.get("t") or -9) <= moment["end"] + 4
    now = [k for k in free if there(k) and looks_over(photos[k]) and photos[k].get("expression") not in WRONG_FOR.get(mood, ())]
    # Shashank, 2026-12-29, about the photos the team gives and the stills the bot takes: "which image to use according to the emotion of the thumbnail
    # is upto the bot". A photo of theirs with the right expression goes first, the one seen least on other covers.
    seen: dict[str, int] = {}
    for x in st.get("clips") or []:
        for o in x.get("options") or []:
            seen[o.get(f"{role}_photo") or ""] = seen.get(o.get(f"{role}_photo") or "", 0) + 1
    given = sorted((k for k in free if not photos[k].get("still") and looks_over(photos[k]) and photos[k].get("expression") not in WRONG_FOR.get(mood, ())),
                   key=lambda k: seen.get(k, 0))
    for fits in ((face,), NEAR.get(face, ())):
        k = next((k for k in given + now if photos[k].get("expression") in fits), None)
        if k:
            return k
    if chosen and (looks_over(photos[chosen]) or not any(looks_over(photos[k]) for k in free)):
        return chosen
    return next(iter(now + free), chosen or want or (ranked[0] if ranked else ""))


def _option_from(o: dict, n: int, bd: dict, plan: dict, c: dict, st: dict, used: dict | None = None) -> dict:
    from . import clip_covers_templates as templates
    mood, guest = mood_of(o, plan), c.get("guest")
    used = used if used is not None else {"host": set(), "guest": set()}
    hp = o.get("host_photo") if o.get("host_photo") in st["photos"] else ""
    gp = o.get("guest_photo") if o.get("guest_photo") in st["photos"] else ""
    lay = o.get("layout") if o.get("layout") in LAYOUTS else "duo"
    # always a Himeesh photo of its own: the YouTube thumbnail shows both even when the reel cover shows the guest alone
    seen = bool(o.get("from_menu")) and bool(hp)       # the editor chose this mockup with these faces
    hp = hp if seen else _fresh(host(), mood, st, "host", hp, used["host"], c, o.get("moment"), o.get("host_face") or "")
    if guest and not (seen and gp):
        gp = _fresh(guest, mood, st, "guest", gp, used["guest"], c, o.get("moment"), o.get("guest_face") or "")
    used["host"].add(hp)
    used["guest"].add(gp)
    k = len(bd["scene"])
    return {"n": n, "layout": lay, "hook": (o.get("hook") or "").strip(), "accent": (o.get("accent") or "").strip(),
            "own_words": bool(o.get("own_words")), "from_menu": bool(o.get("from_menu")), "mood": o.get("mood") if o.get("mood") in MOODS else None,
            "emotion": o.get("emotion") or "", "belief": o.get("belief") or "", "said": o.get("said"), "why": o.get("why") or "", "host_photo": hp, "guest_photo": gp,
            "moment": o.get("moment"), "lines": o.get("lines") or [],
            "scene": (n - 1) % k if k else None,      # each option its own picture idea
            "famous": [0 if f["pictures"] else None for f in bd["famous"]], "draft": None,
            **_story_of(o, n, bd, o.get("template") or templates.fitting(o, templates.for_clip(c, st)))}


def _story_of(o: dict, n: int, bd: dict, template: str = "prints") -> dict:
    """The YouTube side of an option: its template, the pictures for it, the arrow and the word colours."""
    from . import clip_covers_youtube as yt
    sup = bd.get("support") or []
    mine = sup[n - 1] if n <= len(sup) else {}
    story = o.get("story") if o.get("story") in yt.STORIES else "two sides"
    return {"template": template, "story": story, "arrow": yt.STORIES[story], "colours": yt.DEFAULT_COLOURS,
            "box": yt.box_for(o.get("hook") or "", o.get("accent") or "", n),
            "wanted": {side: o.get(f"{side}_picture") for side in ("left", "right", "full")},
            **{side: (mine.get(side) or [None])[0] for side in ("left", "right", "full")}}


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


def swap_photo(cid: str, n: int, who: str, key: str | None = None) -> dict:
    """The next photo of Himeesh or the guest on this cover, or exactly the one given ("use the exact photograph I specify")."""
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        person = host() if who == "host" else c.get("guest")
        if not person:
            raise CoverProblem("Pick who the guest is first.")
        keys = ordered_photos(person, mood_of(o, c["plan"]), st, c=c)
        if not keys and not key:
            raise CoverProblem(f"There are no photos of {person} yet. Add some to People Photos/{person}.")
        field = "host_photo" if who == "host" else "guest_photo"
        cur = o.get(field)
        old, mood = st["photos"].get(cur or "") or {}, mood_of(o, c["plan"])
        if key:
            if (st["photos"].get(key) or {}).get("person") != person:
                raise CoverProblem(f"That photo isn't in {person}'s folder any more.")
            o[field] = key
        else:
            others = {x.get(field) for x in c["options"] if x["n"] != n}
            free = [k for k in keys if k not in others or k == cur]
            keys = free if len(free) > 1 else keys
            o[field] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        new, hook, clip = st["photos"].get(o[field]) or {}, o.get("hook"), c["name"]
        save(st)
    draw_option(cid, n)
    if key and key != cur:
        from . import clip_covers_learning as learning
        face = lambda v: f"a {v.get('expression') or 'new'} face ({'taken from the clip' if v.get('still') else 'a photo the team gave'})"  # noqa: E731
        learning.note(f'On "{hook}", a {mood} thumbnail, changed the photo of {"the host" if who == "host" else "the guest"} from {face(old)} to {face(new)}', clip)
    return get(cid)


def swap_backdrop(cid: str, n: int, which: str) -> dict:
    """which = "scene" or "famous-<i>": the next picture; past the last one, that picture is left out."""
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        bd = c.get("backdrop") or {"scene": [], "famous": []}
        if which == "scene":
            pics, cur = bd["scene"], o.get("scene")
        elif which.startswith("famous-") and which[7:].isdigit() and int(which[7:]) < len(bd["famous"]):
            i = int(which[7:])
            pics, cur = bd["famous"][i]["pictures"], o["famous"][i]
        else:
            raise CoverProblem("There's no other picture for that.")
        if not pics:
            raise CoverProblem("There's no other picture for that.")
        nxt = 0 if cur is None else (cur + 1 if cur + 1 < len(pics) else None)
        if which == "scene":
            o["scene"] = nxt
        else:
            o["famous"][int(which[7:])] = nxt
        save(st)
    draw_option(cid, n)
    return get(cid)


def new_scene(cid: str) -> dict:
    """Ask the AI picture tool for another curiosity picture, added to the scene's choices."""
    from . import tools
    if not tools.switched_on("ai_image"):
        raise CoverProblem("No AI picture tool is switched on. Set up Cloudflare AI pictures (free) in Settings, Connected tools.")
    with _lock:
        st, c = _editable(cid)
        plan = c["plan"]
        n = len((c.get("backdrop") or {}).get("scene") or [])
    pics = _scene_pictures(plan, root() / "work" / cid / "backdrop", start=n, ai=True)
    pics = [p for p in pics if p["source"] == "ai"]
    if not pics:
        raise CoverProblem("The AI picture tool didn't make a picture (its monthly limit may be reached). Try again later.")
    with _lock:
        st = load()
        c = _clip(st, cid)
        c["backdrop"]["scene"] += pics
        for o in c["options"]:
            o["scene"] = len(c["backdrop"]["scene"]) - 1
        save(st)
    for o in get(cid)["options"]:
        draw_option(cid, o["n"])
    return get(cid)


SHORTEN_PROMPT = """These cover hooks for a podcast clip are too long: on a phone (YouTube search results, the
Instagram profile grid) their words come out too small to read. transcript.txt in this folder is what is said in the clip.
The clip: {why}

Write a shorter hook for each one below, keeping its idea and using only what is actually said. English only, at most
{max_words} words, and as short as you can: one big payoff word plus at most two short words around it reads best. Keep the name of what it is
about (a song, a person, a place): a name in quote marks (“3 Peg”) stays as it is and counts as one word. Name the ONE payoff word (it is
drawn huge).

{items}

Answer with one JSON block: {{"options": [{{"n": 1, "hook": "...", "accent": "..."}}]}}"""


def _fails_phone(o: dict) -> list[str]:
    return [f"{fmt}: {r['mobile']['note']}" for fmt, r in (o.get("checks") or {}).items()
            if not (r.get("mobile") or {}).get("ok", True)]


def _fit_photos(cid: str) -> None:
    """On covers just made, a photo that touches the words, stretches an arm behind them or doesn't pass the look at the finished
    thumbnail (looked_at) gives way to the next best one that no other cover uses, a few times at most. A photo someone chooses stays: the check just says so."""
    if "youtube" not in formats_of(get(cid)):
        return

    def in_the_way(o: dict) -> list[str]:
        rep = (o.get("checks") or {}).get("youtube") or {}
        return list(dict.fromkeys(w for k in ("spacing", "faces") for w in (rep.get(k) or {}).get("who") or []))
    for n in [o["n"] for o in get(cid)["options"]]:
        first = {f: _opt(get(cid), n).get(f) for f in ("host_photo", "guest_photo")}
        tried = set(first.values())
        for turn in range(4):
            who = in_the_way(_opt(get(cid), n))
            if not who:
                break
            with _lock:
                st = load()
                c = _clip(st, cid)
                o = _opt(c, n)
                mood = mood_of(o, c["plan"])
                for w in who:
                    taken = {x.get(f"{w}_photo") for x in c["options"]}
                    ranked = ordered_photos(host() if w == "host" else c.get("guest") or "", mood, st, w, c)
                    k = next((k for k in ranked if k not in tried | taken and st["photos"][k].get("expression") not in WRONG_FOR.get(mood, ())), None)
                    if turn == 3 or k is None:            # nothing better: back to the one Claude chose
                        o[f"{w}_photo"], turn = first[f"{w}_photo"], 3
                    else:
                        o[f"{w}_photo"] = k
                        tried.add(k)
                save(st)
            draw_option(cid, n)
            if turn == 3:
                break


def _fit_phones(cid: str, work: Path) -> None:
    """A hook whose words are too small on a phone is rewritten shorter by Claude, once (Sharry Mann, clip 9:
    "Why foreigners never leave?" failed the phone test, and Shashank said "fix it", 2026-12-16). A new hook is kept
    only if it breaks no hook rule and reads on a phone; otherwise the old one stays and its check shows the failure. Words the
    editor typed are never changed: the check just shows that they are small."""
    from . import clip_covers_templates as templates
    c = get(cid)                                       # a quote is never rewritten either: it is what the guest said
    bad = [o for o in c["options"] if _fails_phone(o) and not o.get("own_words") and not templates.words_on(o)[2]]
    if not bad:
        return
    _update(cid, message="Making a hook shorter so it reads on a phone…")
    items = "\n".join(f'- Option {o["n"]}: "{o["hook"]}" (payoff word "{o.get("accent")}"). {"; ".join(_fails_phone(o))}'
                      for o in bad)
    folder = work / "plan"
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "transcript.txt").exists():
        (folder / "transcript.txt").write_text(transcript_text(c), encoding="utf-8")
    try:
        reply = _json(_ask(folder, SHORTEN_PROMPT.format(why=(c.get("plan") or {}).get("why") or "", items=items,
                                                         max_words=MAX_WORDS)))
    except CoverProblem:
        return
    for x in reply.get("options") or []:
        try:
            n = int(x.get("n"))
        except (TypeError, ValueError):
            continue
        hook, accent = str(x.get("hook") or "").strip(), str(x.get("accent") or "").strip()
        old = next((o for o in bad if o["n"] == n), None)
        if not old or hook_problem(hook) or not accent or accent.lower() not in hook.lower():
            continue
        before = (old["hook"], old.get("accent"))
        with _lock:
            st = load()
            o = _opt(_clip(st, cid), n)
            o["hook"], o["accent"] = hook, accent
            save(st)
        draw_option(cid, n)
        if _fails_phone(_opt(get(cid), n)):          # still too small: the old words stay
            with _lock:
                st = load()
                o = _opt(_clip(st, cid), n)
                o["hook"], o["accent"] = before
                save(st)
            draw_option(cid, n)


def set_words(cid: str, n: int, hook: str, accent: str | None = None) -> dict:
    """The editor's own words, for this cover in every template. Typed beside a guest alone, they are the editor's quote."""
    from . import clip_covers_learning as learning
    from . import clip_covers_templates as templates
    hook = curly(hook)
    p = hook_problem(hook)
    if p:
        raise CoverProblem(p)
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        was = o.get("hook") or ""
        o["hook"], o["own_words"], o["from_menu"] = hook.strip(), True, False      # typed by the editor: the bot never rewrites these
        if accent is not None:
            o["accent"] = curly(accent.strip())
        if templates.of(o) == "quote" and "youtube" in formats_of(c):
            o["said"] = templates.typed_quote(o["hook"])
        save(st)
    draw_option(cid, n)
    if plain(was) != plain(hook):
        learning.note(f'Changed the words "{was}" to "{hook.strip()}" by hand', c["name"])
    return get(cid)


def set_layout(cid: str, n: int, layout: str) -> dict:
    if layout not in LAYOUTS:
        raise CoverProblem("That layout isn't one of duo, solo or scene.")
    with _lock:
        st, c = _editable(cid)
        o = _opt(c, n)
        o["layout"] = layout
        if layout == "duo" and not o.get("host_photo"):
            o["host_photo"] = (ordered_photos(host(), c["plan"]["mood"], st, "host", c) or [""])[0]
        save(st)
    draw_option(cid, n)
    return get(cid)


def set_guest(cid: str, guest: str) -> dict:
    """Who the guest in this clip is: someone with a folder, or a new name. The stills taken from this clip show them, so
    those move to that name; the covers keep their words, and their photos too as far as they still show the guest. An earlier cover
    that was loaded back is a card of its own: it is of the same clip, so it gets the name as well."""
    from . import clip_covers_earlier as earlier
    from . import clip_covers_stills
    from . import clip_covers_texts as texts
    guest = clean_name(guest) if guest else ""
    if guest.lower() == host().lower():
        raise CoverProblem(f"{host()} is the host. Type the guest's name.")
    guest = next((x["name"] for x in people() if x["name"].lower() == guest.lower()), guest)
    with _lock:
        c = get(cid)
        same = [x["id"] for x in load()["clips"] if x["sha"] == c["sha"]]
        if any(get(x)["status"] == "working" for x in same):
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        if guest:
            theirs = [v for v in scan_photos().values() if v["person"] == guest
                      or v["person"] != host() and (v.get("still") or {}).get("clip") == c["sha"]]
            if c.get("options") and not theirs:
                raise CoverProblem(f"There are no photos of {guest} yet. Add some to People Photos/{guest}, or check the name.")
            (photos_dir() / guest).mkdir(exist_ok=True)
            clip_covers_stills.rename_guest(c, guest)
        st = load()
        for c in (_clip(st, x) for x in same):
            c["guest"] = guest
            if c.get("plan"):
                keys = ordered_photos(guest, c["plan"]["mood"], st, "guest", c) if guest else []
                for i, o in enumerate(c["options"]):
                    if o.get("guest_photo") not in keys:
                        o["guest_photo"] = keys[i % len(keys)] if keys else ""
        save(st)
        earlier.guest_is(c["sha"], guest)
    for x in same:
        for o in get(x).get("options") or []:
            draw_option(x, o["n"])
        texts.redraw(x)
    return get(cid)


def ask_for_changes(cid: str, text: str, n: int | None = None, *, background: bool = True) -> dict:
    """What the editor wants changed, in their own words, on one cover or on all. Only that changes (the designer's master
    prompt: "never redesign the entire thumbnail when I request a small modification"); new covers are made only when they
    ask for new covers, or when there are none yet."""
    from . import clip_covers_edits
    from . import clip_covers_learning as learning
    t = (text or "").strip()
    if not t:
        raise CoverProblem("Write what should change.")
    learning.note(f'Asked for a change: "{t}"', get(cid)["name"])
    if get(cid).get("options"):
        return clip_covers_edits.start(cid, t, n, background=background)
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        c.setdefault("changes", []).append(t)
        save(st)
    return make(cid, background=background)


def _pictures_used(c: dict, o: dict, fmt: str | None = None) -> list[dict]:
    """The pictures on a cover: behind the people on the reel cover, at the bottom of the YouTube thumbnail, or both."""
    from . import clip_covers_youtube as yt
    bd = c.get("backdrop") or {"scene": [], "famous": []}
    out = []
    if fmt != "youtube":
        if o.get("scene") is not None and o["scene"] < len(bd["scene"]):
            out.append(bd["scene"][o["scene"]])
        for i, f in enumerate(bd["famous"]):
            k = (o.get("famous") or [])[i] if i < len(o.get("famous") or []) else None
            if k is not None and k < len(f["pictures"]):
                out.append({**f["pictures"][k], "name": f["name"]})
    if fmt != "instagram":
        out += [p for p in yt.pictures(c, o) if p["file"] not in {x["file"] for x in out}]
    return out


FILE_LABEL = {"instagram": "Reel cover", "youtube": "YouTube thumbnail"}


def _in_a_name(text: str, most: int = 60) -> str:
    """Words as part of a file's name."""
    return " ".join(re.sub(r"[^\w\- ']+", " ", text or "").split())[:most].strip()


def is_saved(c: dict, o: dict) -> bool:
    """Whether this cover, exactly as it looks now, is in Final Covers for every format the clip is for."""
    s = o.get("saved") or {}
    files = s.get("files") or {}
    return (s.get("look") == [o.get("draft"), o.get("youtube_draft")] and set(files) == set(formats_of(c))
            and all((root() / f).is_file() for f in files.values()))


def _like_its_preview(im: Image.Image, draft: str | None) -> bool:
    """Whether a cover in 4K shows what its preview shows. On 2026-12-24 one didn't: a face was far too large and behind the words,
    and it was sent because only its preview had been looked at."""
    import numpy as np  # noqa: PLC0415
    f = root() / draft if draft else None
    if f is None or not f.is_file():
        return True
    with Image.open(f) as d:
        if im.width < d.width:                         # drawn smaller than its preview (in tests): nothing to compare
            return True
        size = (160, round(160 * d.height / d.width))
        a, b = (np.asarray(x.convert("RGB").resize(size, Image.BOX), np.float32) for x in (im, d))
    return float(np.abs(a - b).max(-1).mean()) < 6


def save_covers(cid: str, numbers: list[int] | None = None) -> dict:
    """These covers (all of them when none are named) in 4K in Final Covers, each in a file of its own. They used to share one
    name, so the second one picked replaced the first (Shashank, 2026-12-23: "i am only able to pick one thumbnail at a time but
    i need to download all three"). A cover that is saved as it looks now isn't drawn again. Each is also kept as the design it is, so it
    can be loaded back later."""
    from . import clip_covers_earlier as earlier
    from . import clip_covers_learning as learning
    from . import clip_covers_templates as templates
    with _lock:
        st, c = _editable(cid)
        opts = [_opt(c, n) for n in numbers] if numbers else list(c["options"])
    clip, new = _in_a_name(c["name"]) or c["id"], {}
    for o in opts:
        if is_saved(c, o):
            continue
        # Every saved cover is 4K (Shashank, 2026-12-16: "make it rule that all images should be in 4K"), drawn at 4K rather than
        # enlarged, so the words, band and logo are sharp; the people and pictures are only as sharp as their sources. Only the
        # formats this clip is for.
        files = {}
        for fmt in formats_of(c):
            dest = final_dir() / f"{clip} - {FILE_LABEL[fmt]} {o['n']} - {_in_a_name(o.get('hook') or '') or 'cover'}{_design(o, fmt, ' - {}')} (4K).jpg"
            im = render(c, o, scale=K4_SCALE[fmt], st=st, fmt=fmt)
            if not _like_its_preview(im, o.get("draft" if fmt == "instagram" else "youtube_draft")):
                raise CoverProblem(f"Cover {o['n']} came out different from its preview, so it wasn't saved. Press the button again.")
            save_4k(im, dest)
            files[fmt] = _rel(dest)
        new[o["n"]] = {"files": files, "look": [o.get("draft"), o.get("youtube_draft")]}
    with _lock:
        st = load()
        c = _clip(st, cid)
        for o in c["options"]:
            old = (o.get("saved") or {}).get("files") or {}
            if any(Path(f).name not in c.setdefault("credited", {}) for f in old.values()):      # saved before each file had its own
                _credit(c, {**o, "template": "prints"}, old)
            if o["n"] in new:
                o["saved"] = new[o["n"]]
                _credit(c, o, o["saved"]["files"])
        credit = _write_credits(st, c, clip)
        if c["status"] != "working":
            ns = [o["n"] for o in opts]
            what = (f"Cover {ns[0]} is" if len(ns) == 1 else "All three covers are" if len(ns) == OPTIONS
                    else f"Covers {' and '.join(map(str, ns))} are")
            c.update(status="picked", picked_at=now(), message=f"{what} saved in 4K in Clip Covers/Final Covers."
                     + (f" Some pictures need a credit: copy the lines in \"{credit}\" into the post's description." if credit else ""))
        save(st)
        earlier.keep(cid, [o["n"] for o in opts], downloaded=True)
    for o in opts:
        if o["n"] in new:
            how = templates.TEMPLATES[templates.of(o)]["label"] + " thumbnail" if "youtube" in formats_of(c) else "reel cover"
            learning.note(f'Downloaded the {how} "{o.get("hook")}": it worked as it is', c["name"])
    return get(cid)


def pick(cid: str, n: int) -> dict:
    """One cover in 4K in Final Covers."""
    return save_covers(cid, [n])


def _design(o: dict, fmt: str, how: str) -> str:
    """The template of a thumbnail as part of a name, unless it is the usual one. The text is the same in every template, so without this
    the next one downloaded would replace the one before."""
    from . import clip_covers_templates as templates
    template = templates.of(o) if fmt == "youtube" else templates.DEFAULT
    return "" if template == templates.DEFAULT else how.format(templates.TEMPLATES[template]["label"])


def _credit(c: dict, o: dict, files: dict) -> None:
    """Remember who to credit for each saved file: another template of the same cover shows other pictures."""
    for fmt, f in files.items():
        used = {p["file"]: p for p in _pictures_used(c, o, fmt)}.values()
        c.setdefault("credited", {})[Path(f).name] = {
            "cover": f"Cover {o['n']}, \"{o.get('hook')}\"{_design(o, fmt, ' ({})')}",
            "lines": [f"{(p['credit'].get('title') + ' by ') if p['credit'].get('title') else 'By '}{p['credit'].get('author') or 'unknown'}"
                      f" ({p['credit'].get('license') or 'own library'}) {p['credit'].get('url') or ''}".strip()
                      for p in used if p.get("source") not in ("folder", "own")],
            "asked": any(str(p["credit"].get("license") or "").startswith("CC BY") for p in used)}


def _write_credits(st: dict, c: dict, clip: str) -> str:
    """The credits for the pictures on this clip's saved covers, in one file beside them. Its name, when a licence asks for them. Covers
    of the same clip that were saved from another card, or have left the page, are in that same file."""
    from . import clip_covers_earlier as earlier
    known: dict = {}
    for x in (*earlier.load()["clips"].values(), *st["clips"], c):
        if (_in_a_name(x["name"]) or x.get("id")) == clip:
            known.update(x.get("credited") or {})
    c["credited"] = {name: x for name, x in known.items() if (final_dir() / name).is_file()}
    covers: dict[str, dict] = {}
    for x in c["credited"].values():
        if x["lines"]:
            covers.setdefault(x["cover"], {}).update(dict.fromkeys(x["lines"]))
    f = final_dir() / f"{clip} - picture credits.txt"
    if covers:
        f.write_text("Pictures used on these covers\n\n" + "\n".join("\n".join([f"{cover}:", *covers[cover], ""]) for cover in sorted(covers)),
                     encoding="utf-8")
    else:
        f.unlink(missing_ok=True)
    return f.name if any(x["asked"] for x in c["credited"].values()) else ""


def download(cid: str, n: int | None = None) -> tuple[str, Path | bytes]:
    """(name, file) of what is saved of a clip's covers, or of one: the picture itself when it is one, else a zip with all of them
    and the credits."""
    c = get(cid)
    files = [file_path(f) for o in c.get("options") or [] if n in (None, o["n"]) and is_saved(c, o) for f in o["saved"]["files"].values()]
    if not files:
        raise CoverProblem("These covers aren't saved yet. Press Download again.")
    if len(files) == 1:
        return files[0].name, files[0]
    clip = _in_a_name(c["name"]) or c["id"]
    credits = final_dir() / f"{clip} - picture credits.txt"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for f in files + [credits] * credits.is_file():
            z.write(f, f.name)
    what = "covers" if len(formats_of(c)) > 1 else f"{FILE_LABEL[formats_of(c)[0]]}s"
    return f"{clip} - {what}{f' {n}' if n else ''} (4K).zip", buf.getvalue()


# ------------------------------------------------------------------ drawing

_fonts: dict = {}


def font(name: str, size: int, weight: str = "ExtraBold") -> ImageFont.FreeTypeFont:
    key = (name, size, weight)
    if key not in _fonts:
        f = ImageFont.truetype(str(FONTS / f"{name}.ttf"), size)
        try:
            names = [x.decode() if isinstance(x, bytes) else x for x in f.get_variation_names()]
            f.set_variation_by_name(weight if weight in names else names[-1])
        except OSError:
            pass   # a font with one weight
        _fonts[key] = f
    return _fonts[key]


def _mix(a, b, t: float):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def pillar_of(c: dict) -> str:
    p = c.get("pillar") or (c.get("plan") or {}).get("pillar")
    return p if p in PILLARS else "other"


# The cover words' font, chosen on the page with a sample of each (Shashank, 2026-12-15: "font options in the
# console which allows the user to choose them with an example of how they would look"). All open-licence and bundled.
TYPEFACES = {
    "inter": {"label": "Inter Black", "about": "Clean and modern; reads best when small.",
              "file": "Inter", "weight": "Black", "track1": 0.02, "track2": 0.0},
    "manrope": {"label": "Manrope ExtraBold", "about": "Softer, rounder letters; a premium feel.",
                "file": "Manrope", "weight": "ExtraBold", "track1": 0.02, "track2": 0.0},
    "oswald": {"label": "Oswald", "about": "Tall and narrow, like the book cover's title.",
               "file": "Oswald", "weight": "Bold", "track1": 0.04, "track2": 0.01},
}
DEFAULT_TYPEFACE = "inter"


def typeface(st: dict) -> dict:
    return TYPEFACES.get(st["settings"].get("typeface"), TYPEFACES[DEFAULT_TYPEFACE])


def highlight(accent) -> tuple:
    """(box colour, word colour) for the highlight behind the main words (Shashank: "a highlight behind the main word
    with a colour that makes the main text pop"). The box is the topic colour; light colours (the book's yellow) get
    black words, the others white words on a shade deep enough for 4.5 to 1."""
    if _lum(accent) > 0.35:
        return tuple(accent), (10, 10, 11)
    box = tuple(accent)
    while _ratio(_lum((255, 255, 255)), _lum(box)) < MIN_CONTRAST + 0.3:
        box = tuple(max(0, round(v * 0.94)) for v in box)
    return box, (255, 255, 255)


def palette(style: str, pillar: str) -> dict:
    s = dict(STYLES.get(style) or STYLES["Blueprint"])
    s["accent"] = PILLARS.get(pillar, PILLARS["other"])["colour"]
    return s


def _fit(img: Image.Image, w: int, h: int, focus=(0.5, 0.4)) -> Image.Image:
    r = max(w / img.width, h / img.height)
    im = img.resize((max(w, round(img.width * r)), max(h, round(img.height * r))), Image.LANCZOS)
    left = int((im.width - w) * focus[0])
    top = int((im.height - h) * focus[1])
    return im.crop((left, top, left + w, top + h))


def _grade(im: Image.Image, pal: dict) -> Image.Image:
    """A backdrop picture in the house grade: darker, a little desaturated, pulled towards the mood's colour."""
    im = im.convert("RGB")
    grey = ImageOps.grayscale(im).convert("RGB")
    im = Image.blend(im, grey, pal["desat"])
    tint = ImageOps.colorize(ImageOps.grayscale(im), black=(0, 0, 0), white=_mix(pal["accent"], (255, 255, 255), 0.55))
    im = Image.blend(im, tint, pal["tint"])
    return Image.blend(im, Image.new("RGB", im.size, (0, 0, 0)), pal["dim"])


def _vfade(w: int, h: int, start: float, end: float) -> Image.Image:
    """A mask that is 0 above start and 255 below end (shares of h), smooth in between."""
    g = Image.linear_gradient("L").resize((1, 256))
    lut = [0 if v / 255 < start else 255 if v / 255 > end else int(255 * ((v / 255 - start) / (end - start)) ** 1.2)
           for v in range(256)]
    return g.point(lut).resize((w, h))


def _scene_grade(scene: dict, pal: dict) -> dict:
    """How a picture is toned. An AI curiosity picture is the hook, so it keeps most of its colour, like the main
    channel's thumbnails (Shashank, 2026-12-15); a stock photo goes black and white and dark, as the book look has it."""
    return {**pal, "desat": 0.15, "tint": 0.0, "dim": 0.0} if scene.get("source") == "ai" else pal


def _crisp(im: Image.Image, s: float) -> Image.Image:
    """A light sharpen once the picture is at its final size, so edges stay crisp (never halos)."""
    return im.filter(ImageFilter.UnsharpMask(radius=max(1.0, 1.4 * s), percent=70, threshold=3))


def _backdrop(c: dict, o: dict, pal: dict, w: int, h: int, s: float, st: dict) -> Image.Image:
    base = pal["base"]
    canvas = Image.new("RGB", (w, h), base)
    used = _pictures_used(c, o, "instagram")
    scene = next((p for p in used if "name" not in p), None)
    famous = [p for p in used if "name" in p]
    lay = o.get("layout")
    scene_h = round(h * (0.78 if lay == "scene" else 0.64))
    if scene:
        try:
            pic = _grade(_fit(Image.open(root() / scene["file"]), w, scene_h, (0.5, 0.35)), _scene_grade(scene, pal))
            canvas.paste(_crisp(pic, s) if scene.get("source") == "ai" else pic, (0, 0))
        except OSError:
            pass
    else:   # no scene: a soft light in the mood's colour, high up, so the dark isn't flat
        glow = Image.new("L", (w, h), 0)
        ImageDraw.Draw(glow).ellipse((-w * 0.1, h * 0.18, w * 1.1, h * 0.7), fill=48)
        canvas = Image.composite(Image.new("RGB", (w, h), pal.get("glow") or _mix(pal["accent"], base, 0.55)), canvas,
                                 glow.filter(ImageFilter.GaussianBlur(w * 0.2)))
    # famous people: cut out, large and faded behind everyone, in the top half
    spots = [(0.5,)] if len(famous) == 1 else [(0.27,), (0.73,)]
    for p, (fx,) in zip(famous, spots):
        try:
            cut = cutout_file(root() / p["file"])
        except OSError:
            continue
        if cut is None:
            continue
        box = cut.getchannel("A").getbbox()
        if not box:
            continue
        cut = cut.crop(box)
        target_h = round(scene_h * (0.95 if len(famous) == 1 else 0.8))
        r = target_h / cut.height
        im = cut.resize((max(1, round(cut.width * r)), target_h), Image.LANCZOS)
        im = Image.merge("RGBA", (*_grade(im.convert("RGB"), {**pal, "dim": pal["dim"] * 0.5}).split(), im.getchannel("A")))
        a = ImageChops.multiply(im.getchannel("A"), Image.new("L", im.size, 225))
        canvas.paste(im.convert("RGB"), (round(w * fx - im.width / 2), round(scene_h * 0.02)), a)
    # the scene melts into the base colour, then the bottom goes nearly black for the words
    canvas = Image.composite(Image.new("RGB", (w, h), base), canvas, _vfade(w, h, scene_h / h * 0.62, scene_h / h))
    return canvas


def seg_model() -> Path | None:
    p = models_dir() / SEG_MODEL
    return p if p.exists() and p.stat().st_size > 1_000_000 else None


def cutouts_work() -> bool:
    """The portrait model comes with the code. The big download (SEG_MODEL) only stands in where that one can't run."""
    from importlib.util import find_spec  # noqa: PLC0415
    return (MATTE_MODEL.exists() and find_spec("onnxruntime") is not None) or seg_model() is not None


def cutout_file(src: Path) -> Image.Image | None:
    """The person in a picture on a transparent background: a cut-out PNG as it is, else the on-computer cut-out
    model (cached by the picture's content), else None."""
    im = ImageOps.exif_transpose(Image.open(src))
    if im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 20:
        return im.convert("RGBA")
    cache = root() / "work" / "cutouts" / f"{_fingerprint(src)}-v{CUTOUT_VERSION}.png"
    if cache.exists():
        return Image.open(cache)
    rgb = im.convert("RGB")
    face = face_box(im)
    mask = _matte(rgb)            # the portrait model first: it leaves chairs out and keeps single curls of hair
    if mask is not None:
        mask = _clean_matte(_keep_person(mask, face), face)
    else:
        model = seg_model()
        if not model:
            return None
        mask = _segment(rgb, model)
        if mask is None:
            return None
        mask = _tighten(_keep_person(mask, face))
    mask = _key_wall(rgb, mask, face)
    out = _despill(_decontaminate(rgb, mask), mask)
    out.putalpha(mask)
    cache.parent.mkdir(parents=True, exist_ok=True)
    out.save(cache)
    return out


CUTOUT_VERSION = 7
MATTE_MODEL = Path(__file__).parent / "models" / "modnet.onnx"   # MODNet portrait matting, Apache 2.0 (Xenova/modnet)


def _matte(im: Image.Image) -> Image.Image | None:
    """How much of each pixel is the person, from MODNet, a model made for cutting people out of portraits with their
    hair. The general cut-out model kept the chair a guest sits in (Shashank, 2026-12-15: "some of the background has
    leaked into the cropped photo"); this one doesn't. About a second a photo on the Mac. None if it can't run."""
    if not MATTE_MODEL.exists():
        return None
    try:
        import numpy as np  # noqa: PLC0415
        import onnxruntime as ort  # noqa: PLC0415
    except ImportError:
        return None
    key = str(MATTE_MODEL)
    if key not in _session:
        _session[key] = ort.InferenceSession(key, providers=["CPUExecutionProvider"])
    w, h = im.size
    k = 512 / min(w, h)
    nw, nh = max(32, round(w * k / 32) * 32), max(32, round(h * k / 32) * 32)
    x = np.asarray(im.resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255
    x = ((x - 0.5) / 0.5).transpose(2, 0, 1)[None].astype(np.float32)
    a = _session[key].run(None, {_session[key].get_inputs()[0].name: x})[0][0, 0]
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype("uint8"), "L").resize((w, h), Image.BILINEAR)


def _clean_matte(mask: Image.Image, face) -> Image.Image:
    """The matte's faintest edge is mostly the wall seen through it, a grey haze around hair on black: drop it. And keep
    only what is joined to the person, so a ghost of a chair or a stray patch isn't kept."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    a = np.asarray(mask, dtype=np.float32) / 255
    a = np.clip((a - 0.12) / 0.83, 0, 1)
    n, lab, stats, _ = cv2.connectedComponentsWithStats((a > 0.35).astype(np.uint8), 8)
    if n > 1:
        h, w = a.shape
        if face:
            fx, fy = int((face[0] + face[2] / 2) * w), int((face[1] + face[3] / 2) * h)
            main = lab[min(h - 1, fy), min(w - 1, fx)]
        else:
            main = 0
        if not main:
            main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = (lab == main).astype(np.uint8)
        keep = cv2.dilate(keep, np.ones((15, 15), np.uint8))       # the soft hair around it belongs with it
        a *= cv2.GaussianBlur(keep.astype(np.float32), (0, 0), 3)
    return Image.fromarray((a * 255).astype("uint8"), "L")


def _decontaminate(im: Image.Image, mask: Image.Image) -> Image.Image:
    """In the see-through edge (hair) each pixel is part person, part wall. Give those pixels the person's colour from
    just inside the edge, so the wall's colour doesn't come along as a halo."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    rgb = np.asarray(im, dtype=np.float32)
    a = np.asarray(mask, dtype=np.float32) / 255
    solid = (a > 0.9).astype(np.float32)
    out = rgb.copy()
    for sigma in (4, 12):
        wsum = cv2.GaussianBlur(solid, (0, 0), sigma)
        est = cv2.GaussianBlur(rgb * solid[..., None], (0, 0), sigma) / np.maximum(wsum, 1e-4)[..., None]
        edge = ((a < 0.9) & (wsum > 0.02))[..., None]
        mix = np.clip((0.9 - a) / 0.9, 0, 1)[..., None]
        out = np.where(edge, out * (1 - mix) + est * mix, out)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB")   # bump when the cut-out changes, so cached cut-outs are made again


def _tighten(mask: Image.Image) -> Image.Image:
    """The model works on a small copy, so its edge is soft and carries a band of the wall behind the person. Pull the
    edge in a little and keep it soft, so hair still looks like hair."""
    r = max(1, round(min(mask.size) * 0.004))
    m = mask.point(lambda v: 0 if v < 60 else 255 if v > 190 else int((v - 60) * 255 / 130))
    m = m.filter(ImageFilter.MinFilter(2 * r + 1))
    return m.filter(ImageFilter.GaussianBlur(r * 0.8))


def _key_wall(im: Image.Image, mask: Image.Image, face=None) -> Image.Image:
    """Curly hair has gaps, and the cut-out model keeps the studio wall seen through them (Shashank: "hairs ke bg par
    kuch kuch dikh raha hai"). Like a green screen: anything inside the cut-out that has the wall's colour (the show's
    deep green-teal, and the green pots on the shelves) is taken out. Hair, skin, white and navy clothes are far from
    it. The wall's colour is read from the photo itself, outside the person."""
    import numpy as np  # noqa: PLC0415
    hsv = np.asarray(im.convert("HSV"), dtype=np.float32)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    hue, sat, val = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    outside = (m < 0.05) & (sat > 0.15)
    if outside.sum() < 500:
        return mask
    wall = _wall_hue(hue[outside])
    if wall is None:               # only one clear green, teal or blue wall is keyed; a warm or mixed backdrop is left alone
        return mask
    d = np.abs(((hue - wall) + 180) % 360 - 180)
    # greyish greens count too: the studio chair is the wall's hue with little colour (Taapsee test, 2026-12-15)
    keyed = np.clip((40 - d) / 20, 0, 1) * np.clip((sat - 0.06) / 0.10, 0, 1) * (val > 0.06)
    # The studio chair is solidly inside the cut-out, so the whole cut-out is keyed, except the face (a green earring
    # stays). If that would take away more than a quarter of the person it's their clothes, not a chair: then only
    # the edge is keyed and the middle of the body stays.
    import cv2  # noqa: PLC0415
    h, w = m.shape
    if face:
        fx, fy, fw, fh = face[0] * w, face[1] * h, face[2] * w, face[3] * h
        keyed[max(0, int(fy - 0.5 * fh)):int(fy + 1.3 * fh), max(0, int(fx - 0.4 * fw)):int(fx + 1.4 * fw)] = 0
    if (m * keyed).sum() > 0.25 * max(1.0, m.sum()):
        r = max(3, (min(mask.size) // 40) * 2 + 1)
        core = cv2.erode(np.asarray(mask, dtype=np.uint8), np.ones((r, r), np.uint8)).astype(np.float32) / 255.0
        keyed *= 1 - core
    keyed = cv2.GaussianBlur(keyed.astype(np.float32), (0, 0), 2)
    k = Image.fromarray((np.clip(m * (1 - keyed), 0, 1) * 255).astype("uint8"), "L")
    return k.filter(ImageFilter.GaussianBlur(0.8))


def _wall_hue(hues) -> float | None:
    """The backdrop's one dominant colour, if it is a green, teal or blue that fills at least a third of the coloured
    background; else None. Sharry Mann's studio is warm bookshelves and teal in about equal parts: the old median of
    the two was an olive, and keying around it cut holes in his beige shirt (2026-12-16)."""
    import numpy as np  # noqa: PLC0415
    counts, _ = np.histogram(hues, bins=36, range=(0, 360))
    smooth = counts + np.roll(counts, 1) + np.roll(counts, -1)
    peak = int(np.argmax(smooth))
    wall = peak * 10 + 5.0
    if not 70 <= wall <= 210:
        return None
    near = np.abs(((hues - wall) + 180) % 360 - 180) <= 30
    return wall if near.mean() >= 0.35 else None


def _despill(im: Image.Image, mask: Image.Image) -> Image.Image:
    """Take out the coloured light the studio wall throws onto the person's edges (the show's wall is deep green): along
    the edge, no channel may stand out above the other two, so a green fringe goes to a neutral dark."""
    import numpy as np  # noqa: PLC0415
    a = np.asarray(im, dtype=np.float32)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    edge = np.asarray(mask.filter(ImageFilter.MaxFilter(9)), dtype=np.float32) / 255.0 - m
    edge = np.clip(edge * 3 + (1 - m) * (m > 0.02), 0, 1)[..., None]    # the soft part and just inside it
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    clean = a.copy()
    clean[..., 1] = np.minimum(g, np.maximum(r, b))                     # no green above red and blue
    clean[..., 2] = np.minimum(b, np.maximum(r, g) * 1.05)              # nor a blue cast
    out = a * (1 - edge) + clean * edge
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB").convert("RGBA")


def _keep_person(mask: Image.Image, face) -> Image.Image:
    """The cut-out model also keeps chairs, sofas and microphones next to a person in a studio shot. Keep the band a
    body takes around the face (about two face-widths either side, fading out by three), and nothing above the head."""
    if not face:
        return mask
    w, h = mask.size
    cx, fw = (face[0] + face[2] / 2) * w, face[2] * w
    top = max(0, round((face[1] - face[3] * 0.6) * h))
    row = Image.new("L", (w, 1), 0)
    for x in range(w):
        d = abs(x - cx) / max(1.0, fw)
        row.putpixel((x, 0), 255 if d <= 2.0 else 0 if d >= 3.0 else int(255 * (3.0 - d)))
    keep = row.resize((w, h))
    ImageDraw.Draw(keep).rectangle((0, 0, w, top), fill=0)
    keep = keep.filter(ImageFilter.GaussianBlur(max(2, fw * 0.08)))
    return ImageChops.multiply(mask, keep)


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
    return mask.point(lambda v: 0 if v < 30 else 255 if v > 200 else int((v - 30) * 1.5))


# where the people go, at full size: (face centre x, face top y, face height). Bottom-anchored and big, like a
# poster: their shoulders run off the frame and their bodies fade into the dark under the words.
# Shashank, 2026-12-15: the guest is always on the left and Himeesh always on the right, and their faces are always the
# same size ("kabhi koi bada chhota nahi hona chahiye"): one face height and one face line for both.
LAYOUT_SPOTS = {
    "duo": {"guest": (320, 770, 300), "host": (770, 770, 300)},
    "solo": {"guest": (540, 640, 400)},
    "scene": {"guest": (370, 1010, 225), "host": (720, 1010, 225)},
}
# With no picture behind them the people are the whole cover: bigger and higher, so the top isn't an empty black band
# (Taapsee Pannu test, 2026-12-15), still clear of the name at the top.
LAYOUT_SPOTS_PLAIN = {
    "duo": {"guest": (320, 670, 340), "host": (770, 670, 340)},
    "solo": {"guest": (540, 600, 450)},
}


def _place_person(canvas: Image.Image, key: str, st: dict, pal: dict, *, cx: float, face_top: float, face_h: float,
                  s: float, flip: bool = False) -> bool:
    """One person, cut out, sized and placed by their face, with a soft shadow. Without a cut-out (no model yet and
    not a PNG cut-out) the photo is faded in as a soft-edged portrait instead."""
    rec = st["photos"].get(key)
    if not rec:
        return False
    try:
        src = root() / rec["file"]
        cut = cutout_file(src)
        photo = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
    except OSError:
        return False
    im = cut if cut is not None else photo
    face = rec.get("face")
    if not face:      # nobody knows where the face is: never a guess
        return False
    if cut is None:   # soft oval vignette around the face instead of a cut-out
        m = Image.new("L", im.size, 0)
        fx, fy, fw, fh = face[0] * im.width, face[1] * im.height, face[2] * im.width, face[3] * im.height
        ImageDraw.Draw(m).ellipse((fx - fw * 1.6, fy - fh * 0.9, fx + fw * 2.6, im.height * 1.4), fill=255)
        im = im.copy()
        im.putalpha(m.filter(ImageFilter.GaussianBlur(fw * 0.5)))
    if flip:
        im = ImageOps.mirror(im)
        face = (1 - face[0] - face[2], face[1], face[2], face[3])
    r = (face_h * s) / max(1.0, face[3] * im.height)
    im = im.resize((max(1, round(im.width * r)), max(1, round(im.height * r))), Image.LANCZOS)
    fx = (face[0] + face[2] / 2) * im.width
    x, y = round(cx * s - fx), round(face_top * s - face[1] * im.height)
    a = im.getchannel("A")
    # the photo's own bottom edge never shows as a hard line: the person fades out over its last fifth
    fade = Image.linear_gradient("L").resize((1, im.height)).point(lambda v: 255 if v < 204 else int((255 - v) * 5))
    a = ImageChops.multiply(a, fade.resize(im.size))
    sh = a.filter(ImageFilter.GaussianBlur(max(2, 30 * s))).point(lambda v: int(v * 0.6))
    canvas.paste(Image.new("RGB", im.size, (0, 0, 0)), (x + round(14 * s), y + round(10 * s)), sh)
    if pal.get("rim"):   # a thin light edge, only where the person meets the dark
        rim = a.filter(ImageFilter.MaxFilter(3))
        canvas.paste(Image.new("RGB", im.size, _mix(pal["accent"], (255, 255, 255), 0.6)), (x, y),
                     ImageChops.subtract(rim, a).point(lambda v: int(v * 0.5)))
    canvas.paste(im.convert("RGB"), (x, y), a)
    return True


def _spaced(draw, cx: float, base: float, text: str, f, fill, track: float) -> None:
    """Capitals with letter spacing, centred on cx, sitting on the baseline."""
    widths = [draw.textlength(ch, font=f) for ch in text]
    x = cx - (sum(widths) + track * (len(text) - 1)) / 2
    for ch, cw in zip(text, widths):
        draw.text((x, base), ch, font=f, fill=fill, anchor="ls")
        x += cw + track


def _fit_size(draw, text: str, weight: str, maxw: int, size: int, min_size: int, track: float = 0,
              family: str = "Oswald") -> int:
    while size > min_size and draw.textlength(text, font=font(family, size, weight)) + track * max(0, len(text) - 1) > maxw:
        size -= 3
    return size


K4_SCALE = {"instagram": 2.0, "youtube": 3.0}   # 4K: 2160 x 3840 and 3840 x 2160
YOUTUBE_LIMIT = 2_000_000                         # bytes: YouTube refuses a bigger thumbnail


def save_4k(im: Image.Image, dest: Path) -> None:
    """A 4K cover as a JPEG at the best quality that stays under YouTube's 2 MB limit."""
    im = im.convert("RGB")
    for q in (95, 92, 88, 84, 80, 75):
        im.save(dest, quality=q, optimize=True, progressive=True)
        if dest.stat().st_size < YOUTUBE_LIMIT:
            return
FORMATS = ("instagram", "youtube")
# What a clip's covers are for, chosen before making them: only those formats are drawn, checked and saved.
MAKES = {"both": {"label": "Both", "formats": FORMATS},
         "reel": {"label": "Reel cover", "formats": ("instagram",)},
         "youtube": {"label": "YouTube thumbnail", "formats": ("youtube",)}}


def formats_of(c: dict) -> tuple:
    return MAKES.get(c.get("makes") or "both", MAKES["both"])["formats"]


def set_makes(cid: str, makes: str, *, background: bool = True) -> dict:
    """Whether this clip needs a reel cover, a YouTube thumbnail or both. Covers already made are drawn again, with the
    pictures the new format needs found first, and so are mockups that lack it."""
    from . import clip_covers_texts as texts
    if makes not in MAKES:
        raise CoverProblem("Choose Reel cover, YouTube thumbnail or Both.")
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        c["makes"], c["makes_own"] = makes, True
        # covers made before the bottom pictures existed have no story planned: there is nothing to look for
        looked = (c.get("backdrop") or {}).get("looked")
        find = bool(c.get("options")) and looked is not None and bool(set(formats_of(c)) - set(looked))
        draw = texts.only_wanted(c)                  # mockups show the chosen format only; one that has none of it is drawn
        if find or draw:
            if busy():
                raise CoverProblem("Claude is working on another clip. Switch this one when it has finished.")
            _running.add(cid)
            c.update(editing={"status": c["status"], "message": c.get("message") or ""}, status="working",
                     message="Finding the pictures this format needs…" if find else "Drawing the mockups in this format…")
        save(st)
    if find or draw:
        _start([cid], background, lambda x: _other_format(x, find, draw))
        return get(cid)
    for o in get(cid).get("options") or []:
        draw_option(cid, o["n"])
    return get(cid)


def _other_format(cid: str, find: bool = True, draw: bool = False) -> None:
    from . import clip_covers_progress as progress
    from . import clip_covers_texts as texts
    if draw:
        progress.begin(cid, ["mockups"], "mockups again")
        _step(cid, "mockups", "Drawing the mockups in this format…")
        texts.redraw(cid)
    if not find:
        before = get(cid).get("editing") or {"status": "choosing", "message": ""}
        for o in get(cid).get("options") or []:
            draw_option(cid, o["n"])
        _update(cid, status=before["status"], editing=None, message=before["message"])
        return
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    c = get(cid)
    before = c.get("editing") or {"status": "ready", "message": ""}
    progress.begin(cid, ["pictures", "draw"], "one more")
    bd = _find_pictures(cid, c["plan"], root() / "work" / cid, c.get("guest") or "", c.get("backdrop"), [templates.of(o) for o in c["options"]])
    with _lock:
        st = load()
        x = _clip(st, cid)
        x["backdrop"] = bd
        k = len(bd["scene"])
        for o, planned in zip(x["options"], c["plan"]["options"]):
            if not any(o.get(side) for side in clip_covers_story.PLACES):
                o.update({f: v for f, v in _story_of(planned, o["n"], bd).items() if f in clip_covers_story.PLACES})
            if o.get("scene") is None and k:
                o["scene"] = (o["n"] - 1) % k
            o["famous"] = o.get("famous") or [0 if f["pictures"] else None for f in bd["famous"]]
        save(st)
    _step(cid, "draw", "Drawing the covers…")
    for o in get(cid)["options"]:
        draw_option(cid, o["n"])
    _update(cid, status=before["status"], editing=None, message=(before["message"] + _missing(get(cid))).strip())


# What a cover must still read at on a phone (Shashank: "should pass mobile test"): the smallest place each format is
# seen, as a width in pixels, and the smallest letter and face height (in those pixels) that still read there.
PHONE = {"instagram": {"where": "the profile grid on a phone", "width": 120, "crop": (SAFE_TOP, SAFE_BOTTOM)},
         "youtube": {"where": "YouTube search results on a phone", "width": 168, "crop": None}}
MIN_PAYOFF_PX, MIN_LINE_PX, MIN_FACE_PX = 9, 5, 16
MIN_CONTRAST = 4.5


def _lum(rgb) -> float:
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def _ratio(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _cap(f) -> int:
    return -f.getbbox("H", anchor="ls")[1]


def _draw_words(canvas: Image.Image, line1: str, line2: str, pal: dict, *, cx: float, bottom: float, maxw: int,
                big2: int, big1: int, s: float, fmt: str, tf: dict | None = None) -> dict:
    """The two lines of words, set by a checklist (Shashank: "leading, alignment, contrast, hierarchy, tracking"), in
    the chosen font, the main words on a highlight box in the topic colour:
    - hierarchy: the main line is at least 1.5 times the size of the first line;
    - tracking: set per font (a little on the small line, none on the big one);
    - leading: the gap from the first line to the box is 30% of the first line's capital height;
    - alignment: both lines share one centre;
    - contrast: at least 4.5 to 1: the main words against their box, the first line against what is behind it (if not,
      the area behind it is darkened).
    bottom is the lowest the box may reach. Returns the checklist with what was measured."""
    tf = tf or TYPEFACES[DEFAULT_TYPEFACE]
    fam, wt = tf["file"], tf["weight"]
    w, h = canvas.size
    d = ImageDraw.Draw(canvas)
    box_col, word_col = highlight(pal["accent"])
    pad_k = (0.42, 0.30)                       # the box's padding, as parts of the main line's capital height
    size2 = _fit_size(d, line2, wt, round(maxw * 0.86), big2, round(50 * s), 0, fam) if line2 else 0
    size1 = min(round(big1), round(size2 / 1.5)) if line2 else round(big1)
    size1 = _fit_size(d, line1, wt, maxw, size1, round(30 * s), size1 * tf["track1"], fam) if line1 else 0
    f2 = font(fam, size2, wt) if line2 else None
    f1 = font(fam, size1, wt) if line1 else None
    t1, t2 = size1 * tf["track1"], size2 * tf["track2"]
    cap2 = _cap(f2) if f2 else 0
    cap1 = _cap(f1) if f1 else 0
    padx, pady = round(cap2 * pad_k[0]), round(cap2 * pad_k[1])
    base2 = bottom - pady
    gap = round(cap1 * 0.30)
    base1 = base2 - cap2 - pady - gap if line2 else base2
    masks = []
    for text, f, tr, base in ((line1, f1, t1, base1), (line2, f2, t2, base2)):
        m = Image.new("L", (w, h), 0)
        if text:
            _spaced(ImageDraw.Draw(m), cx, base, text, f, 255, tr)
        masks.append(m)
    box = None
    if line2 and masks[1].getbbox():
        bb = masks[1].getbbox()
        half = (bb[2] - bb[0]) / 2 + padx
        box = (round(cx - half), base2 - cap2 - pady, round(cx + half), base2 + pady)
    import numpy as np  # noqa: PLC0415

    def first_line_contrast(img):
        if not line1:
            return 99.0
        a = np.asarray(img, dtype=np.float32) / 255
        lin = np.where(a <= 0.03928, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
        lum = lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722
        near = np.asarray(masks[0].filter(ImageFilter.MaxFilter(5)), dtype=np.uint8) > 0
        return _ratio(_lum(pal["text"]), float(np.percentile(lum[near], 95))) if near.any() else 99.0
    contrast, darkened = first_line_contrast(canvas), 0
    block = Image.new("L", (w, h), 0)
    bb = masks[0].getbbox()
    if bb:
        pad = round(40 * s)
        ImageDraw.Draw(block).rounded_rectangle((bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad), pad, fill=255)
    block = block.filter(ImageFilter.GaussianBlur(round(30 * s)))
    for strength in (0.5, 0.75, 0.92):
        if contrast >= MIN_CONTRAST:
            break
        canvas.paste(Image.new("RGB", (w, h), pal["base"]), (0, 0), block.point(lambda v: int(v * strength)))
        contrast, darkened = first_line_contrast(canvas), strength
    # a soft shadow under the box and the first line, for depth
    shadow = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shadow)
    if box:
        sd.rounded_rectangle((box[0], box[1] + round(8 * s), box[2], box[3] + round(8 * s)), round(12 * s), fill=210)
    shadow.paste(210, (0, round(5 * s)), masks[0])
    shadow = shadow.filter(ImageFilter.GaussianBlur(round(14 * s)))
    canvas.paste(Image.new("RGB", (w, h), (0, 0, 0)), (0, 0), shadow)
    d = ImageDraw.Draw(canvas)
    if box:
        d.rounded_rectangle(box, round(12 * s), fill=box_col)
    if line1:
        _spaced(d, cx, base1, line1, f1, pal["text"], t1)
    if line2:
        _spaced(d, cx, base2, line2, f2, word_col, t2)
    word_contrast = _ratio(_lum(word_col), _lum(box_col)) if line2 else 99.0
    centres = [((bb[0] + bb[2]) / 2) for bb in (m.getbbox() for m in masks) if bb]
    off = max(centres) - min(centres) if len(centres) > 1 else 0
    worst = min(contrast, word_contrast)
    return {
        "hierarchy": {"ok": not line1 or not line2 or size2 >= 1.5 * size1 - 1,
                      "note": f"main line {size2} px, first line {size1} px" if line1 else f"main line {size2} px"},
        "tracking": {"ok": True, "note": f"{tf['label']}: first line {tf['track1']:.0%} of its size, main line {tf['track2']:.0%}"},
        "leading": {"ok": not line1 or 0.2 * cap1 <= gap <= 0.45 * max(1, cap1), "note": f"{gap} px between the lines"},
        "alignment": {"ok": off <= max(2, w * 0.01), "note": "both lines centred" if off <= max(2, w * 0.01)
                      else f"lines {off:.0f} px apart"},
        "contrast": {"ok": worst >= MIN_CONTRAST,
                     "note": f"main words {word_contrast:.1f} to 1 on their box, first line {contrast:.1f} to 1"
                     + (" (darkened behind it)" if darkened else "")},
        "_caps": (cap1, cap2),
    }


def _mobile(report: dict, fmt: str, canvas_w: int, face_px: float) -> dict:
    ph = PHONE[fmt]
    f = ph["width"] / canvas_w
    cap1, cap2 = report.pop("_caps")
    p2, p1, fp = cap2 * f, cap1 * f, face_px * f
    ok = (not cap2 or p2 >= MIN_PAYOFF_PX) and (not cap1 or p1 >= MIN_LINE_PX) and (not face_px or fp >= MIN_FACE_PX)
    report["mobile"] = {"ok": ok, "note": f"on {ph['where']}: big line {p2:.0f} px, small line {p1:.0f} px, faces {fp:.0f} px tall"}
    return report


def text_checks(c: dict, o: dict, fmt: str = "instagram", st: dict | None = None) -> dict:
    """The checklist for one cover in one format, without keeping the picture."""
    return render_checked(c, o, DRAFT, st, fmt)[1]


def render(c: dict, o: dict, scale: float = DRAFT, st: dict | None = None, fmt: str = "instagram") -> Image.Image:
    return render_checked(c, o, scale, st, fmt)[0]


def render_checked(c: dict, o: dict, scale: float = DRAFT, st: dict | None = None, fmt: str = "instagram"):
    st = st or load()
    if fmt == "youtube":
        from . import clip_covers_youtube
        return clip_covers_youtube.render(c, o, scale, st)
    return _render_instagram(c, o, scale, st)


def _people(canvas, o: dict, st: dict, pal: dict, spots: dict, s: float, solo: bool, centre_x: float) -> float:
    """Guest on the left, Himeesh on the right, the same face size; one person alone is centred. Returns the face height."""
    guest_key, host_key = o.get("guest_photo") or "", o.get("host_photo") or ""
    if solo:
        key = guest_key or host_key
        if key:
            g = spots["guest"]
            _place_person(canvas, key, st, pal, cx=g[0], face_top=g[1], face_h=g[2], s=s)
            return g[2] * s
        return 0
    both = guest_key and host_key
    g = spots["guest"]
    if host_key:   # Himeesh first, so the guest is in front where they meet
        cx, ft, fh = spots["host"] if both else (centre_x, g[1], g[2])
        _place_person(canvas, host_key, st, pal, cx=cx, face_top=ft, face_h=fh, s=s,
                      flip=bool(both) and _faces_away(st, host_key, toward="left"))   # Himeesh looks left, to the guest
    if guest_key:
        cx, ft, fh = g if both else (centre_x, g[1], g[2])
        _place_person(canvas, guest_key, st, pal, cx=cx, face_top=ft, face_h=fh, s=s,
                      flip=bool(both) and _faces_away(st, guest_key, toward="right"))   # the guest looks right, to Himeesh
    return g[2] * s if (guest_key or host_key) else 0


def _render_instagram(c: dict, o: dict, s: float, st: dict):
    w, h = round(W * s), round(H * s)
    pal = palette(st["settings"]["style"], pillar_of(c))
    canvas = _backdrop(c, o, pal, w, h, s, st)
    lay = o.get("layout") if o.get("layout") in LAYOUT_SPOTS else "duo"
    plain = o.get("scene") is None and all(f is None for f in o.get("famous") or [])
    if plain and lay == "scene":   # "picture leads" with no picture that passed the check: the people lead instead
        lay = "duo"
    spots = LAYOUT_SPOTS_PLAIN[lay] if plain else LAYOUT_SPOTS[lay]
    face = _people(canvas, o, st, pal, spots, s, lay == "solo", 540)
    # the bottom goes black under the words, over the people's bodies
    canvas = Image.composite(Image.new("RGB", (w, h), pal["base"]), canvas, _vfade(w, h, 0.6, 0.78))
    draw = ImageDraw.Draw(canvas)
    brand = (st["settings"].get("brand") or BRAND).upper()
    if brand:   # Himeesh's name, like the book's author line
        _spaced(draw, w / 2, round((SAFE_TOP + 90) * s), brand, font("Oswald", round(46 * s), "SemiBold"), pal["name"], 9 * s)
    band_top, band_h = round(1545 * s), round(92 * s)
    line1, line2 = accent_split(o.get("hook") or "", o.get("accent") or "")
    rep = _draw_words(canvas, _caps_text(line1), _caps_text(line2), pal, cx=w / 2, bottom=band_top - round(36 * s),
                      maxw=round(940 * s), big2=round((200 if lay == "scene" else 190) * s), big1=round(96 * s), s=s,
                      fmt="instagram", tf=typeface(st))
    # the yellow band, like the book's subtitle band, with the guest (drawn last, so nothing darkens it)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, band_top, w, band_top + band_h), fill=pal["band"])
    guest = shown_guest(c).upper()
    ft = f"FT. {guest}" if guest else f"THE {brand} PODCAST" if brand else ""
    if ft:
        size = _fit_size(draw, ft, "SemiBold", round(980 * s), round(50 * s), round(28 * s), 5 * s)
        _spaced(draw, w / 2, band_top + round(64 * s), ft, font("Oswald", size, "SemiBold"), pal["band_text"], 5 * s)
    return canvas, _mobile(rep, "instagram", w, face)




# The HM logo, traced from the file Shashank sent on 2026-12-24 to a fraction of a pixel (its own pixels, 1280 x 720). "This is our branding,
# it should remain like this only": it is never redrawn or restyled, and always black on white, as in the file.
HM = ((300.05, 163.3), (368.95, 163.3), (368.95, 295.3), (514.3, 295.3), (514.3, 163.3), (598.1, 163.3), (690.6, 394.0), (691.5, 394.0),
      (784.0, 163.3), (863.4, 163.3), (863.4, 489.0), (802.1, 489.0), (802.1, 268.5), (801.4, 268.5), (712.7, 485.8), (669.4, 485.8),
      (583.1, 275.0), (583.1, 489.0), (514.3, 489.0), (514.3, 352.1), (368.95, 352.1), (368.95, 489.0), (300.05, 489.0))


def hm_mark(h: float, col=(0, 0, 0)) -> Image.Image:
    """The HM logo, this tall, sharp at any size."""
    ss, left, top = 8, min(x for x, _ in HM), min(y for _, y in HM)
    wide, tall = max(x for x, _ in HM) - left, max(y for _, y in HM) - top
    size = max(1, round(wide * h / tall)), max(1, round(h))
    a = Image.new("L", (size[0] * ss, size[1] * ss), 0)
    ImageDraw.Draw(a).polygon([((x - left) * a.width / wide, (y - top) * a.height / tall) for x, y in HM], fill=255)
    im = Image.new("RGBA", size, (*col, 0))
    im.putalpha(a.resize(size, Image.LANCZOS))
    return im


def hm_plate(h: float) -> Image.Image:
    """The logo black on a white plate this tall, for on top of a picture."""
    h = max(4, round(h))
    mark, side = hm_mark(0.56 * h), round(0.3 * h)
    im = Image.new("RGBA", (mark.width + 2 * side, h), (255, 255, 255, 255))
    im.alpha_composite(mark, (side, round((h - mark.height) / 2)))
    return im


def hm_circle(d: float) -> Image.Image:
    """The logo black on a white circle this wide, with a thin yellow edge that lifts it off a light picture."""
    d, ss = max(8, round(d)), 4
    im = Image.new("RGBA", (d * ss, d * ss), (0, 0, 0, 0))
    draw, edge = ImageDraw.Draw(im), round(0.045 * d * ss)
    draw.ellipse((0, 0, d * ss - 1, d * ss - 1), fill=(*STYLES["Blueprint"]["band"], 255))
    draw.ellipse((edge, edge, d * ss - 1 - edge, d * ss - 1 - edge), fill=(255, 255, 255, 255))
    im = im.resize((d, d), Image.LANCZOS)
    mark = hm_mark(0.36 * d)
    im.alpha_composite(mark, (round((d - mark.width) / 2), round((d - mark.height) / 2)))
    return im


def three_lines(hook: str, accent: str) -> tuple[str, str, str]:
    """The YouTube words: what comes before the payoff, the payoff (huge), what comes after. The payoff can be anywhere
    in the hook ("I became a STAR by accident"); if Claude's accent isn't in the hook, it's the last word or two."""
    ws = (hook or "").split()
    acc = (accent or "").split()
    low = [w.lower().strip("?!.,") for w in ws]
    want = [w.lower().strip("?!.,") for w in acc]
    if want and len(want) < len(ws) + 1:
        for i in range(len(ws) - len(want) + 1):
            if low[i:i + len(want)] == want:
                return " ".join(ws[:i]), " ".join(ws[i:i + len(want)]), " ".join(ws[i + len(want):])
    first, second = accent_split(hook, accent)
    return first, second, ""


def _faces_away(st: dict, key: str, toward: str) -> bool:
    """True if the person in the photo looks away from where the other person stands, so the photo is mirrored and the
    two look at each other (Shashank: "speaker and guest should look at each other"). toward is the side of the cover
    the other person is on. The measured turn of the head counts when it is clear, else the side Claude saw; a photo looking
    straight out stays as it is."""
    v = st["photos"].get(key) or {}
    if abs(v.get("turn") or 0) >= 0.1:
        return (v["turn"] > 0) != (toward == "right")
    facing = v.get("facing")
    if facing not in ("picture-left", "picture-right"):
        return False
    return facing != f"picture-{toward}"


def draw_option(cid: str, n: int, new: dict | None = None) -> None:
    """Draw one option's drafts. new: settings to change on it; they are saved together with the drawing that shows them, so
    a change is either done and visible or not there at all."""
    st = load()
    c = _clip(st, cid)
    o = {**_opt(c, n), **(new or {})}
    d = root() / "work" / cid / "drafts"
    d.mkdir(parents=True, exist_ok=True)
    stamp = hashlib.sha1(json.dumps([o, st["settings"], pillar_of(c), c.get("guest"), bool(seg_model()), DRAW_VERSION],
                                    sort_keys=True).encode()).hexdigest()[:8]
    out, checks = {"instagram": None, "youtube": None}, {}
    for fmt, prefix in (("instagram", "cover"), ("youtube", "youtube")):
        if fmt not in formats_of(c):
            continue
        dest = d / f"{prefix}-{n}-{stamp}.jpg"
        img, rep = render_checked(c, o, DRAFTS[fmt], st, fmt)
        if not dest.exists():
            img.save(dest, quality=88)
            for old in d.glob(f"{prefix}-{n}-*.jpg"):
                if old != dest:
                    old.unlink(missing_ok=True)
        out[fmt], checks[fmt] = _rel(dest), rep
    with _lock:
        st = load()
        x = _opt(_clip(st, cid), n)
        x.update(new or {})
        x["draft"], x["youtube_draft"], x["checks"] = out["instagram"], out["youtube"], checks
        save(st)


DRAW_VERSION = 20   # bump when the drawing changes, so old drafts are drawn again


def _refresh_drafts() -> None:
    """After an update that changes how covers look: the ones already made are drawn again in it, once. The files in Final Covers
    stay as they were picked."""
    from . import clip_covers_youtube as yt
    with _lock:
        st = load()
        if st.get("drawn") == DRAW_VERSION:
            return
        for c in st["clips"]:
            for o in c.get("options") or []:
                o.setdefault("box", yt.box_for(o.get("hook") or "", o.get("accent") or "", o["n"]))
        st["drawn"] = DRAW_VERSION
        save(st)
    redraw_all()


def redraw_all():
    from . import clip_covers_viewer as viewer
    for c in load()["clips"]:
        if c["status"] in ("ready", "picked") and c.get("options"):
            for o in c["options"]:
                try:
                    said = viewer.said_of(o)           # it is still the same thumbnail, so what a stranger said of it still counts
                    draw_option(c["id"], o["n"])
                    if said:
                        viewer._keep(c["id"], {o["n"]: said})
                except Exception:  # noqa: BLE001 - one cover that can't be drawn doesn't stop the others
                    pass


def set_pillar(cid: str, pillar: str) -> dict:
    """What the clip is about, which sets the payoff line's colour. Claude picks it; the editor can change it."""
    if pillar not in PILLARS:
        raise CoverProblem("That isn't one of the four topics.")
    with _lock:
        st = load()
        c = _clip(st, cid)
        if c["status"] == "working":
            raise CoverProblem("Claude is working on this clip. Wait for it to finish.")
        c["pillar"] = pillar
        save(st)
    for o in get(cid).get("options") or []:
        draw_option(cid, o["n"])
    return get(cid)


def _sample_clip(st: dict) -> dict | None:
    """The newest clip with covers. An earlier thumbnail that was loaded back stands in only when there is no other: drawing the samples
    again with other photos takes a while."""
    made = [c for c in st["clips"] if c.get("options")]
    return next((c for c in made if not c.get("loaded")), made[0] if made else None)


def style_samples() -> dict:
    """The newest clip's first cover in each topic colour, so the page can show how the four look side by side."""
    st = load()
    c = _sample_clip(st)
    if not c:
        return {}
    out = {}
    d = root() / "work" / "pillar-samples"
    d.mkdir(parents=True, exist_ok=True)
    for name in PILLARS:
        dest = d / f"{name}.jpg"
        render(dict(c, pillar=name), c["options"][0], 0.34, st).save(dest, quality=85)
        out[name] = _rel(dest)
    return out


def font_samples() -> dict:
    """The newest clip's first reel cover in each font (its words, cropped), so the page can show them side by side.
    YouTube thumbnails always use the tall, narrow font, so the choice is shown on the reel cover."""
    st = load()
    c = _sample_clip(st)
    if not c:
        return {}
    out = {}
    d = root() / "work" / "font-samples"
    d.mkdir(parents=True, exist_ok=True)
    for key in TYPEFACES:
        dest = d / f"{key}.jpg"
        st2 = {**st, "settings": {**st["settings"], "typeface": key}}
        im = render(c, c["options"][0], 0.5, st2, "instagram")
        im.crop((0, round(im.height * 0.5), im.width, round(im.height * 0.86))).save(dest, quality=85)
        out[key] = _rel(dest)
    return out


# ------------------------------------------------------------------ the cut-out model

def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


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
                    if n > SEG_BYTES + 1:
                        raise OSError("The download was bigger than expected, so it was stopped.")
                    fh.write(chunk)
            if n != SEG_BYTES or _sha256(part) != SEG_SHA256:
                raise OSError("the file that came down isn't the expected model, so it wasn't used.")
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
    from . import clip_covers_directions as directions
    from . import clip_covers_learning as learning
    from . import clip_drive_photos
    from . import clip_covers_earlier as earlier
    from . import clip_covers_texts as texts
    from . import clip_covers_progress as progress
    from . import clip_covers_story
    from . import clip_covers_templates as templates
    from . import clip_covers_viewer as viewer
    from . import clip_covers_youtube as yt
    busy()
    st = load()
    cut = st["cutouts"]
    if cutouts_work():
        cut = {"status": "on", "message": ""}
    elif cut.get("status") == "downloading" and "cutouts" not in _running:
        cut = {"status": "failed", "message": "The download stopped when the console closed. Press the button again."}
    photos = st["photos"]
    clips = []
    for c in st["clips"]:
        x = {k: v for k, v in c.items() if k != "transcript"}
        x["transcript_text"] = transcript_text(c) if c.get("transcript") else ""
        x["file_found"] = Path(c["file"]).is_file()
        x["progress"] = progress.of(c["id"], st) if c["status"] == "working" else None
        x["pillar"] = pillar_of(c)
        x["next_template"] = templates.for_clip(c, st)
        for o in x.get("options") or []:
            o["template"] = templates.of(o)
            o["name_it"] = templates.NAME_IT if templates.of(o) == "quote" and "youtube" in formats_of(c) and not shown_guest(c) else ""
            o["says"] = {"quote": templates.words_on(o)[2], "from": (templates.checked(o) or {}).get("from") or "", "checked": bool(templates.checked(o))}
            o["host_photo_file"] = photos.get(o.get("host_photo") or "", {}).get("file")
            o["guest_photo_file"] = photos.get(o.get("guest_photo") or "", {}).get("file")
            o["word_count"] = len(words(o.get("hook") or ""))
            o["pictures"] = _pictures_used(c, o, "instagram")
            o["is_saved"] = is_saved(c, o)
            o["rule_note"] = directions.note_on(o)
            o["viewer"] = viewer.said_of(o)
            for side in clip_covers_story.PLACES:
                o[f"{side}_found"] = len(clip_covers_story._found(c, o["n"], side))
        x["choosing"] = texts.choosing(c)
        clips.append(x)
    from . import tools
    return {"flow_trouble": tools.flow_trouble(), "folder": str(root()), "inbox": str(inbox()), "inbox_custom": bool(st["settings"].get("inbox")),
            "photos_folder": str(photos_dir()), "final_folder": str(final_dir()), "host": host(),
            "settings": st["settings"], "styles": {k: v["about"] for k, v in STYLES.items()},
            "makes": {k: v["label"] for k, v in MAKES.items()}, "templates": templates.TEMPLATES,
            "typefaces": {k: {"label": v["label"], "about": v["about"]} for k, v in TYPEFACES.items()},
            "pillars": {k: {"label": v["label"], "about": v["about"], "colour": "#%02x%02x%02x" % v["colour"]} for k, v in PILLARS.items()},
            "moods": list(MOODS), "layouts": list(LAYOUTS), "max_words": MAX_WORDS,
            "word_colours": {k: v["label"] for k, v in yt.COLOURS.items()}, "boxes": yt.BOXES, "photos": photo_list(st),
            "people": people(), "clips": clips, "busy": bool(busy()), "cutouts": {**cut, "size": SEG_SIZE},
            "drive": _drive_state(), "photo_drive": clip_drive_photos.state(), "stopping": stopping.asked(), "learned": sum(map(learning.used, learning.load()["preferences"])), "earlier": earlier.version()}


def photo_list(st: dict) -> dict:
    """Each person's photos, for choosing the exact one on the page. A blurred or wrong still is left out."""
    out: dict[str, list] = {}
    for k, v in sorted(st["photos"].items(), key=lambda kv: kv[1]["file"]):
        if v.get("usable", True) or not v.get("still"):       # one the team gave is always shown, with what is wrong with it
            s = v.get("still") or {}
            out.setdefault(v["person"], []).append({"key": k, "file": v["file"], "expression": v.get("expression") or "",
                                                    "talking": v.get("talking") is True, "still": bool(s),
                                                    "clip": s.get("clip") or "", "with": s.get("guest") or "",
                                                    "unsure": bool(v.get("unsure")), "bad": "" if v.get("usable", True) else v.get("note") or "not clear enough"})
    return out


def small_copy(rel: str, side: int = 360) -> Path:
    """A small copy of a picture for the page, made once: the photos are several megabytes each."""
    src = file_path(rel)
    if src.suffix.lower() not in PHOTO:
        return src
    s = src.stat()
    d = root() / "work" / "small"
    d.mkdir(parents=True, exist_ok=True)
    out = d / (hashlib.sha1(f"{rel}|{s.st_size}|{s.st_mtime_ns}|{side}".encode()).hexdigest()[:16] + ".jpg")
    if not out.exists():
        im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        im.thumbnail((side, side), Image.LANCZOS)
        im.save(out, quality=84)
    return out


def _drive_state() -> dict:
    from . import clip_drive
    return clip_drive.state()
