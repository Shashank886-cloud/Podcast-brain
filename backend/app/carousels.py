"""The Carousel Engine: Instagram carousels from a YouTube or Google Drive link.

Shashank, 2026-12-30: "they need carousels more urgently ... we need to build a separate section for it so it works faster". His rules:
- a YouTube link ("some podcasts for which we need carousels, which have been posted") or a Google Drive link; a clip or the whole podcast, with the effort that suits each;
- as many topics as there are, "and it should be up to us to think that okay, this works and this don't". The topic and its directions are seen before anything is made;
- "think creatively ... can this be steered into the direction of talking about mindset?", with what was said kept the same;
- Edit text shows the directions it can take; the team picks one, gives its own ("include mindset"), or types;
- the main text in English, the takeaway, with what happened in the podcast small under it; what somebody really said beside the slide for checking (no quotes on the slides: Shashank, 2026-12-31); the host and the guest on slide 1, facing each other; a drawing that comes from the topic;
- everything made is kept by guest, and it learns from the team as Clip covers does.

How it works, one job at a time:
1. read: open the video, get what is said and stills of both people, and let Claude list the topics with several angles each (carousels_prompts.py).
2. make: Claude writes the slides for one topic in one direction, the console checks them (check_slides), draws them (carousels_draw.py), and Claude looks at the result once.
3. Every change after that is a new version, so going back is always possible. The version shown is also saved in Carousel Engine/Saved Carousels/<guest>/<carousel>/.
4. explainers (carousels_explainer.py): a second kind of carousel, only recommended for a topic that is really explained step by step in the video.
5. compilations (carousels_compile.py): one carousel from several podcasts. They use the queue, the versions and Edit text from here ("compile" on the carousel), and a video
   added only for one is "hidden": read, but without topics and not listed on this page.

Nothing here writes to an episode. Everything lives in Podcast Brain/Carousel Engine/. A video from Drive is deleted again once it has been read; the original stays on Drive."""
from __future__ import annotations

import concurrent.futures
import copy
import io
import difflib
import json
import os
import re
import shutil
import threading
import traceback
import uuid
import zipfile
from pathlib import Path

from PIL import Image

from . import carousels_draw as drawing
from . import carousels_explainer as explainer
from . import carousels_pictures as pictures
from . import carousels_prompts as prompts
from . import carousels_youtube as youtube
from . import clip_covers as cc
from . import clip_covers_learning as learning
from . import clip_covers_stills as faces
from . import clip_covers_templates as templates
from . import config, stopping

FOLDER = "Carousel Engine"
RULES = Path(__file__).with_name("carousels_rules.md")
KIND = "carousels"                       # its own Stop (stopping.py)
UNNAMED = "Guest not named yet"
PART_S, OVERLAP_S = 15 * 60, 60          # a whole podcast is read in parts this long
READERS = 3                              # and this many at once
MOST_TOPICS = 40
MANY = {"clip": "in a clip that is usually 2 to 6", "whole": "in a part like this usually 2 to 6"}
PIECE = ("thing", "amount", "change", "label", "left", "right", "shapes", "text", "who")
LETTERS = 30                             # in one line of main text: more gets too small on a phone
VERSIONS = 30
_lock = threading.RLock()
_queue: list[tuple[str, object]] = []
_worker: dict = {"thread": None, "at": None}


class CarouselProblem(cc.CoverProblem):
    pass


# ------------------------------------------------------------------ folders and state

def root() -> Path:
    d = config.library() / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    return d


def _work(xid: str) -> Path:
    d = root() / "work" / xid
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path() -> Path:
    return root() / "carousels.json"


def load() -> dict:
    p, st = _path(), {}
    if p.exists():
        try:
            st = json.loads(cc._when_free(lambda: p.read_text(encoding="utf-8")))
        except ValueError:                                # unreadable: put aside, never written over
            cc._when_free(lambda: p.replace(p.with_name(f"carousels-unreadable-{uuid.uuid4().hex[:6]}.json")))
    return {"sources": [], "carousels": [], "compilations": [], **st}


def save(st: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    cc._when_free(lambda: tmp.replace(_path()))


def _everything(st: dict) -> list[dict]:
    return st["sources"] + st["carousels"] + st["compilations"]


def _find(st: dict, xid: str) -> dict:
    x = next((x for x in _everything(st) if x["id"] == xid), None)
    if not x:
        raise CarouselProblem("That isn't on the page any more.")
    return x


def get(xid: str) -> dict:
    return _find(load(), xid)


def _update(xid: str, **kw) -> dict:
    with _lock:
        st = load()
        x = _find(st, xid)
        x.update(kw)
        save(st)
        return x


def _compile():
    from . import carousels_compile                      # it is built on this file
    return carousels_compile


def _transcript(sid: str) -> list[dict]:
    try:
        return json.loads((_work(sid) / "transcript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _names(src: dict) -> dict:
    brand = (cc.load()["settings"].get("brand") or cc.BRAND).title()
    return {"host": brand, "guest": src.get("guest") or ""}


def book() -> learning.Book:
    return learning.Book(root, busy, prompts.LEARN, {"topics": "Topics", "texts": "Texts", "pictures": "Pictures", "design": "Design"}, _learning)


_learning: dict = {"working": False, "failed_at": 0.0, "error": ""}


def _note(what: str, about: dict) -> None:
    learning.note(what, about.get("name") or about.get("title") or "", b=book())


# ------------------------------------------------------------------ one job at a time

def running() -> bool:
    """Is a job really going on now? From memory: a status left behind by a closed app doesn't count."""
    with _lock:
        return bool(_queue or _worker["at"])


def busy() -> dict | None:
    return next((x for x in _everything(load()) if x["status"] in ("working", "waiting")), None)


def _enter(xid: str, message: str, job, *, background: bool = True) -> None:
    """Do this next, after what is already running or waiting."""
    with _lock:
        x = get(xid)
        if x["status"] in ("working", "waiting"):
            raise CarouselProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
        waits = bool(_queue or _worker["at"])
        _update(xid, status="waiting" if waits else "working", was=x["status"], message="Waiting for the one before it…" if waits else message, todo=message)
        _queue.append((xid, job))
        if background and not (_worker["thread"] and _worker["thread"].is_alive()):
            _worker["thread"] = threading.Thread(target=_work_off, daemon=True)
            _worker["thread"].start()
    if not background:
        _work_off()


def _work_off() -> None:
    stopping.listen(True, KIND)
    try:
        while True:
            with _lock:
                if not _queue:
                    _worker.update(at=None, thread=None)
                    return
                xid, job = _queue.pop(0)
                _worker["at"] = xid
                stopping.clear(KIND)
            try:
                x = get(xid)
                _update(xid, status="working", message=x.get("todo") or "Starting…")
                job(xid)
            except stopping.Stopped:
                _back(xid, "Stopped.")
            except faces.AskWho as e:
                _update(xid, status="asking", message=f"Which one is {cc.host()}?", faces=[str(f["file"].relative_to(root())).replace(os.sep, "/") for f in e.faces])
            except CarouselProblem as e:
                _failed(xid, str(e))
            except (cc.CoverProblem, youtube.YouTubeProblem) as e:
                _failed(xid, str(e).replace("Press Make covers again.", "Try again.").replace("Make covers again once it has finished.", "Try again once it has finished."))
            except Exception as e:  # noqa: BLE001 - a job never dies without saying why
                with (root() / "errors.log").open("a", encoding="utf-8") as f:
                    f.write(f"\n{cc.now()}\n{traceback.format_exc()}")
                _failed(xid, f"Something went wrong ({type(e).__name__}). The details are in Carousel Engine/errors.log.")
    finally:
        stopping.listen(False)


def _failed(xid: str, why: str) -> None:
    try:
        x = get(xid)
    except CarouselProblem:                              # deleted meanwhile
        return
    has = x.get("topics") or x.get("versions") or x.get("moments")
    _update(xid, status="ready" if has else "failed", message=("That wasn't finished. " if has else "") + why, trouble=True)


def _back(xid: str, why: str) -> None:
    try:
        x = get(xid)
    except CarouselProblem:
        return
    has = x.get("topics") or x.get("versions") or x.get("moments")
    _update(xid, status="ready" if has else "failed", message=why + (" Everything is as it was." if has else " Press Try again to start over."), trouble=False)


def stop() -> dict:
    with _lock:
        waiting = [xid for xid, _ in _queue]
        _queue.clear()
        for xid in waiting:
            _back(xid, "Stopped before it started.")
        if _worker["at"]:
            stopping.ask(KIND)
    return status()


def recover() -> None:
    """At start-up: what this console was doing when it closed stopped with it."""
    if _path().exists():
        for x in _everything(load()):
            if x["status"] in ("working", "waiting"):
                _back(x["id"], "It stopped when Podcast Brain was closed.")


def _say(xid: str, message: str) -> None:
    stopping.check()
    _update(xid, message=message)


# ------------------------------------------------------------------ 1. a video

def add(link: str, *, kind: str = "youtube", size: str = "clip", guest: str = "", direction: str = "", background: bool = True) -> dict:
    """A link pasted on the page. kind: youtube or drive. size: clip or whole. A Drive folder brings in every video in it."""
    from . import clip_drive
    if kind not in ("youtube", "drive") or size not in ("clip", "whole"):
        raise CarouselProblem("Choose YouTube or Google Drive, and Clip or Whole podcast.")
    guest = cc.clean_name(guest) if (guest or "").strip() else ""
    if kind == "youtube":
        from . import carousels_setup
        if not carousels_setup.allowed():
            raise CarouselProblem("Podcast Brain hasn't been allowed to open YouTube on this computer yet. Press Allow under Set up this computer first.")
        try:
            todo = [(youtube.parse(link), "")]
        except youtube.YouTubeProblem as e:
            raise CarouselProblem(str(e))
    else:
        if "youtu" in (link or ""):
            raise CarouselProblem("That is a YouTube link. Switch to YouTube link first.")
        what, fid = clip_drive.parse(link)
        todo = clip_drive.list_folder(fid) if what == "folder" else [(fid, "")]
        if not todo:
            raise CarouselProblem("There are no video files in that folder.")
    new = []
    with _lock:
        st = load()
        for vid, name in todo:
            known = next((s for s in st["sources"] if s.get("hidden") and (s["kind"], s["video"]) == (kind, vid)), None)
            if known:                                    # read before for a compilation: what is said is there already
                known.update(hidden=False, words_only=False, size=size, direction=_line(direction, 300), added_at=cc.now(), **({"guest": guest, "guest_typed": True} if guest else {}))
                st["sources"].remove(known)
                new.append(known)
                continue
            if any((s["kind"], s["video"], s["size"]) == (kind, vid, size) for s in st["sources"]):
                continue
            new.append({"id": "s" + uuid.uuid4().hex[:8], "kind": kind, "video": vid, "size": size, "title": Path(name).stem if name else "", "guest": guest, "guest_typed": bool(guest),
                        "direction": " ".join((direction or "").split())[:300], "added_at": cc.now(), "status": "new", "message": "", "topics": [], "stills": {}, "seconds": 0})
        if not new:
            raise CarouselProblem("That video is already on the page. Look for it under Videos.")
        st["sources"] = new + st["sources"]
        save(st)
    for s in new:
        _enter(s["id"], "Opening the video…", _read, background=background)
    return status()


def again(sid: str, *, pictures_too: bool = False, background: bool = True) -> dict:
    """Go on where it stopped. pictures_too: throw the pictures away and take new ones."""
    s = get(sid)
    if pictures_too:
        if s["status"] in ("working", "waiting"):
            raise CarouselProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
        _drop_pictures(sid)
        shutil.rmtree(_work(sid) / "looked", ignore_errors=True)
        s = get(sid)
    _enter(sid, "Opening the video…" if not _seen(s) else "Reading what is said…", _read, background=background)
    return status()


def _read(sid: str) -> None:
    s, d = get(sid), _work(sid)
    _update(sid, trouble=False, faces=[])
    if s["kind"] == "youtube":
        _read_youtube(sid, d)
    else:
        _read_drive(sid, d)
    if any("explain" not in t for t in get(sid)["topics"]):
        _say(sid, "Claude is checking which topics would work as an explainer…")
        try:
            _explainers(sid)
        except cc.CoverProblem:
            pass
    _mockups(sid)
    s = get(sid)
    n = len(s["topics"])
    few = "" if (s["stills"].get("host") and s["stills"].get("guest")) else " It didn't find good pictures of both people, so some slides will have only the drawing."
    soft = [x["was"] for v in s["stills"].values() for x in v if x.get("was")]
    if soft and s["kind"] == "youtube":
        few += f" YouTube gave {len(soft)} of the {sum(map(len, s['stills'].values()))} pictures only in {max(soft)}p, so they were enlarged. Take new pictures later if they look soft."
    if s["topics"] and all("explain" in t for t in s["topics"]):
        good = sum(bool(t["explain"]["fits"]) for t in s["topics"])
        few = (f" {good} would work well as an explainer." if good else " None of them explains something step by step or teaches a lesson, so none is recommended as an explainer.") + few
    _update(sid, status="ready", message=f"{n} topic{'' if n == 1 else 's'} found. Pick the ones you like.{few}", trouble=False)


def _seen(s: dict) -> bool:
    """There are pictures of somebody, and those from YouTube are 1080p, or were enlarged to it (older ones were not)."""
    some = [x for v in (s.get("stills") or {}).values() for x in v]
    return bool(some) and (s["kind"] != "youtube" or all(max(x.get("size") or [0]) >= pictures.FULL for x in some))


def _drop_pictures(sid: str) -> None:
    """Every still of this video goes. What was drawn with them stays as it is."""
    d = _work(sid)
    for v in (get(sid).get("stills") or {}).values():
        for x in v:
            for f in (x["file"], x["cut"]):
                (d / f).unlink(missing_ok=True)
    _update(sid, stills={})


def _both(sid: str, look) -> None:
    """The topics (Claude) and the pictures (this computer) at the same time: neither needs the other."""
    with concurrent.futures.ThreadPoolExecutor(1, **stopping.helpers()) as ex:
        s = get(sid)
        found = None if s.get("topics") or s.get("hidden") else ex.submit(_topics, sid, s.get("direction") or "")
        try:
            if look and not _seen(s):
                _drop_pictures(sid)
                got = look()
                known = got.pop("known", "")
                _update(sid, stills=got, **({"guest": known} if known and not get(sid).get("guest") else {}))
        except BaseException:
            if found and not found.done() and not stopping.asked():
                concurrent.futures.wait([found])
            raise
        if found:
            if not found.done():
                _say(sid, "Claude is choosing the topics and trying each one from several angles…")
            found.result()


def _keep_words(sid: str, d: Path, said: list[dict]) -> None:
    (d / "transcript.json").write_text(json.dumps(said, ensure_ascii=False), encoding="utf-8")


def _read_youtube(sid: str, d: Path) -> None:
    s = get(sid)
    if (_seen(s) or s.get("words_only")) and _transcript(sid):
        return _both(sid, None)
    with youtube.Window(s["video"], root() / "work" / "YouTube window", lambda text: _say(sid, text)) as w:
        _update(sid, title=w.info.get("title") or "YouTube video", channel=w.info.get("channel") or "", seconds=float(w.info.get("seconds") or 0))
        if not _transcript(sid):
            _say(sid, "Reading what is said in the video…")
            said = w.transcript()
            if not said:
                raise CarouselProblem("YouTube has no transcript for this video. Use its Google Drive link instead: Podcast Brain then writes down what is said itself.")
            _keep_words(sid, d, said)
        small = d / "looked"

        def look():
            frames = pictures.from_window(w, small, s["size"], lambda k, n: _say(sid, f"Taking pictures from the video ({k + 1} of {n})." + ("" if get(sid)["topics"] else " Claude is choosing the topics meanwhile…")))
            _say(sid, "Choosing the best pictures of both, in 1080p, where they hold still…")
            got = pictures.find(frames, lambda t, f: w.still(t, f, 1080), d, height=1080, host_there=not s.get("host_absent"), burst=w.burst)
            if w.lost and not (got["host"] or got["guest"]):
                raise CarouselProblem("YouTube's player kept getting stuck, so there are no pictures yet. Press Try again: it goes on where it stopped, and the topics are kept. If it happens again, check that nothing on this computer is downloading.")
            return got
        _both(sid, None if s.get("words_only") else look)
        shutil.rmtree(small, ignore_errors=True)


def _read_drive(sid: str, d: Path) -> None:
    s = get(sid)
    if (_seen(s) or s.get("words_only")) and _transcript(sid):
        return _both(sid, None)
    video = next(iter(d.glob("video.*")), None) or _download(sid, s["video"], d)
    _update(sid, seconds=cc.seconds_of(video))
    if not _transcript(sid):
        while cc.busy():                                 # one transcriber at a time: two would fill the graphics card
            _say(sid, "Waiting for Clip covers to finish…")
            stopping.sleep(5)
        _say(sid, "Writing down what is said, on this computer…")

        def heard(x: dict) -> None:
            if x.get("stage") == "listen" and x.get("total"):
                _say(sid, f"Writing down what is said, on this computer ({min(99, round(100 * float(x.get('done') or 0) / float(x['total'])))}%)…")
        said = cc.transcribe(video, d, heard)
        if not said:
            raise CarouselProblem("Nobody is heard speaking in this video.")
        _keep_words(sid, d, said)

    def look():
        _say(sid, "Taking pictures from the video. Claude is choosing the topics meanwhile…")
        small = d / "looked"
        frames = faces._frames(video, small)
        got = pictures.find(frames, lambda t, f: faces._grab(video, t, f), d, height=faces._height(video), host_there=not s.get("host_absent"), burst=pictures.burst_of(video))
        shutil.rmtree(small, ignore_errors=True)
        return got
    _both(sid, None if s.get("words_only") else look)
    video.unlink(missing_ok=True)                        # the original is on Drive


def _download(sid: str, fid: str, d: Path) -> Path:
    from . import drive
    job = f"carousel-{sid}"
    with drive._jobs_lock:
        drive._jobs[job] = {"job_id": job, "episode_id": "carousels", "kind": "VIDEO", "link": "", "file_id": fid, "status": "downloading", "bytes": 0, "total": None, "message": "",
                            "started_at": drive._now(), "result": None, "retries": 0}
    done = threading.Event()

    def watch():
        while not done.wait(1):
            j = drive.job(job) or {}
            if stopping.asked(KIND):
                drive.cancel(job)
            if j.get("total"):
                _update(sid, message=f"Downloading from Google Drive ({round(100 * (j.get('bytes') or 0) / j['total'])}%)…")
    _say(sid, "Downloading from Google Drive…")
    threading.Thread(target=watch, daemon=True).start()
    try:
        part, name = drive._download(job, fid)
    except drive.ImportCancelled:
        raise stopping.Stopped
    except drive.ImportProblem as e:
        raise CarouselProblem(str(e).replace("press Import again later", "press Try again later"))
    finally:
        done.set()
        with drive._jobs_lock:
            drive._jobs.pop(job, None)
    if not drive.ffprobe(part):
        part.unlink(missing_ok=True)
        raise CarouselProblem(f"{name} isn't a video this computer can read.")
    dest = d / f"video{Path(name).suffix.lower() or '.mp4'}"
    shutil.move(str(part), dest)
    if not get(sid).get("title"):
        _update(sid, title=Path(name).stem)
    return dest


def this_is_host(sid: str, face: int | None, *, background: bool = True) -> dict:
    """The team clicked on the host's face. It is remembered here and for Clip covers. None: not in this video."""
    s, f = get(sid), _work(sid) / "who.json"
    if s["status"] != "asking" or not f.exists():
        raise CarouselProblem("That question was already answered.")
    if face is None:
        _update(sid, status="new", host_absent=True)
    else:
        people = json.loads(f.read_text(encoding="utf-8"))
        if not 0 <= face < len(people):
            raise CarouselProblem("Click on one of the faces.")
        faces.remember(cc.host(), people[face])
        _update(sid, status="new")
    return again(sid, background=background)


# ------------------------------------------------------------------ topics

def _folder(name: str) -> Path:
    d = _work(name)
    (d / "rules.md").write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
    return d


def _guest_line(s: dict) -> str:
    return f"the guest is {s['guest']}" if s.get("guest") else "the guest answers"


def _text(said: list[dict]) -> str:
    return cc.transcript_text({"transcript": said}) + "\n"


def _topics(sid: str, direction: str) -> None:
    """Every strong topic, each with several angles. What is on the list already stays there."""
    s, said = get(sid), _transcript(sid)
    d = _folder(f"{sid}/topics")
    steer = prompts.DIRECTION.format(asked=direction) + "Give only topics that fit it, or that can be steered there truthfully.\n" if direction else ""
    have = "These are on the editor's list already, so don't give them again:\n" + "\n".join(f"- {t['name']}: {t['point']}" for t in s["topics"]) + "\n" if s["topics"] else ""
    end = said[-1]["end"] if said else 0
    whole = s["size"] == "whole" and end > PART_S * 1.4
    fill = dict(host=cc.host(), guest=_guest_line(s), angles=prompts.ANGLES, lists=prompts.LIST_IDEA, steer=steer, have=have, learned=learning.for_prompt("topics", "texts", b=book()))

    def read(name: str, some: list[dict], part: str) -> list[dict]:
        (d / name).write_text(_text(some), encoding="utf-8")
        text = prompts.TOPICS.format(what="a part of an episode" if whole else "a clip" if s["size"] == "clip" else "an episode", file=name, part=part, many=MANY["whole" if whole else "clip"], **fill)
        good, bad = check_topics(cc._json(cc._ask(d, text)), some)
        if bad and len(good) < 2:
            more, _ = check_topics(cc._json(cc._ask(d, text + "\n\nAn earlier answer was refused for this, so avoid it:\n" + "\n".join(f"- {b}" for b in bad[:12]))), some)
            good += [t for t in more if cc.plain(t["name"]) not in {cc.plain(x["name"]) for x in good}]
        return good
    if whole:
        parts, a = [], 0.0
        while a < end - OVERLAP_S:
            parts.append([t for t in said if a - OVERLAP_S <= t["start"] < a + PART_S])
            a += PART_S
        parts = [p for p in parts if p]
        (d / "transcript.txt").write_text(_text(said), encoding="utf-8")
        with concurrent.futures.ThreadPoolExecutor(READERS + 1, **stopping.helpers()) as ex:
            packs = ex.submit(lambda: check_topics(cc._json(cc._ask(d, prompts.LISTS.format(**{k: v for k, v in fill.items()}))), said)[0])
            found = [t for got in ex.map(lambda x: read(f"part_{x[0]}.txt", x[1], f" (it is part {x[0]} of {len(parts)} of one episode)"), enumerate(parts, 1)) for t in got]
            packs = [t for t in packs.result() if t["kind"] == "list"]
        found = [t for t in found if t["kind"] == "point"]           # a reader of one part can't see a whole list
        if len(parts) > 1 and len(found) > 1:
            (d / "found.json").write_text(json.dumps([{k: v for k, v in t.items() if k != "id"} for t in found], ensure_ascii=False, indent=1), encoding="utf-8")
            merged, _ = check_topics(cc._json(cc._ask(d, prompts.MERGE.format(host=cc.host(), most=MOST_TOPICS))), said)
            found = merged or found
        found = packs + found
    else:
        found = read("transcript.txt", said, "")
    if not found:
        raise CarouselProblem("Claude found nothing in this video that fits that direction and is really said there." if direction else "Claude found no topic in this video that is strong enough for a carousel.")
    found = sorted(found, key=lambda t: -t["score"])[:MOST_TOPICS]
    for t in found:
        t["asked"] = direction
    with _lock:
        st = load()
        x = _find(st, sid)
        x["topics"] = found + x["topics"] if direction and x["topics"] else x["topics"] + found
        save(st)
    try:
        _explainers(sid)
    except cc.CoverProblem:                              # the topics are there; the page has a button to look again
        pass


# ------------------------------------------------------------------ which topics would work as an explainer


def _explainers(sid: str) -> None:
    """Looks at every topic it hasn't looked at yet. Kept on the topic: {"fits", "why"}, and for one that fits its steps and the words for the mockup."""
    s, said, d = get(sid), _transcript(sid), _work(f"{sid}/explainers")
    new = [t for t in s["topics"] if "explain" not in t]
    got: dict[str, dict] = {}
    if new:
        (d / "transcript.txt").write_text(_text(said), encoding="utf-8")
        (d / "topics.json").write_text(json.dumps([{**{k: t[k] for k in ("id", "name", "point")}, "from": cc._clock(t["start"]), "to": cc._clock(t["end"]), **({"items": [{"text": x["text"], "at": cc._clock(x["at"])} for x in t["items"]]} if t.get("items") else {})} for t in new], ensure_ascii=False, indent=1), encoding="utf-8")
        raw = cc._json(cc._ask(d, explainer.FIT.format(host=cc.host())))
        by = {x.get("id"): x for x in (raw.get("topics") if isinstance(raw, dict) else None) or [] if isinstance(x, dict)}
        got.update({t["id"]: check_explainable(by[t["id"]], said) for t in new if t["id"] in by})
    with _lock:
        st = load()
        for t in _find(st, sid)["topics"]:
            if t["id"] in got:
                t["explain"] = got[t["id"]]
        save(st)


def check_explainable(x: dict, said: list[dict]) -> dict:
    """Claude's verdict on one topic. "It fits" only stands when at least three steps and something to do are really said in the video."""
    why = _line(x.get("why"), 200)
    if x.get("fits") is not True:
        return {"fits": False, "why": why or "It isn't explained step by step in the video."}

    def real(p) -> dict | None:
        ok = isinstance(p, dict) and _line(p.get("text")) and _line(p.get("from"), 600) and _said(_line(p["from"], 600), said, None)
        return {"text": _line(p["text"], 160), "from": _line(p["from"], 600)} if ok else None
    steps = [p for p in map(real, x.get("steps") if isinstance(x.get("steps"), list) else []) if p]
    if len({p["from"] for p in steps}) < 3 or not real(x.get("do")):
        return {"fits": False, "why": "Too little of the explanation is really said in the video."}
    kind, lesson = x["kind"] if x.get("kind") in ("lesson", "lessons") else "how", _line(x.get("lesson"), 240)
    if kind != "how" and not lesson:
        return {"fits": False, "why": "It is a story, but no lesson for the viewer was found in it."}
    inside = x.get("inside") if isinstance(x.get("inside"), dict) else {}
    cover, head, body = _clean_lines(x.get("cover")), _clean_lines(inside.get("lines"), False), _body(inside.get("body"))
    if kind == "lessons":                                # the number on slide 1 is the number of lessons that are really there
        steps = steps[:7]
        for v in cover:
            v["text"] = re.sub(r"\b\d+\b", str(len(steps)), v["text"], count=1)
        if str(len(steps)) not in " ".join(v["text"] for v in cover):
            cover = []
    if text_problem(cover) or text_problem(head) or not body or _body_problem(body):
        cover, head, body = [], [], []                   # recommended all the same, only without a mockup
    turn = x.get("turn") if isinstance(x.get("turn"), dict) and kind != "lessons" else {}
    turn = {k: _line(turn.get(k), 120) for k in ("surprise", "ending")}
    return {"fits": True, "kind": kind, "turn": turn if all(turn.values()) else None, "who": "host" if x.get("who") == "host" else "guest", "lesson": lesson if kind != "how" else "", "why": why, "steps": steps if kind == "lessons" else steps[:6], "do": real(x["do"]), "cover": cover, "inside": {"lines": head, "body": body}}


def _look_at_pictures(sid: str) -> None:
    """Claude looks once at every new picture. A measurement can't tell closed eyes from open ones: lashes and glasses fool it. Kept on the picture: "weak", why, or empty."""
    s = get(sid)
    new = {w: v for w, v in (s.get("stills") or {}).items() if any("weak" not in x for x in v or [])}
    if not new:
        return
    d = _work(f"{sid}/faces")
    for w, v in new.items():
        pictures.sheet(v, _work(sid), d / f"{w}.jpg", 3, 640, 480)
    try:
        raw = cc._json(cc._ask(d, pictures.LOOKS.format(names=" and ".join(f"{w}.jpg" for w in new))))
    except cc.CoverProblem:                              # looked at again the next time
        return
    weak = raw.get("weak") if isinstance(raw, dict) and isinstance(raw.get("weak"), dict) else None
    if weak is None:
        return
    with _lock:
        st = load()
        for w in new:
            for x in _find(st, sid)["stills"].get(w) or []:
                x["weak"] = _line(weak.get(x["id"]), 80)
        save(st)


def _mock(sid: str, tid: str) -> Path:
    return root() / "work" / sid / "mockups" / f"{tid}.jpg"


def _mockups(sid: str) -> None:
    """Small pictures of how the recommended ones would look, from the pictures there are now."""
    _look_at_pictures(sid)
    s = get(sid)
    use = pictures.usable(s["stills"])
    for t in s["topics"]:
        if (t.get("explain") or {}).get("fits") and t["explain"]["cover"]:
            stills = _stills(s)
            try:
                explainer.mockup(t, {w: [stills[x["id"]] for x in use.get(w) or []] for w in ("host", "guest")}, _names(s), _mock(sid, t["id"]))
            except OSError:                              # a picture is gone: it is recommended all the same
                pass


def find_explainers(sid: str, *, afresh: bool = False, background: bool = True) -> dict:
    """For topics found before the console knew explainers. afresh: look at every topic again."""
    if not get(sid)["topics"]:
        raise CarouselProblem("There are no topics yet.")

    def job(x):
        if afresh:
            with _lock:
                st = load()
                for t in _find(st, x)["topics"]:
                    t["explain_was"] = t.pop("explain", None)
                save(st)
        try:
            _explainers(x)
        finally:                                         # stopped or failed: what was known before stays known
            with _lock:
                st = load()
                for t in _find(st, x)["topics"]:
                    was = t.pop("explain_was", None)
                    if was and "explain" not in t:
                        t["explain"] = was
                save(st)
        _mockups(x)
        n = sum(bool((t.get("explain") or {}).get("fits")) and not t.get("dropped") for t in get(x)["topics"])
        _update(x, status="ready", trouble=False, message=f"{n} topic{'' if n == 1 else 's'} would work well as an explainer." if n else "None of these topics explains something step by step or teaches a lesson, so none is recommended as an explainer.")
    _enter(sid, "Claude is checking which topics would work as an explainer…", job, background=background)
    return status()


def _line(v, most: int = 240) -> str:
    return " ".join(str(v or "").split())[:most]


def _clean_lines(v, must: bool = True) -> list[dict]:
    """The main text in a known shape: [{"text", "yellow"}]. must: something in it is yellow."""
    out = []
    for x in v if isinstance(v, list) else [v]:
        x = x if isinstance(x, dict) else {"text": x}
        if _line(x.get("text")):
            out.append({"text": _line(x["text"], 60), "yellow": bool(x.get("yellow"))})
    if must and out and not any(x["yellow"] for x in out):
        out[-1]["yellow"] = True
    return out[:4]


def text_problem(lines: list[dict]) -> str:
    if not lines:
        return "there is no main text."
    if any(cc.DEVA.search(x["text"]) for x in lines):
        return "the main text must be in English."
    long = next((x["text"] for x in lines if len(x["text"]) > LETTERS), "")
    if long:
        return f"\"{long}\" is too long for one line. Break it, or say it shorter: 24 letters a line."
    return "" if len(lines) <= 3 else "at most 3 lines of main text."


def _body(v) -> list[str]:
    """The sentences on an explainer slide: one string for a paragraph. At most one part is starred."""
    out, seen = [], False
    for p in v if isinstance(v, list) else [v]:
        p = _line(p, 300)
        if p.count("*") != 2 or seen:
            p = p.replace("*", "")
        seen = seen or "*" in p
        if p:
            out.append(p)
    return out[:3]


def _body_problem(body: list[str]) -> str:
    if any(cc.DEVA.search(p) for p in body):
        return "the sentences must be in English."
    n = len(" ".join(body).split())
    return f"{n} words of sentences are too many: at most 32." if n > 40 or len(body) > 2 else ""


def _block(b) -> tuple[dict | None, str]:
    """The list, comparison or question on an explainer slide, and what is wrong with it."""
    if not isinstance(b, dict) or not b.get("kind"):
        return None, ""
    kind, side = b["kind"], lambda s: b[s] if isinstance(b.get(s), dict) else {}
    if kind == "list":
        got = {"kind": kind, "items": [_line(x, 80) for x in b.get("items") or [] if _line(x)] if isinstance(b.get("items"), list) else []}
        if not 2 <= len(got["items"]) <= 4 or any(len(x) > 42 for x in got["items"]):
            return None, "a list has 2 to 4 items of at most 34 letters."
    elif kind == "compare":
        got = {"kind": kind, **{s: {"big": _line(side(s).get("big"), 40), "small": _line(side(s).get("small"), 90)} for s in ("left", "right")}}
        if any(not got[s]["big"] or not got[s]["small"] or len(got[s]["big"]) > 14 or len(got[s]["small"]) > 60 for s in ("left", "right")):
            return None, "a compare has left and right, each with a big text of at most 10 letters and a small one of at most 45."
    elif kind == "ask":
        got = {"kind": kind, "text": _line(b.get("text"), 120).replace("*", "")}
        if not got["text"] or len(got["text"]) > 70:
            return None, "an ask has one question of at most 45 letters."
    else:
        return None, f"\"{_line(kind, 20)}\" isn't a kind of block: list, compare or ask."
    return (None, "the block must be in English.") if any(cc.DEVA.search(t) for t in explainer.texts_of(got)) else (got, "")


PUNJABI = set("mainu mainnu menu tainu tenu sanu saanu tuhanu tuhaanu assi asi asin tussi tusi tusin jado jadon kado kadon hunda hundi hunde lagda lagdi karda kardi karde kita kitta kehnda kehnde ohna ehna sadda sadde tuhada tuhade itthe otthe kithe".split()) - {"menu"}


def _quote(q, said: list[dict], near: tuple | None = None) -> tuple[dict | None, str]:
    """(the quote in a known shape, or None), and what is wrong with it."""
    if not isinstance(q, dict) or not _line(q.get("words")):
        return None, ""
    got = {"who": "host" if q.get("who") == "host" else "guest", "words": _line(q["words"], 260), "english": _line(q.get("english")), "from": _line(q.get("from"), 500)}
    if cc.DEVA.search(got["words"]) or cc.DEVA.search(got["english"]):
        return None, f"the quote \"{got['words'][:60]}\" must be in Roman letters, and its meaning in English."
    if PUNJABI & {w.strip(".,!?…\"'“”").lower() for w in got["words"].split()}:
        return None, f"the quote \"{got['words'][:60]}\" is in Punjabi. Translate it into simple Hindi in Roman letters, or into English."
    if len(got["words"].split()) > 26:
        return None, f"the quote \"{got['words'][:40]}…\" is too long: at most 16 words."
    if not got["from"] or not _said(got["from"], said, near):
        return None, f"the quote \"{got['words'][:60]}\": its \"from\" isn't in the transcript. Copy one unbroken piece letter for letter."
    if difflib.SequenceMatcher(None, got["english"].lower().split(), got["words"].lower().split(), autojunk=False).ratio() >= 0.6 or _bare(got["english"]) == _bare(got["words"]):
        got["english"] = ""                              # said in English: once is enough
    got["words"] = _whole(_marked(got["words"], got["from"]))
    return got, ""


HINDI = set("hai hain hoon hun ka ki ke ko mein nahi nahin toh bhi kya kyun aur yeh ye woh wo tha thi raha rahe rahi karo karna karta karte apna apne apni mujhe mera mere meri tum aap hum yaar matlab lekin agar jab tab kuch sab bahut".split())


def _story(x) -> str:
    """The sentence under the main text, without a label or quotation marks."""
    t = re.sub(r"^(the )?(takeaway|story)\s*[:–—-]\s*", "", _line(x, 140), flags=re.I).strip("“”\" ")
    return _whole(t[:1].upper() + t[1:]) if t else ""


def story_problem(t: str, lines: list[dict]) -> str:
    """What is wrong with it: rule 21."""
    if not t:
        return "it has no story. Tell in at most 16 words what really happened or was said that shows its main text."
    if cc.DEVA.search(t) or HINDI & {w.strip(".,!?…\"'“”").lower() for w in t.split()}:
        return f"the story \"{t[:50]}\" must be in English."
    if len(t.split()) > 20:
        return f"the story \"{t[:50]}\" is too long: at most 16 words."
    if difflib.SequenceMatcher(None, _bare(t), _bare(" ".join(v["text"] for v in lines)), autojunk=False).ratio() > 0.8:
        return f"the story \"{t[:50]}\" only repeats the main text. Tell what happened or was said."
    return ""


FILLERS = set("um uh uhm hmm er ah oh like you know i mean so and well just right okay ok yeah the a".split())


def _whole(words: str) -> str:
    """Written like a sentence: a capital first, and an end."""
    words = words[:1].upper() + words[1:].rstrip(" ,;:-–—")
    return words if re.search(r"[.?!…][\"'”’)]*$", words) else words + "."


def _bare(x: str) -> str:
    return "".join(ch for ch in x.lower() if ch.isalnum())


def _marked(words: str, source: str) -> str:
    """The quote with "…" where words that say something were left out of the middle. Shortened without it, it reads as if they had said it that way."""
    mine, theirs = words.split(), [b for b in map(_bare, source.split()) if b]
    at = {}
    for a, b, n in difflib.SequenceMatcher(None, [_bare(x) for x in mine], theirs, autojunk=False).get_matching_blocks():
        at.update({a + k: b + k for k in range(n)})
    for k in range(1, len(mine)):
        if k - 1 in at and k in at and "…" not in mine[k - 1][-1:] + mine[k][:1] and not mine[k - 1].endswith("..."):
            left = theirs[at[k - 1] + 1:at[k]]
            if any(x not in FILLERS and x != theirs[at[k]] for x in left):
                mine[k - 1] = mine[k - 1].rstrip(",;:-–—") + "…"
    return " ".join(mine)


def _said(words: str, said: list[dict], near: tuple | None) -> bool:
    """Whether this is in the transcript: first around the time given, which is quick, then anywhere."""
    places = [[t for t in said if near[0] - 90 <= t["start"] <= near[1] + 90]] if near else []
    return any(p and templates.was_said(words, " ".join(t["text"] for t in p)) for p in [*places, said])


def check_topics(raw, said: list[dict]) -> tuple[list[dict], list[str]]:
    good, bad = [], []
    for t in (raw.get("topics") if isinstance(raw, dict) else None) or []:
        if not isinstance(t, dict) or not _line(t.get("name")):
            continue
        a, b = cc.seconds(t.get("start")), cc.seconds(t.get("end"))
        q, why = _quote(t.get("quote"), said, (a, b) if a is not None and b is not None and b > a else None)
        angles = []
        for x in t.get("angles") or []:
            lines = _clean_lines(x.get("hook") if isinstance(x, dict) else None)
            if isinstance(x, dict) and _line(x.get("name")) and lines and not any(cc.DEVA.search(v["text"]) for v in lines):
                angles.append({"name": _line(x["name"], 40), "hook": [v["text"] for v in lines], "why": _line(x.get("why"), 160)})
        kind, items, asked = "list" if t.get("kind") == "list" else "point", [], 0
        if kind == "list" and q and angles:
            asked = len(t.get("items") or [])
            for x in t.get("items") or []:
                at, src = cc.seconds(x.get("at")) if isinstance(x, dict) else None, _line(x.get("from"), 500) if isinstance(x, dict) else ""
                if src and _line(x.get("text")) and _said(src, said, None if at is None else (at, at)):
                    items.append({"text": _line(x["text"], 120), "at": at or 0, "from": src})
            items = items[:7]
            if len(items) < 3:
                bad.append(f"{_line(t['name'], 60)}: a list needs at least 3 items whose \"from\" is copied letter for letter from the transcript.")
                continue
            for x in angles:                              # the number on slide 1 is the number of items that are really there
                x["hook"] = [re.sub(rf"\b{asked}\b", str(len(items)), h) for h in x["hook"]]
        if not q or not angles:
            bad.append(f"{_line(t['name'], 60)}: " + (why or ("it has no quote." if not q else "it has no angles.")))
            continue
        try:
            score = max(1, min(10, round(float(t.get("score") or 5))))
        except (TypeError, ValueError):
            score = 5
        good.append({"id": "t" + uuid.uuid4().hex[:8], "name": _line(t["name"], 80), "point": _line(t.get("point"), 400), "why": _line(t.get("why")), "start": a or 0, "end": b or (a or 0) + 60,
                     "score": score, "quote": q, "angles": angles[:6], "kind": kind, "items": items, "care": _line(t.get("care"), 240)})
    return good, bad


def more_topics(sid: str, direction: str = "", *, background: bool = True) -> dict:
    """"find me mindset topics": more topics from the same video, in the team's direction."""
    direction = _line(direction, 400)
    s = get(sid)
    if not _transcript(sid):
        raise CarouselProblem("This video hasn't been read yet.")
    if direction:
        _note(f'Asked for more topics from a video. Their direction: "{direction}"', s)

    def job(x):
        had = len(get(x)["topics"])
        _topics(x, direction)
        _mockups(x)
        n = len(get(x)["topics"]) - had
        _update(x, status="ready", message=f"{n} new topic{'' if n == 1 else 's'} found.", trouble=False)
    _enter(sid, "Claude is looking for more topics" + (f": {direction}" if direction else "") + "…", job, background=background)
    return status()


def drop_topic(sid: str, tid: str, back: bool = False) -> dict:
    """Not for us: put away, and learned from. It can be brought back."""
    with _lock:
        st = load()
        s = _find(st, sid)
        t = _topic(s, tid)
        t["dropped"] = not back
        save(st)
    if not back:
        _note(f"Said no to the topic \"{t['name']}\" ({t['point']})", s)
    return status()


def _topic(s: dict, tid: str) -> dict:
    t = next((t for t in s.get("topics") or [] if t["id"] == tid), None)
    if not t:
        raise CarouselProblem("That topic isn't on the list any more.")
    return t


def set_guest(sid: str, name: str) -> dict:
    """Who the guest is. The name goes on every slide made from this video, and their folder is called that."""
    name = cc.clean_name(name)
    with _lock:
        if (busy() or {}).get("id") in {sid, *(c["id"] for c in load()["carousels"] if c["source"] == sid)}:
            raise CarouselProblem("It is still busy with this video. Try again when it has finished.")
        _update(sid, guest=name, guest_typed=True)
        for c in [c for c in load()["carousels"] if c["source"] == sid and c.get("versions")]:
            v = _shown(c)
            _paint(c["id"], v["slides"], v["n"])
            _file_away(c["id"])
    return status()


# ------------------------------------------------------------------ 2. a carousel

def make(sid: str, tid: str, *, angle: int | None = 0, direction: str = "", explained: bool = False, background: bool = True) -> dict:
    """The team saw the topic and its directions, and picked: one of the angles, or a direction of their own."""
    direction = _line(direction, 600)
    with _lock:
        st = load()
        s = _find(st, sid)
        t = _topic(s, tid)
        fit = t.get("explain") or {}
        if direction:
            way = None
        elif explained and fit.get("cover") and not angle:      # another direction than the first was picked: then that one
            way = {"name": "Explainer", "hook": [x["text"] for x in fit["cover"]], "why": fit["why"]}
        else:
            way = t["angles"][angle if angle is not None and 0 <= angle < len(t["angles"]) else 0]
        c = _new(st, s, t, way, direction, explained)
        save(st)
    others = ", ".join(a["name"] for a in t["angles"] if a is not way)
    _note(f"Picked the topic \"{t['name']}\"" + (" as an explainer" if explained else "") + (f" with their own direction: \"{direction}\"" if direction else f" in the direction \"{way['name']}\": \"{' '.join(way['hook'])}\". Passed over: {others}"), s)
    _enter(c["id"], "Claude is writing the slides…", _make, background=background)
    return status()


def _new(st: dict, s: dict, t: dict, way: dict | None, direction: str, explained: bool) -> dict:
    c = {"id": "c" + uuid.uuid4().hex[:8], "source": s["id"], "topic": t["id"], "title": t["name"] + (", explained" if explained else ""), "angle": way, "direction": direction, "made_at": cc.now(), "status": "new",
         "message": "", "versions": [], "shown": 0, "ways": [], "draft": None, "folder": "", "explainer": explained}
    st["carousels"].insert(0, c)
    return c


def explain(cid: str, *, background: bool = True) -> dict:
    """"Turn into explainer": a new carousel about the same topic. The one it comes from stays as it is."""
    with _lock:
        old = _open(cid)
        if old.get("explainer"):
            raise CarouselProblem("This one is an explainer already.")
        st = load()
        s = _find(st, old["source"])
        t = _topic(s, old["topic"])
        fit = t.get("explain") or {}
        way = {"name": "Explainer", "hook": [x["text"] for x in fit["cover"]], "why": fit["why"]} if fit.get("cover") else old.get("angle")
        c = _new(st, s, t, way, old.get("direction") or "", True)
        save(st)
    _note(f"Turned a carousel into an explainer. Slide 1 was \"{_words(_shown(old)['slides'][0])}\"", old)
    _enter(c["id"], "Claude is writing the explainer…", _make, background=background)
    return status()


def make_again(cid: str, *, background: bool = True) -> dict:
    _enter(cid, "Claude is writing the slides…", _make, background=background)
    return status()


def _desk(c: dict) -> tuple[dict, dict, Path]:
    """The folder Claude works in for one carousel: the rules, what is said, the stills."""
    if c.get("compile"):
        return _compile().desk(c)
    _look_at_pictures(c["source"])
    s = get(c["source"])
    d, use = _folder(c["id"]), pictures.usable(s["stills"])
    (d / "transcript.txt").write_text(f"# {s['title']}\n" + _text(_transcript(s["id"])), encoding="utf-8")
    for who in ("host", "guest"):
        if s["stills"].get(who):
            pictures.sheet(use[who], _work(s["id"]), d / f"{who}.jpg")
    return s, _topic(s, c["topic"]), d


def _used_pictures(cid: str) -> str:
    """What the newest other carousels show, so that no idea comes back in every one."""
    others = [c for c in sorted(load()["carousels"], key=lambda c: c.get("made_at") or "", reverse=True) if c["id"] != cid and c.get("visual")][:12]
    return "\n  The pictures of the newest other carousels. Yours is a different one:\n" + "\n".join(f"    - {_line(c['visual'], 160)}" for c in others) if others else ""


def _slides_rules(s: dict, cid: str) -> str:
    text = prompts.SLIDES.format(host=cc.host(), picture=prompts.PICTURE + _used_pictures(cid), things="\n".join(f"    {k}: {v}" for k, v in drawing.THINGS.items()))
    missing = [w for w in ("host", "guest") if not s["stills"].get(w)]
    return text + ("\n- There are no pictures of the " + " or the ".join(missing) + ": never put them in show." if missing else "")


def _check(c: dict, raw, s: dict, said: list[dict], items: list | None) -> tuple[list[dict], list[str]]:
    return check_explainer(raw, s, said, c.get("lessons") or 0) if c.get("explainer") else check_slides(raw, s, said, items)


def _explainer_text(s: dict, t: dict, direction: str, angle: dict | None) -> str:
    fit = t.get("explain") or {}
    many = len(fit["steps"]) if fit.get("kind") == "lessons" else 0
    chain = ("The lessons in the video, and what to do with them:\n" if many else "The story in the video, moment by moment, and what to do with it:\n" if fit.get("lesson") else "The explanation in the video, step by step:\n") + "\n".join(f"{k}. {p['text']} (said: {p['from']})" for k, p in enumerate([*fit["steps"], fit["do"]], 1)) + "\n" if fit.get("fits") else ""
    if t.get("items") and not many:
        chain += "It was found as a list. Don't write a list: find what connects these and explain that.\n" + "\n".join(f"- {x['text']}" for x in t["items"]) + "\n"
    text = explainer.WRITE.format(
        host=cc.host(), guest=s.get("guest") or "their name isn't known, so never write one", guest_says=s.get("guest") or "The guest", start=cc._clock(t["start"]), end=cc._clock(t["end"]), topic=t["name"], point=t["point"], chain=chain, turn=explainer.TURN.format(**fit["turn"]) if fit.get("turn") else "", lesson=explainer.LESSONS.format(n=many, total=many + 2, lesson=fit["lesson"]) if many
        else explainer.LESSON.format(lesson=fit["lesson"], who=cc.host() if fit.get("who") == "host" else s.get("guest") or "the guest") if fit.get("lesson") else "",
        angle=f"\"{' / '.join(angle['hook'])}\"" if angle else "what the editor's direction asks for", direction=prompts.DIRECTION.format(asked=direction) if direction else "",
        things="\n".join(f"    {k}: {v}" for k, v in drawing.THINGS.items()), learned=learning.for_prompt("texts", "pictures", "design", b=book()))
    missing = [w for w in ("host", "guest") if not s["stills"].get(w)]
    return text + ("\nThere are no pictures of the " + " or the ".join(missing) + ": never put them in show." if missing else "")


def _ask_slides(c: dict, s: dict, t: dict, d: Path, head: str, direction: str, angle: dict | None) -> dict:
    if c.get("compile"):
        return _compile().ask_slides(c, d, direction, again=bool(head))
    said, items = _transcript(s["id"]), t.get("items") or []
    text = head + _explainer_text(s, t, direction, angle) if c.get("explainer") else head + prompts.WRITE.format(
        host=cc.host(), guest=s.get("guest") or "their name isn't known, so never write one", start=cc._clock(t["start"]), end=cc._clock(t["end"]), topic=t["name"], point=t["point"],
        angle=f"{angle['name']}: \"{' / '.join(angle['hook'])}\"" if angle else "the one the editor's direction asks for", direction=prompts.DIRECTION.format(asked=direction) if direction else "",
        items=prompts.ITEMS.format(items="\n".join(f"{k}. {x['text']} ({cc._clock(x['at'])}: {x['from']})" for k, x in enumerate(items, 1)), n=len(items), total=len(items) + 2) if items else "",
        slides=_slides_rules(s, c["id"]), learned=learning.for_prompt("texts", "pictures", "design", b=book()))
    raw = cc._json(cc._ask(d, text))
    slides, bad = _check(c, raw, s, said, items)
    for _ in range(2):
        if not bad:
            break
        _say(c["id"], "Claude is putting a few things right…")
        raw = cc._json(cc._ask(d, text + "\n\nYour last answer was:\n```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```\nThe console checked it. Put this right and give the whole answer again:\n"
                               + "\n".join(f"- {b}" for b in bad)))
        slides, bad = _check(c, raw, s, said, items)
    if len(slides) < 4 or c.get("explainer") and bad or any("main text" in b or "slides" in b for b in bad):
        raise CarouselProblem("Claude's slides still broke the rules after two corrections: " + " ".join(bad[:2]) + " Press Try again, or pick another direction.")
    ways = [{"name": _line(w.get("name"), 40), "hook": _line(w.get("hook"), 90), "why": _line(w.get("why"), 160)} for w in raw.get("directions") or [] if isinstance(w, dict) and _line(w.get("name"))][:6]
    return {"slides": slides, "ways": ways, "visual": _line(raw.get("visual"), 300), "note": _line(raw.get("note"), 300)}


def check_slides(raw, s: dict, said: list[dict], items: list | None = None) -> tuple[list[dict], list[str]]:
    """The slides in a known shape, and what Claude has to put right. A quote that nobody said never gets through."""
    raw, out, bad = raw if isinstance(raw, dict) else {}, [], []
    there = {w for w in ("host", "guest") if s["stills"].get(w)}
    known = _figures(" ".join([*(x["text"] for x in said), *(str(v.get("text")) for x in raw.get("slides") or [] if isinstance(x, dict) for v in x.get("lines") or [] if isinstance(v, dict))]))
    for n, x in enumerate(raw.get("slides") or [], 1):
        x = x if isinstance(x, dict) else {}
        lines = _clean_lines(x.get("lines"))
        wrong = text_problem(lines)
        if wrong:
            bad.append(f"Slide {n}: {wrong if 'main text' in wrong else 'in the main text, ' + wrong}")
        q, why = _quote(x.get("quote"), said)
        if why:
            bad.append(f"Slide {n}: {why}")
        elif q and not q["english"] and not _english(q["words"]):
            bad.append(f"Slide {n}: the quote \"{q['words'][:50]}\" needs its meaning in English.")
        inside = 1 < n < len(raw["slides"]) and x.get("key") is not True
        takes = _story(x.get("story")) if inside else ""
        wrong = story_problem(takes, lines) if inside else ""
        if wrong:
            bad.append(f"Slide {n}: {wrong}")
        pieces = []
        for p in [p for p in x.get("pieces") or [] if isinstance(p, dict)][:3]:
            no = drawing.drawable(p)
            if no:
                bad.append(f"Slide {n}: {no}")
                continue
            pieces.append({k: p[k] for k in PIECE if p.get(k) not in (None, "")})
        new = _made_up(pieces, known)
        if new:
            bad.append(f"Slide {n}: in the drawing, {new}")
        show = x.get("show") if x.get("show") in ("both", "host", "guest", "none") else "none"
        show = show if show == "none" or there >= ({"host", "guest"} if show == "both" else {show}) else next(iter(sorted(there)), "none") if show == "both" else "none"
        others = [{"name": _line(o.get("name"), 40), "lines": _clean_lines(o.get("lines"))} for o in x.get("others") or [] if isinstance(o, dict)]
        out.append({"lead": _line(x.get("lead"), 40), "lines": lines, "key": x.get("key") is True, "quote": q, "story": takes, "show": "none" if x.get("key") is True else show,
                    "stills": x.get("stills") if isinstance(x.get("stills"), dict) else {}, "pieces": pieces, "others": [o for o in others if o["name"] and not text_problem(o["lines"])][:4]})
    if items:
        n = len(items)
        if len(out) != n + 2 or [re.sub(r"\D", "", x["lead"]) for x in out[1:-1]] != [str(k) for k in range(1, n + 1)]:
            bad.append(f"This is a list of {n}: {n + 2} slides, and the ones between the first and the last have the leads 1 to {n}.")
        elif str(n) not in re.findall(r"\d+", " ".join(x["text"] for x in out[0]["lines"])):
            bad.append(f"The main text of slide 1 has to say the number {n}.")
    elif not 5 <= len(out) <= 10:
        bad.append(f"Give 6 to 8 slides, not {len(out)}.")
    if out:
        if len(there) == 2:
            out[0]["show"] = "both"
        out[0]["key"] = out[-1]["key"] = False
        if sum(x["key"] for x in out) != 1:
            bad.append("Exactly one of the slides between the first and the last has \"key\": true.")
        if "host" in there and len(out) > 2 and not any(x["show"] in ("host", "both") for x in out[1:]):
            bad.append(f"{cc.host()} has to be on at least one more slide after the first.")
        for x in out:
            x["stills"] = pictures.facing(x, pictures.usable(s["stills"]))
    return out, bad


CRISP = 18                               # words on one explainer slide, the heading with them: "crisp and direct"


def check_explainer(raw, s: dict, said: list[dict], lessons: int = 0) -> tuple[list[dict], list[str]]:
    """As check_slides, for an explainer. No quote stands on it, so what each slide says has to come with the real words behind it."""
    raw, out, bad = raw if isinstance(raw, dict) else {}, [], []
    there = {w for w in ("host", "guest") if s["stills"].get(w)}
    given = [x if isinstance(x, dict) else {} for x in raw.get("slides") or []]
    for n, x in enumerate(given, 1):
        inside = 1 < n < len(given)
        lines, body = _clean_lines(x.get("lines"), n == 1), _body(x.get("body")) if n > 1 else []
        block, why = _block(x.get("block")) if n > 1 else (None, "")
        bad += [f"Slide {n}: {w}" for w in (text_problem(lines), _body_problem(body), why) if w]
        words = len(" ".join([*(v["text"] for v in lines), *body]).split())
        if words > CRISP:
            bad.append(f"Slide {n}: {words} words look cluttered. One thought, about 12 words with the heading, at most {CRISP}.")
        proof = []
        for p in [p for p in x.get("proof") or [] if isinstance(p, dict) and _line(p.get("from"))][:5]:
            src = _line(p["from"], 600)
            if _said(src, said, None):
                proof.append({"who": "host" if p.get("who") == "host" else "guest", "from": src, "english": _line(p.get("english"), 400)})
            else:
                bad.append(f"Slide {n}: the proof \"{src[:60]}\" isn't in the transcript. Copy one unbroken piece letter for letter.")
        if inside and not proof:
            bad.append(f"Slide {n}: it has no proof. Give the real words it comes from, or say something that was said.")
        pieces = []
        for p in [p for p in x.get("pieces") or [] if isinstance(p, dict)][:3] if inside else []:
            no = drawing.drawable(p)
            if no:
                bad.append(f"Slide {n}: {no}")
            else:
                pieces.append({k: p[k] for k in PIECE if p.get(k) not in (None, "")})
        show = "none" if pieces else x.get("show") if x.get("show") in there else next((w for w in ("guest", "host") if w in there), "none")
        others = [{"name": _line(o.get("name"), 40), "lines": _clean_lines(o.get("lines"), n == 1)} for o in x.get("others") or [] if isinstance(o, dict)]
        out.append({"lead": "", "lines": lines, "key": False, "quote": None, "body": body, "block": block, "proof": proof, "show": show, "stills": x.get("stills") if isinstance(x.get("stills"), dict) else {},
                    "pieces": pieces, "others": [o for o in others if o["name"] and not text_problem(o["lines"])][:4]})
    if lessons:
        if len(out) != lessons + 2 or [re.match(r"\d*", _words(x))[0] for x in out[1:-1]] != [str(k) for k in range(1, lessons + 1)]:
            bad.append(f"These are {lessons} lessons: {lessons + 2} slides, and the headings between the first and the last start with their numbers, 1 to {lessons}.")
        elif str(lessons) not in re.findall(r"\d+", _words(out[0])):
            bad.append(f"The heading of slide 1 has to say the number {lessons}.")
    elif not 5 <= len(out) <= 9:
        bad.append(f"Give 6 to 8 slides, not {len(out)}.")
    if out:
        if len(there) == 2:
            out[0]["show"] = "both"
            if not any(x["show"] == "host" for x in out[1:]):
                bad.append(f"{cc.host()} has to be on at least one more slide after the first.")
        for x in out:
            x["stills"] = pictures.facing(x, pictures.usable(s["stills"]))
    return out, bad


COMMON = set("the a an is are was it you your i we he she they to of and in on for with not don't do that this what when if be have has my me but so no can will from there".split())


def _english(text: str) -> bool:
    w = [x.strip(".,!?“”\"'").lower() for x in text.replace("’", "'").split()]
    return bool(w) and sum(x in COMMON for x in w) / len(w) >= 0.3


def _make(cid: str) -> None:
    c = get(cid)
    if c.get("compile"):
        return _compile().write(cid)
    s, t, d = _desk(c)
    _update(cid, trouble=False, draft=None)
    if c.get("explainer"):
        if "explain" not in t:
            _say(cid, "Claude is checking whether this topic works as an explainer…")
            _explainers(s["id"])
            _mockups(s["id"])
            t = _topic(get(s["id"]), c["topic"])
            if t.get("explain", {}).get("cover") and not c.get("direction"):
                c["angle"] = {"name": "Explainer", "hook": [x["text"] for x in t["explain"]["cover"]], "why": t["explain"]["why"]}
        fit = t.get("explain") or {}
        c = _update(cid, angle=c.get("angle"), lessons=len(fit["steps"]) if fit.get("kind") == "lessons" else 0, weak="" if fit.get("fits") else fit.get("why") or "It wasn't recommended as an explainer.")
        _say(cid, "Claude is writing the explainer…")
    got = _ask_slides(c, s, t, d, "", c.get("direction") or "", c.get("angle"))
    _say(cid, "Drawing the slides…")
    _new_version(cid, got["slides"], "First version", got)
    try:
        _second_look(cid, s, d, got)
    except cc.CoverProblem:                              # the slides are there and checked: the second look is a bonus
        pass
    _update(cid, status="ready", message="Ready. Compare each slide with the real words beside it before you post it." if c.get("explainer") else "Ready. Check the quotes against the video before you post it.")


def _stranger(s: dict, slides: list[dict]) -> str:
    """The writer knows the story, so to them every line is clear. Somebody who gets only the words, in an empty folder, tells where one has to decipher."""
    d = _work(f"{s['id']}/stranger-{uuid.uuid4().hex[:8]}")
    try:
        return explainer.stumbled(cc._json(cc._ask(d, explainer.blind(slides))), slides)
    except cc.CoverProblem:
        return ""
    finally:
        shutil.rmtree(d, ignore_errors=True)


LOOK_MINUTES = 6                         # the slides are drawn by then, so nobody waits long for a look at them (one once took 17 minutes)


def _second_look(cid: str, s: dict, d: Path, got: dict) -> None:
    """Claude sees its slides as they were drawn, once, and puts right what doesn't work."""
    _say(cid, "Claude is looking at the finished slides…")
    v = _shown(get(cid))
    shutil.copy(_drawn(cid, v["n"]) / "overview.jpg", d / "overview.jpg")
    (d / "slides.json").write_text(json.dumps([{k: x for k, x in sl.items() if k != "others"} for sl in v["slides"]], ensure_ascii=False, indent=1), encoding="utf-8")
    c = get(cid)
    raw = cc._json(cc._ask(d, explainer.LOOK + _stranger(s, v["slides"]) if c.get("explainer") else prompts.LOOK, minutes=LOOK_MINUTES))
    fixes = raw.get("slides") if isinstance(raw, dict) and not raw.get("good") and isinstance(raw.get("slides"), dict) else {}
    if not fixes:
        return
    new = copy.deepcopy(v["slides"])
    for n, x in fixes.items():
        if str(n).isdigit() and 1 <= int(n) <= len(new) and isinstance(x, dict):
            new[int(n) - 1] = {**new[int(n) - 1], **x, "others": new[int(n) - 1]["others"]}
    slides, bad = _check(c, {"slides": new}, s, _transcript(s["id"]), _topic(s, c["topic"]).get("items"))
    if not bad and slides != v["slides"]:
        _paint(cid, slides, v["n"])
        with _lock:
            st = load()
            _shown(_find(st, cid))["slides"] = slides
            save(st)
        _file_away(cid)


# ------------------------------------------------------------------ versions and files

def _drawn(cid: str, n: int) -> Path:
    return root() / "work" / cid / f"v{n}"


def _shown(c: dict) -> dict:
    v = next((v for v in c["versions"] if v["n"] == c["shown"]), None)
    if not v:
        raise CarouselProblem("This carousel hasn't been made yet.")
    return v


def _stills(s: dict) -> dict:
    d = _work(s["id"])
    return {x["id"]: {**x, "who": who, "cut": d / x["cut"], "file": d / x["file"]} for who in ("host", "guest") for x in s["stills"].get(who) or []}


def _paint(cid: str, slides: list[dict], n: int) -> None:
    c = get(cid)
    if c.get("compile"):
        return _compile().paint(slides, _drawn(cid, n))
    s = get(c["source"])
    stills = _stills(s)
    names = _names(s)
    for x in slides:                                     # its picture went when new ones were taken
        if any(v and v not in stills for v in (x.get("stills") or {}).values()):
            x["stills"] = pictures.facing(x, s["stills"])
    if c.get("explainer"):
        explainer.draw(slides, stills, names, _drawn(cid, n))
        return
    drawing.draw(slides, stills, names, _drawn(cid, n), f"The {names['host']} Podcast")


def _new_version(cid: str, slides: list[dict], why: str, more: dict | None = None) -> None:
    c = get(cid)
    n = max([0, *(v["n"] for v in c["versions"])]) + 1
    _paint(cid, slides, n)
    with _lock:
        st = load()
        c = _find(st, cid)
        c["versions"].append({"n": n, "at": cc.now(), "why": why, "slides": slides})
        for old in c["versions"][:-VERSIONS]:
            shutil.rmtree(_drawn(cid, old["n"]), ignore_errors=True)
        c["versions"] = c["versions"][-VERSIONS:]
        c["shown"] = n
        if more:
            c.update(ways=more.get("ways") or c.get("ways") or [], visual=more.get("visual") or c.get("visual") or "")
        save(st)
    _file_away(cid)


def saved_dir() -> Path:
    d = root() / "Saved Carousels"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file_away(cid: str) -> None:
    """The version shown, in the guest's folder, where anybody can find it without Podcast Brain."""
    with _lock:
        st = load()
        c = _find(st, cid)
        guest = _find(st, c["source"]).get("guest") or UNNAMED
        base = re.sub(r'[/\\:*?"<>|\x00-\x1f]+', " ", c["title"]).strip(" .")[:70].strip() or "Carousel"
        taken = {x["folder"] for x in st["carousels"] if x["id"] != cid}
        k, rel = 1, f"{guest}/{base}"
        while rel in taken:
            k += 1
            rel = f"{guest}/{base} ({k})"
        old, c["folder"] = c.get("folder"), rel
        save(st)
    if old and old != rel:
        shutil.rmtree(saved_dir() / old, ignore_errors=True)
        _drop_empty(saved_dir() / old.split("/")[0])
    dest = saved_dir() / rel
    dest.mkdir(parents=True, exist_ok=True)
    files = sorted(_drawn(cid, c["shown"]).glob("slide_*.png"), key=_number)
    for f in files:
        cc._when_free(lambda f=f: shutil.copy(f, dest / f"Slide {_number(f)}.png"))
    for f in dest.glob("Slide *.png"):
        if _number(f) > len(files):
            f.unlink(missing_ok=True)


def _number(f: Path) -> int:
    return int(re.search(r"(\d+)\.png$", f.name).group(1))


def _drop_empty(d: Path) -> None:
    try:
        d.rmdir()
    except OSError:
        pass


def file_path(rel: str) -> Path:
    p = (root() / rel).resolve()
    if root().resolve() not in p.parents or p.suffix.lower() not in (".png", ".jpg") or not p.is_file():
        raise CarouselProblem("No such file.")
    return p


def small_copy(rel: str, side: int = 640) -> Path:
    src = file_path(rel)
    d = root() / "work" / "small"
    d.mkdir(parents=True, exist_ok=True)
    s = src.stat()
    out = d / (uuid.uuid5(uuid.NAMESPACE_URL, f"{rel}|{s.st_size}|{s.st_mtime_ns}").hex[:20] + ".jpg")
    if not out.exists():
        im = Image.open(src).convert("RGB")
        im.thumbnail((side, side), Image.LANCZOS)
        tmp = out.with_suffix(f".{uuid.uuid4().hex[:6]}.tmp")
        im.save(tmp, "JPEG", quality=88)
        cc._when_free(lambda: tmp.replace(out))
    return out


def as_zip(cid: str) -> tuple[bytes, str]:
    """All slides in one file. A download means the team is happy with it."""
    c = get(cid)
    v, buf = _shown(c), io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(_drawn(cid, v["n"]).glob("slide_*.png"), key=_number):
            z.write(f, f"Slide {_number(f)}.png")
    if not c.get("downloaded_at"):
        _note(f"Downloaded a carousel, so this worked. Slide 1: \"{_words(v['slides'][0])}\". " + ("It is an explainer" if c.get("explainer") else f"The line to remember: \"{next((_words(x) for x in v['slides'] if x['key']), '')}\""), c)
    _update(cid, downloaded_at=cc.now())
    return buf.getvalue(), Path(c["folder"]).name + ".zip"


# ------------------------------------------------------------------ 3. changes

def _words(slide: dict) -> str:
    return " ".join(x["text"] for x in slide["lines"])


def _all_words(slides: list[dict]) -> str:
    return " ".join(" ".join([_words(x), *(str(b) for b in x.get("body") or []), json.dumps(x.get("block") or "", ensure_ascii=False)]) for x in slides)


def _open(cid: str) -> dict:
    c = get(cid)
    if c["status"] in ("working", "waiting"):
        raise CarouselProblem("This carousel is being worked on. Wait for it to finish.")
    _shown(c)
    return c


def _slide(c: dict, n: int) -> dict:
    s = _shown(c)["slides"]
    if not 1 <= n <= len(s):
        raise CarouselProblem("That slide isn't there.")
    return s[n - 1]


def type_words(cid: str, n: int, *, lines: list, quote: str | None = None, english: str | None = None, name: str = "", story: str | None = None, body: list | None = None, block: list | None = None) -> dict:
    """The team's own words, or one of the texts it was shown, on one slide. Nothing else on it changes."""
    with _lock:
        c = _open(cid)
        told = bool(c.get("explainer"))
        new = _clean_lines(lines, not told or n == 1)
        wrong = text_problem(new) or (told and body is not None and _body_problem(_body(body)))
        if wrong:
            raise CarouselProblem(wrong[0].upper() + wrong[1:])
        slides = copy.deepcopy(_shown(c)["slides"])
        x = _slide(c, n)
        y = slides[n - 1]
        y["lines"] = new
        if told and n > 1:
            if body is not None:
                y["body"] = _body(body)
            if block is not None and y["block"]:
                y["block"], wrong = _block(explainer.with_texts(y["block"], [_line(x, 120) for x in block]))
                if wrong:
                    raise CarouselProblem(wrong[0].upper() + wrong[1:])
        if y["quote"] and quote is not None:
            if not _line(quote):
                y["quote"] = None
            elif cc.DEVA.search(quote + (english or "")):
                raise CarouselProblem("Write the quote in Roman letters, and its meaning in English.")
            else:
                y["quote"].update(words=_line(quote, 260), english=_line(english))
        if story is not None and not told and (_line(story) or "story" in y):
            if cc.DEVA.search(story):
                raise CarouselProblem("Write the small text in English.")
            y["story"] = _story(story)
        if y == x:
            return status()
        if (x.get("story") or "") != (y.get("story") or ""):
            _note(f"On slide {n} they changed the small text \"{x.get('story') or '(none)'}\" to \"{y.get('story') or '(none)'}\"", c)
        if new != x["lines"]:
            _note(f"On slide {n} they " + (f"picked the direction \"{_line(name, 40)}\"" if name else "typed their own words") + f": \"{_words(x)}\" became \"{_words(y)}\"", c)
        if told and (x["body"], x["block"]) != (y["body"], y["block"]):
            was, now = (" ".join([*z["body"], *explainer.texts_of(z["block"])]).replace("*", "") for z in (x, y))
            _note(f"On slide {n} they changed the sentences \"{was}\" to \"{now}\"", c)
        if (x["quote"] or {}).get("words") != (y["quote"] or {}).get("words"):
            _note(f"On slide {n} they changed the quote \"{x['quote']['words']}\" to \"{(y['quote'] or {}).get('words', '(none)')}\"", c)
        _new_version(cid, slides, f"Slide {n}: new text")
        _update(cid, message=f"Slide {n} has its new text.", trouble=False, draft=None)
    return status()


def steer(cid: str, direction: str, *, n: int = 0, background: bool = True) -> dict:
    """"include mindset": the whole carousel (n = 0) or one slide, written in another direction. It is shown as text first; nothing changes until the team says so."""
    direction = _line(direction, 600)
    if not direction:
        raise CarouselProblem("Write the direction first, for example: include mindset.")
    c = _open(cid)
    if n:
        _slide(c, n)
    _note(f"Asked for " + (f"another text on slide {n} (\"{_words(_slide(c, n))}\")" if n else f"the whole carousel (slide 1: \"{_words(_slide(c, 1))}\")") + f" in this direction: \"{direction}\"", c)
    _update(cid, draft=None)
    _enter(cid, f"Claude is steering {'slide ' + str(n) if n else 'the carousel'}: {direction}", lambda x: _steer(x, direction, n), background=background)
    return status()


def _steer(cid: str, direction: str, n: int) -> None:
    c = get(cid)
    s, t, d = _desk(c)
    v = _shown(c)
    (d / "now.json").write_text(json.dumps([{k: x for k, x in sl.items() if k != "others"} for sl in v["slides"]], ensure_ascii=False, indent=1), encoding="utf-8")
    if n:
        x = v["slides"][n - 1]
        raw = cc._json(cc._ask(d, prompts.ONE.format(host=cc.host(), n=n, now=_words(x), asked=direction, learned=learning.for_prompt("texts", b=book()),
                                                      quote=f"The small text under it stays: \"{x['story']}\"" if x.get("story") else f"The quote under it stays: \"{x['quote']['words']}\" ({x['quote']['english']})" if x["quote"] else f"The sentences under it stay: \"{' '.join(x['body']).replace('*', '')}\"" if x.get("body") else "There is no quote on it.")))
        texts = [{"name": _line(o.get("name"), 40) or "Another way", "lines": _clean_lines(o.get("lines"), not c.get("explainer") or n == 1)} for o in (raw.get("texts") if isinstance(raw, dict) else None) or [] if isinstance(o, dict)]
        texts = [o for o in texts if not text_problem(o["lines"])][:6]
        note = _line(raw.get("note"), 300) if isinstance(raw, dict) else ""
        if not texts:
            raise CarouselProblem(note or "Claude found no text in that direction that is true to the video. Try another direction.")
        draft = {"n": n, "direction": direction, "texts": texts, "note": note}
    else:
        got = _ask_slides(c, s, t, d, prompts.STEER, direction, None)
        draft = {"n": 0, "direction": direction, "slides": got["slides"], "ways": got["ways"], "visual": got["visual"], "note": got["note"]}
    _update(cid, status="ready", draft=draft, trouble=False, message="The new text is ready to read. Nothing on the slides has changed yet.")


def _pieces(raw, n: int) -> tuple[list[dict], list[str]]:
    """The drawings of one slide in a known shape, and what is wrong with them."""
    out, bad = [], []
    for p in [p for p in raw if isinstance(p, dict)][:3] if isinstance(raw, list) else []:
        no = drawing.drawable(p)
        if no:
            bad.append(f"Slide {n}: {no}")
        else:
            out.append({k: p[k] for k in PIECE if p.get(k) not in (None, "")})
    return out, bad


TIMES = {"hundred": 100, "sau": 100, "सौ": 100, "thousand": 1000, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "हजार": 1000, "हज़ार": 1000, "k": 1000, "lakh": 10 ** 5, "लाख": 10 ** 5, "million": 10 ** 6, "crore": 10 ** 7, "करोड़": 10 ** 7, "करोड": 10 ** 7}


def _figures(text: str) -> set[int]:
    """The numbers in a text, "50 thousand" also as 50000."""
    out = set()
    for n, word in re.findall(r"(\d+)\s*([^\W\d_]*[\u0900-\u097f]*)", re.sub(r"(?<=\d),(?=\d)", "", text)):
        out |= {int(n), int(n) * TIMES.get(word.lower(), 1)}
    return out


def _made_up(pieces: list[dict], known: set[int]) -> str | None:
    """A figure in a drawing that nobody said. Small ones count days, steps and hours: they are part of the picture."""
    texts = [str(x or "") for p in pieces for x in (p.get("text"), p.get("label"), p.get("left"), p.get("right"), *(q.get("text") for q in p.get("shapes") or [] if isinstance(q, dict)))]
    new = sorted(n for t in texts if (got := _figures(t)) and not got & known for n in got if n > 31)
    return f"nobody says {new[0]}. Show a figure only when it is said, or draw it without one." if new else None


def _main_thing(pieces: list[list[dict]]) -> str:
    """The thing most slides show."""
    things = [p["thing"] for ps in pieces for p in ps]
    return max(sorted(set(things)), key=things.count, default="")


def _redesigned(slides: list[dict], pieces: dict, s: dict, told: bool) -> list[dict]:
    """The same slides with other drawings. On an explainer a drawing stands instead of a person, so whoever made room for the old one comes back."""
    new = copy.deepcopy(slides)
    there, use = [w for w in ("guest", "host") if s["stills"].get(w)], pictures.usable(s["stills"])
    for n, x in enumerate(new, 1):
        x["pieces"] = copy.deepcopy(pieces.get(str(n)) or [])
        if told and 1 < n < len(new):
            was = x["show"]
            if x["pieces"]:
                x["show"] = "none"
            elif was == "none" and there:                # whoever says it, else whoever is on the slides beside it; in a picture no other slide has
                say = [p.get("who") for p in x.get("proof") or []] + [slides[k]["show"] for k in (n - 2, n)]
                who = x["show"] = next((w for w in say if w in there), there[0])
                shown = [((y.get("stills") or {}).get(who), 0 if k == 1 else abs(k - n)) for k, y in enumerate(new, 1) if y is not x and y["show"] in (who, "both")]
                x["stills"] = {who: max(use[who], key=lambda p: min((far for i, far in shown if i == p["id"]), default=99))["id"]}     # when all are used: the one furthest away, last of all the cover's
            if x["show"] != was:
                x["stills"] = pictures.facing(x, use)
    return new


def check_designs(raw, slides: list[dict], told: bool, asked: bool, known: set[int] | None = None) -> tuple[list[dict], list[str]]:
    """Designs in a known shape, and what Claude has to put right. One that can't be drawn never reaches the team."""
    out, bad = [], []
    seen = {_main_thing([x["pieces"] for x in slides])} - {"", "drawing"} if not asked else set()
    last = len(slides)
    for k, x in enumerate([x for x in (raw.get("designs") if isinstance(raw, dict) else None) or [] if isinstance(x, dict)][:4], 1):
        name, by, wrong = _line(x.get("name"), 40) or f"Design {k}", {}, []
        for n in range(2, last) if told else range(1, last + 1):
            ps, no = _pieces((x.get("slides") if isinstance(x.get("slides"), dict) else {}).get(str(n)), n)
            wrong += no
            new = known is not None and _made_up(ps, known)
            if new:
                wrong.append(f"Slide {n}: {new}")
            if ps:
                by[str(n)] = ps
        thing = _main_thing(list(by.values()))
        if told and not 1 <= len(by) <= 3:
            wrong.append(f"Give drawings for 1 to 3 of the slides 2 to {last - 1}, not for {len(by)}.")
        elif not told and len(by) < last:
            wrong.append(f"Every slide from 1 to {last} needs its drawing; {', '.join(str(n) for n in range(1, last + 1) if str(n) not in by)} has none.")
        if thing and thing in seen:
            wrong.append(f"The {thing} is there already. Take another thing.")
        if thing != "drawing" and not asked:
            seen.add(thing)
        if not _line(x.get("why")):
            wrong.append("Say why it suits.")
        if wrong:
            bad += [f"{name}: {w}" for w in wrong]
        else:
            out.append({"name": name, "thing": thing, "why": _line(x.get("why"), 220), "visual": _line(x.get("visual"), 300), "slides": by})
    if not out and not bad:
        bad.append("Give at least one design.")
    return out, bad


def _telling(slides: list[dict], told: bool) -> list[int]:
    """The three slides that show a design at a glance: the first, the line to remember and the last. On an explainer: those with a drawing."""
    drawn = [n for n, x in enumerate(slides, 1) if x["pieces"]]
    if told:
        return drawn[:3]
    key = next((n for n, x in enumerate(slides, 1) if x["key"]), len(slides) // 2 + 1)
    return sorted({1, key, len(slides)})


def design(cid: str, direction: str = "", *, background: bool = True) -> dict:
    """Other designs for a finished carousel. Shashank, 2026-12-31: "when you first make carousels, you make them based on what you think is best. But if the team wants a different design direction, they should be able to choose from
    the other recommendations ... right under [Edit text] there is another button where we can give a design direction". Each comes with why it suits and is shown on the real slides; nothing changes until the team picks one."""
    direction = _line(direction, 600)
    c = _open(cid)
    if direction:
        _note(f"Asked for another design in this direction: \"{direction}\" (slide 1: \"{_words(_slide(c, 1))}\")", c)
    _enter(cid, f"Claude is designing: {direction}" if direction else "Claude is looking for designs that suit this carousel…", lambda x: _design(x, direction), background=background)
    return status()


def _design(cid: str, direction: str) -> None:
    c = get(cid)
    s, _, d = _desk(c)
    v, told = _shown(c), bool(c.get("explainer"))
    slides = v["slides"]
    shutil.copy(_drawn(cid, v["n"]) / "overview.jpg", d / "overview.jpg")
    (d / "now.json").write_text(json.dumps([{"slide": n, **{k: x for k, x in sl.items() if k not in ("others", "stills")}} for n, sl in enumerate(slides, 1)], ensure_ascii=False, indent=1), encoding="utf-8")
    text = prompts.DESIGN.format(
        host=cc.host(), direction=prompts.DESIGN_ASKED.format(asked=direction) if direction else "", many="2 or 3 designs, or only 1 when the direction leaves no more" if direction else "4 designs", mix="" if direction else "Mix them: the ready-made things that suit it best, and at least one new idea of your own that joins what people already see when they hear its main words (a dream is a cloud over a head), drawn with \"drawing\" or \"thought\". ", other="" if direction else ", and not the one it has now",
        where=f"This one is an explainer: a drawing stands there INSTEAD of a person, so only on 1 to 3 of the slides 2 to {len(slides) - 1}, where it explains something better than a face. Leave the others out." if told else f"Every slide from 1 to {len(slides)} gets its drawing.",
        things="\n".join(f"    {k}: {v}" for k, v in drawing.THINGS.items()), learned=learning.for_prompt("design", b=book()))
    known = _figures(_all_words(slides) + " " + " ".join(x["text"] for x in _transcript(s["id"])) + " " + direction)
    raw = cc._json(cc._ask(d, text))
    options, bad = check_designs(raw, slides, told, bool(direction), known)
    if bad:
        _say(cid, "Claude is putting a few things right…")
        again = cc._json(cc._ask(d, text + "\n\nYour last answer was:\n```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```\nThe console checked it. Put this right and give the whole answer again:\n" + "\n".join(f"- {b}" for b in bad)))
        better, _ = check_designs(again, slides, told, bool(direction), known)
        if len(better) >= len(options):
            raw, options = again, better
    note = _line(raw.get("note"), 300) if isinstance(raw, dict) else ""
    if not options:
        raise CarouselProblem(note or "Claude found no design that can be drawn. Try again, or give another direction.")
    _say(cid, "Drawing each design on your slides…")
    base, stills, names = root() / "work" / cid / "designs", _stills(s), _names(s)
    token = uuid.uuid4().hex[:6]

    def drawn(o: dict, tmp: Path) -> list[dict]:
        new = _redesigned(slides, o["slides"], s, told)
        if told:
            explainer.draw(new, stills, names, tmp)
        else:
            drawing.draw(new, stills, names, tmp, f"The {names['host']} Podcast")
        return new
    _look_at_designs(cid, d, options, drawn, base / f"tmp-{token}", known)
    for k, o in enumerate(options, 1):
        tmp = base / f"tmp-{token}"
        new = drawn(o, tmp)
        o["files"] = []
        for n in _telling(new, told):
            f = base / f"{token}-{k}-{n}.jpg"
            with Image.open(tmp / f"slide_{n}.png") as im:
                im.convert("RGB").resize((540, 675), Image.LANCZOS).save(f, quality=90)
            o["files"].append(f"work/{cid}/designs/{f.name}")
        shutil.rmtree(tmp, ignore_errors=True)
    # a direction doesn't take the recommended designs away, and new recommendations don't take away what the team asked for
    old = _designs(c)
    kept = [o for o in old["options"] if bool(o.get("direction")) != bool(direction)] if old else []
    options = [{**o, "direction": direction} for o in options] + kept
    stay = {Path(f).name for o in kept for f in o["files"]}
    for f in base.glob("*.jpg"):
        if not f.name.startswith(token) and f.name not in stay:
            cc._when_free(lambda f=f: f.unlink(missing_ok=True))
    now = {"thing": _main_thing([x["pieces"] for x in slides]), "why": _line(raw.get("now"), 220), "best": raw.get("now_best") is True and not direction}
    _update(cid, status="ready", trouble=False, designs={"direction": direction, "note": note, "now": now, "options": options, "of": [_words(x) for x in slides], "had": [x["pieces"] for x in slides]},
            message="The designs are ready to look at. Nothing on the slides has changed yet.")


def _look_at_designs(cid: str, d: Path, options: list[dict], drawn, tmp: Path, known: set[int]) -> None:
    """A thing Claude drew from lines and shapes can go wrong in ways its numbers don't show, and the team sees only three of the slides before it picks. So Claude looks at all of them once."""
    own = [k for k, o in enumerate(options, 1) if o["thing"] in ("drawing", "thought")]
    if not own:
        return
    for k in own:
        drawn(options[k - 1], tmp)
        shutil.copy(tmp / "overview.jpg", d / f"design-{k}.jpg")
    shutil.rmtree(tmp, ignore_errors=True)
    (d / "designs.json").write_text(json.dumps({k: {"name": options[k - 1]["name"], "slides": options[k - 1]["slides"]} for k in own}, ensure_ascii=False), encoding="utf-8")
    _say(cid, "Claude is looking at its own drawings…")
    try:
        raw = cc._json(cc._ask(d, prompts.DESIGN_LOOK.format(files=", ".join(f"design-{k}.jpg ({options[k - 1]['name']})" for k in own)), minutes=LOOK_MINUTES))
    except cc.CoverProblem:                              # they are checked and can be drawn: the look is a bonus
        return
    for k, fixes in (raw.get("fix") if isinstance(raw, dict) and isinstance(raw.get("fix"), dict) else {}).items():
        if str(k).isdigit() and int(k) in own and isinstance(fixes, dict):
            for n, ps in fixes.items():
                got, bad = _pieces(ps, 0)
                if got and not bad and not _made_up(got, known) and str(n) in options[int(k) - 1]["slides"]:
                    options[int(k) - 1]["slides"][str(n)] = got


def _designs(c: dict) -> dict | None:
    """The designs that were found, while the carousel is still about the same slides: they were chosen for its words."""
    got, v = c.get("designs"), next((v for v in c["versions"] if v["n"] == c["shown"]), None)
    if not got or not v or len(got["of"]) != len(v["slides"]) or sum(a != _words(x) for a, x in zip(got["of"], v["slides"])) > len(got["of"]) // 2:
        return None
    return got


def use_design(cid: str, k: int) -> dict:
    """One of the designs, on the whole carousel. The words, people and quotes stay. The version before it is kept."""
    with _lock:
        c = _open(cid)
        got = _designs(c)
        if not got or not 0 <= k < len(got["options"]):
            raise CarouselProblem("That design isn't there any more. Press Edit design again.")
        o, told = got["options"][k], bool(c.get("explainer"))
        slides = _shown(c)["slides"]
        was = _main_thing([x["pieces"] for x in slides]) or "no drawing"
        _new_version(cid, _redesigned(slides, o["slides"], get(c["source"]), told), f"Design: {o['name']}", {"visual": o["visual"]})
        _note(f"Changed the design from {was} to {o['name']} ({o['thing']}), because: {o['why']} Passed over: {', '.join(x['name'] for j, x in enumerate(got['options']) if j != k) or 'nothing'}. Slide 1: \"{_words(slides[0])}\"", c)
        _update(cid, trouble=False, message=f"The slides have the new design: {o['name']}. The words are the same. The old design is under Earlier versions.")
    return status()


def use_draft(cid: str, use: bool = True) -> dict:
    """The team read the new text of the whole carousel: draw it, or leave everything as it is."""
    with _lock:
        c = _open(cid)
        draft = c.get("draft")
        if not draft:
            raise CarouselProblem("There is no new text waiting.")
        if use and draft.get("slides"):
            _new_version(cid, draft["slides"], f"Steered: {draft['direction']}", draft)
            _note(f"Used the carousel steered to \"{draft['direction']}\". Slide 1 is now \"{_words(draft['slides'][0])}\"", c)
        elif not use:
            _note(f"Didn't use the new text for \"{draft['direction']}\"", c)
        _update(cid, draft=None, trouble=False, message="The slides are drawn in the new direction." if use else "Everything is as it was.")
    return status()


def go_to(cid: str, n: int) -> dict:
    """Back to an earlier version, or forward again. Nothing is lost."""
    with _lock:
        c = _open(cid)
        if n not in [v["n"] for v in c["versions"]]:
            raise CarouselProblem("That version isn't there any more.")
        if n < c["shown"]:
            _note(f"Went back from \"{_shown(c)['why']}\" to an earlier version", c)
        _update(cid, shown=n, draft=None, trouble=False, message="This is the version you picked.")
        _paint(cid, _shown(get(cid))["slides"], n)       # in today's design: an older one had no slide with the logo
        _file_away(cid)
    return status()


def use_still(cid: str, n: int, who: str, still: str) -> dict:
    """Another picture of one person on one slide."""
    with _lock:
        c = _open(cid)
        s = get(c["source"])
        if who not in ("host", "guest") or still not in [x["id"] for x in s["stills"].get(who) or []]:
            raise CarouselProblem("That picture isn't there.")
        slides = copy.deepcopy(_shown(c)["slides"])
        _slide(c, n)
        slides[n - 1]["stills"] = {**slides[n - 1]["stills"], who: still}
        _new_version(cid, slides, f"Slide {n}: another picture")
        _update(cid, message=f"Slide {n} has the other picture.", trouble=False)
        _note(f"Changed the picture of the {who} on slide {n} (\"{_words(slides[n - 1])}\")", c)
    return status()


def _off_the_page(was: dict, st: dict) -> None:
    """What was just deleted goes on the team's other computers too (shared.py)."""
    from . import shared
    for kind, ids in was.items():
        for xid in ids - {x["id"] for x in st[kind]}:
            shared.gone(kind, xid)


def remove(xid: str) -> dict:
    """A carousel, or a video with nothing made from it. A saved carousel's folder goes with it."""
    with _lock:
        st = load()
        was = {k: {x["id"] for x in st[k]} for k in ("sources", "carousels", "compilations")}
        x = _find(st, xid)
        if x["status"] in ("working", "waiting"):
            raise CarouselProblem("It is being worked on. Press Stop first.")
        if x in st["compilations"]:
            _compile().forget(st, x)
        elif x in st["sources"]:
            if any(xid in k["podcasts"] for k in st["compilations"]):
                raise CarouselProblem("This video is used in a compilation. Delete the compilation first.")
            if any(c["source"] == xid for c in st["carousels"]):
                raise CarouselProblem("There are carousels made from this video. Delete those first.")
            st["sources"].remove(x)
        else:
            st["carousels"].remove(x)
            if x.get("versions"):
                _note(f"Deleted a carousel. Slide 1 was \"{_words(_shown(x)['slides'][0])}\"", x)
            if x.get("folder"):
                shutil.rmtree(saved_dir() / x["folder"], ignore_errors=True)
                _drop_empty(saved_dir() / x["folder"].split("/")[0])
        save(st)
        _off_the_page(was, st)
    shutil.rmtree(root() / "work" / xid, ignore_errors=True)
    return status()


# ------------------------------------------------------------------ the page

def _for_page(c: dict, s: dict) -> dict:
    v = next((v for v in c["versions"] if v["n"] == c["shown"]), None)
    out = {k: c.get(k) for k in ("id", "source", "title", "angle", "direction", "made_at", "status", "message", "trouble", "shown", "ways", "draft", "folder", "visual", "downloaded_at", "explainer", "weak", "compile", "made_by")}
    out["versions"] = [{**{k: x[k] for k in ("n", "at", "why")}, "by": x.get("by") or ""} for x in c["versions"]]
    out["slides"] = [{**x, "file": f"work/{c['id']}/v{v['n']}/slide_{k}.png"} for k, x in enumerate(v["slides"], 1)] if v else []
    if v and (_drawn(c["id"], v["n"]) / f"slide_{len(v['slides']) + 1}.png").exists():      # the logo and usernames: drawn, not written, so there is nothing to edit
        out["slides"].append({"file": f"work/{c['id']}/v{v['n']}/slide_{len(v['slides']) + 1}.png", "end": True, "lines": [], "show": "none", "others": []})
    over = _drawn(c["id"], v["n"]) / "overview.jpg" if v else None
    out["drawn"] = over.stat().st_mtime_ns // 10**6 if over and over.exists() else 0      # drawn again: the page must not show its old copies
    got = _designs(c)
    if got:
        now = [x["pieces"] for x in v["slides"]]
        out["designs"] = {"direction": got["direction"], "note": got["note"], "now": got["now"] if now == got["had"] else None,
                          "options": [{**{q: o[q] for q in ("name", "why", "files")}, "direction": o.get("direction") or "", "used": now == [o["slides"].get(str(n)) or [] for n in range(1, len(now) + 1)]} for o in got["options"]]}
    out["care"] = next((t.get("care") for t in s.get("topics") or [] if t["id"] == c["topic"]), "") or ""
    out["video"] = s.get("title") or ""
    t = next((t for t in s.get("topics") or [] if t["id"] == c["topic"]), None)
    out["fit"] = {k: t["explain"][k] for k in ("fits", "why")} if t and t.get("explain") else None
    if t:                                                # the other ways into this topic come first: the team has seen them already
        used = (c.get("angle") or {}).get("name")
        seen = {w["name"].lower() for w in out["ways"] or []}
        out["ways"] = [{"name": a["name"], "hook": " ".join(a["hook"]), "why": a["why"]} for a in t["angles"] if a["name"] != used and a["name"].lower() not in seen] + (out["ways"] or [])
    return out


def _first(t: dict) -> int:
    """Lessons are the priority: a recommended lesson stands first, then the other recommended ones, then the rest as they were."""
    e = t.get("explain") or {}
    return 0 if e.get("fits") and e.get("lesson") else 1 if e.get("fits") else 2


def _topic_for_page(sid: str, t: dict) -> dict:
    m = _mock(sid, t["id"])
    return {**t, "mockup": f"work/{sid}/mockups/{m.name}", "mocked": m.stat().st_mtime_ns // 10**6} if (t.get("explain") or {}).get("fits") and m.exists() else t


def status() -> dict:
    from . import shared                                 # it is built on this file
    st = load()
    by = {s["id"]: s for s in st["sources"]}
    made: dict[str, list] = {}
    for c in st["carousels"]:
        if c.get("compile"):                             # on their own page
            continue
        s = by.get(c["source"]) or {}
        made.setdefault(s.get("guest") or UNNAMED, []).append(_for_page(c, s))
    sources = [{**{k: v for k, v in s.items() if k not in ("stills", "was", "todo")}, "topics": [_topic_for_page(s["id"], t) for t in sorted(s.get("topics") or [], key=_first)], "carousels": sum(c["source"] == s["id"] and bool(c.get("versions")) for c in st["carousels"]),
                "stills": {who: [{"id": x["id"], "file": f"work/{s['id']}/{x['cut']}", "turn": x["turn"]} for x in v] for who, v in (s.get("stills") or {}).items()}} for s in st["sources"] if not s.get("hidden")]
    now = busy()
    return {"sources": sources, "guests": [{"name": g, "carousels": v} for g, v in made.items()], "busy": bool(now), "stopping": bool(_worker["at"]) and stopping.asked(KIND), "host": cc.host(),
            "compiling": sum(x["status"] in ("working", "waiting") for x in st["compilations"] + [c for c in st["carousels"] if c.get("compile")]), "unnamed": UNNAMED, "shared": shared.on(), "saved": str(saved_dir()), "chrome": bool(youtube.chrome())}
