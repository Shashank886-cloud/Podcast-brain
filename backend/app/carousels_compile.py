"""Compilations: one carousel made from several podcasts. A part of the Carousel Engine (carousels.py), with a page of its own.

Shashank, 2026-12-31: "a section for a compilation where I choose it, and with the number of podcasts you give me spaces to put the links"; "I give you a YouTube link, or a drive link that
contains all the podcast. And you pull the best learnings. I should be able to tell you what I want"; "every month we post the best of the learnings we got"; for the year-end one "the images used
in the podcast will not be the guest, but the thumbnails", and later "do both": the guest on the left, the host on the right and the thumbnail between them ("trio"). And: "Don't you think it would be a bit complicated for the team to run?" So there are only three steps:
1. add: the links, one box for what they want, and guest photos or episode thumbnails.
2. read: every podcast is read (one that is on the Carousel Engine page already isn't read again), Claude lists its strongest moments for that wish and picks the ones that belong together. The team
   ticks the ones it wants: nothing is designed before that.
3. make: Claude writes the headings, the console draws them in the look of the explainers: a framed picture, whose learning it is, the takeaway and under it, small, what happened. Their real words stand beside the slide on the page, for checking.

A finished one is an ordinary carousel with "compile": True, so versions, Edit text and downloads are those of carousels.py. Each of its slides says whose it is ("sid", "name") and
which pictures are on it ("pics"). A podcast's pictures are its stills and its "flat" ones: the thumbnail from YouTube and what the team uploaded."""
from __future__ import annotations

import concurrent.futures
import copy
import io
import json
import re
import shutil
import uuid
from pathlib import Path

import cv2
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import carousels as ce
from . import carousels_draw as cd
from . import carousels_explainer as explainer
from . import carousels_pictures as pictures
from . import carousels_prompts as prompts
from . import carousels_youtube as youtube
from . import clip_covers as cc
from . import clip_covers_learning as learning
from . import clip_covers_stills as faces
from . import stopping

SHELF = "Compilations"                   # the folder in Saved Carousels
MOST_PODCASTS = 12
LOOKING = ("guest", "thumb", "trio")      # what the slides show: photos, thumbnails, or both people with the thumbnail between them
FEWEST, MOST = 3, 10                     # moments in one carousel; Instagram takes 20 slides
WISH = "The best learnings from these podcasts"


# ------------------------------------------------------------------ what Claude is asked

FIND = """You look for the best moments in one episode of {host}'s podcast, for ONE Instagram carousel that is made from {count} episodes together. {who}

What the editor wants from the carousel, in their own words, maybe in Hinglish:
<wish>
{wish}
</wish>
Read rules.md in this folder first: how the show writes carousels. Then read {file} from beginning to end. It is what is said, with times, written down by a machine: often Hindi in Devanagari mixed with English, with names and some words garbled.
It doesn't say who is speaking: work it out ({host} is the host, who asks; the guest answers).

Give the {many} strongest moments that fit the wish, or fewer when there are fewer. None is a good answer when nothing fits: then say so in "note". When the wish names no subject, take the learnings that help most people in their own life.
- We are value givers: each is one thing a stranger can use, understand or see differently, whoever said it. Never news or praise about the guest. Each is a different thing.
- learning: that thing in one plain English sentence of at most 14 words, true to what is said and no bigger.
- quote: the real words that carry it, at most 16 of them, a whole thought that can be read alone. Put a small slip of grammar right, nothing more. from is one unbroken piece of the transcript, copied letter for letter without the times.
- who is "host" or "guest", whoever said those words. Read the lines before and after: the transcript often runs two people together in one line, so an "aapne bilkul sahi bola" or a "yes, exactly" can be the other person answering. When you can't tell who said it, take another moment.
- score: 1 to 10, how likely a stranger is to save it or send it to somebody. Be strict: 9 and 10 are rare.
- guest: the guest's name as it is normally written, from the title or from what is said; "" when you aren't sure.
{learned}
Answer with one JSON block and nothing after it:
```json
{{"guest": "", "moments": [{{"learning": "...", "at": "m:ss", "why": "why people would save it, in a few words", "score": 8,
  "quote": {{"who": "guest", "words": "in Roman letters: Hindi or English as said, any other language translated to Hindi", "english": "what it means, or empty when it is English", "from": "..."}}}}], "note": ""}}
```"""

PICK = """Several readers each looked for the best moments in one episode of {host}'s podcast. They are in moments.json in this folder, each with the podcast it is from. One Instagram carousel will be made from the best of them together.

What the editor wants, in their own words:
<wish>
{wish}
</wish>
Pick the moments for it:
- As many as the wish says. When it gives no number: 5 to 7, and at least one from every podcast that has a good one. Never fewer than {fewest} or more than {most}.
- Two from the same podcast never stand next to each other when that can be avoided.
- They belong together: a stranger reads them as one post. Two that say the same thing: only the better one.
- Take from as many podcasts as you can. Several from one only when they are clearly stronger, or when the wish asks for it.
- In the order they read best: a strong one first, the best one last or second.
- title: 2 to 6 plain words the team knows this carousel by ("Best learnings of December"). It is not on the slides.
- note: one short sentence when a podcast has nothing in it or the wish can't be met fully, else "".
Answer with one JSON block and nothing after it: {{"title": "...", "pick": ["m1", "m2"], "note": ""}}"""

WRITE = """You write one Instagram carousel for {host}'s podcast, a COMPILATION: the best of {podcasts} podcasts in one post. The team picked the moments; they are in moments.json in this folder, with who said it and their real words.

Read rules.md first: how the show writes carousels. It comes before your own taste.

What the editor wants from it, in their own words:
<wish>
{wish}
</wish>
{direction}{now}
- cover: slide 1. The viewer's own life first: what they get or feel, never "our podcast had great guests". Say the number {n} as a digit, and state it straight and in a way that makes people curious: "{n} things that ...", "{n} lessons that ...". A month, a year or the names may only be there when the
  wish asks for it, and then small beside what the viewer gets from it. It promises only what the moments give. Clear at once to somebody who knows nobody in these podcasts, about something nearly everybody lives with. The promise has to fit EVERY moment, not only one or two of them, and no vague pictures ("before you run faster").
- slides: one for every moment, each exactly once, with its id. Order them so that each makes one want the next: a strong one first, the best one second or last. Two from the same podcast don't follow each other when that can be avoided. No two headings give advice that pulls against each other: say each so that both can be true.
  lines: the heading, which is the takeaway: what the viewer believes or does from now on. It talks straight to the viewer and makes sense when read alone. The name stands above it and the story under it, so don't repeat them. The real words don't stand on the slide: the team checks it against them. It never claims more than the words do, and never says somebody said it. A heading that tells the viewer to do something also says what it gives them ("Feeling behind? Look at an old photo of you."): an order without its reason is unclear.
  story: the small text under the heading, at most 16 words: what really happened to this person, or what they said, told and not quoted, so that people want to watch that podcast (rules 21 and 22). True to the real words and what is said around them (transcript.txt), no bigger, and never the heading in other words.
  When the wish is about a whole year or a new one, the headings make a viewer feel "maybe I can change this for myself this year". Start from a line the guest really said and turn it to the viewer. The editor's models: "You don't need a safer year. You need to stop being afraid to fall." "This year, stop paying for a life you never wanted." "Can't sit alone for 15 minutes? Change that first." Such a heading may have up to 14 words.
  And slide 1 is then no "best of" but goes the same way. The editor's model: "2027 won't change you. One of these 10 lines might."
- save: the last slide: why to save it, tied to a moment in the viewer's life.
- lines everywhere: 1 to 3 lines of at most 24 letters each with its spaces, together at most 10 words, broken where one pauses, never one word alone on a line. Simple English a class 8 student knows. yellow: true for the part that carries it, on the cover always, elsewhere where it helps. No number at the
  start of a heading: it is drawn beside the name.
- others: for the cover, each slide and the last one, 3 other texts in clearly different directions, the same rules.
{looks}- directions: 5 other ways the whole carousel could be steered, each with what slide 1 would then say.
- note: empty, or one short sentence for the editor when the wish or the direction can't be followed truthfully.
{learned}
Before you answer, read only the headings one after the other. Would a stranger stop at slide 1, and does each one after it give them something? Then check each heading against its real words.

Answer with one JSON block and nothing after it:
```json
{{"cover": {{"lines": [{{"text": "...", "yellow": false}}, {{"text": "...", "yellow": true}}], "others": [{{"name": "Fear", "lines": [{{"text": "...", "yellow": true}}]}}]}},
 "slides": [{{"id": "m1", "lines": [{{"text": "...", "yellow": false}}], "story": "...", "picture": "", "others": []}}],
 "save": {{"lines": [{{"text": "...", "yellow": true}}], "others": []}},
 "directions": [{{"name": "Self-worth", "hook": "...", "why": "a few words"}}], "note": ""}}
```"""

LOOKS = """- picture: which picture of the speaker goes with it. Look at the sheets in this folder ({sheets}): each picture has its id above it. Take the expression that fits the words, never closed eyes, a hand on the face or a hand sign that could look rude at a glance (one finger up with the back of the hand to the camera), and never the same picture twice or two that look nearly the same.
"""

BOTH = """  Every one of these slides shows the guest, the host and the podcast's thumbnail. You only choose the guest's picture, also where the host is the speaker: the console takes the host's picture itself, so there is no sheet of the host and nothing to report about that. The guest stands on the left: prefer pictures where they look to the right.
"""

NOW = """
This carousel exists already: now.json has its slides as they are. The editor wants the whole of it steered another way, in the direction above. Every heading follows it, not only slide 1. The moments and their real words stay as they are.
"""

LOOK = """Look at overview.jpg in this folder: the compilation carousel you wrote, as it was drawn. slides.json is what it was drawn from, and moments.json what was really said. The picture after your last slide, with only the logo and the usernames, is always the same: leave it out of this.
Look at it as a stranger on a phone would, then check:
1. Slide 1: is it about the viewer, clear at once, and does it make them want the rest? Is it something everybody has heard before?
2. Does each heading say what its real words say, and nothing bigger? Is it more than a copy of them?
3. Do two slides say the same thing? Is a line hard, stiff, or a slogan? Does an order leave out what it gives the viewer?
4. Is each heading the takeaway, and the small text under it what really happened or was said? Is that concrete, true to the real words, no bigger, and more than the heading in other words? Is it clear whose story it is? Is there advice nobody gave?
Change only the texts that fail. Answer with one JSON block: {"good": true} when nothing does, else {"good": false, "slides": {"3": {"lines": [{"text": "...", "yellow": false}], "story": "..."}}} with only those slides, by their number in the picture. The number of moments on slide 1 stays. No text gets more than 3 lines of at most 24 letters: a longer one is thrown away."""


# ------------------------------------------------------------------ 1. the links

def _links(links: list) -> list[dict]:
    """[{kind, video, title, guest}] for what was pasted. A Drive folder brings in every video in it."""
    from . import carousels_setup, clip_drive
    out: list[dict] = []
    for x in links:
        x = x if isinstance(x, dict) else {"link": x}
        link, guest = str(x.get("link") or "").strip(), ce._line(x.get("guest"), 60)
        if not link:
            continue
        guest = cc.clean_name(guest) if guest else ""
        try:
            if "youtu" in link:
                if not carousels_setup.allowed():
                    raise ce.CarouselProblem("Podcast Brain hasn't been allowed to open YouTube on this computer yet. Go to the Carousel Engine page and press Allow first.")
                some = [("youtube", youtube.parse(link), "")]
            else:
                what, fid = clip_drive.parse(link)
                some = [("drive", v, name) for v, name in (clip_drive.list_folder(fid) if what == "folder" else [(fid, "")])]
                if not some:
                    raise ce.CarouselProblem("there are no video files in that folder.")
        except (youtube.YouTubeProblem, cc.CoverProblem) as e:
            raise ce.CarouselProblem(f"{link[:60]}: {e}")
        for kind, vid, name in some:
            if not any((o["kind"], o["video"]) == (kind, vid) for o in out):
                out.append({"kind": kind, "video": vid, "title": Path(name).stem if name else "", "guest": guest if len(some) == 1 else ""})
    return out


def add(links: list, *, brief: str = "", look: str = "guest", background: bool = True) -> dict:
    if look not in LOOKING:
        raise ce.CarouselProblem("Choose guest photos, episode thumbnails, or both.")
    got = _links(links)
    if len(got) < 2:
        raise ce.CarouselProblem("A compilation needs at least two different podcasts. For one podcast, use the Carousel Engine page.")
    if len(got) > MOST_PODCASTS:
        raise ce.CarouselProblem(f"That is {len(got)} podcasts. Up to {MOST_PODCASTS} fit in one compilation.")
    with ce._lock:
        st = ce.load()
        ids = []
        for x in got:
            s = next((s for s in st["sources"] if (s["kind"], s["video"]) == (x["kind"], x["video"])), None)
            if not s:
                s = {"id": "s" + uuid.uuid4().hex[:8], **x, "size": "whole", "guest_typed": bool(x["guest"]), "direction": "", "added_at": cc.now(), "status": "new", "message": "", "topics": [], "stills": {},
                     "seconds": 0, "hidden": True, "words_only": look == "thumb"}
                st["sources"].append(s)
            elif x["guest"] and not s.get("guest"):
                s.update(guest=x["guest"], guest_typed=True)
            ids.append(s["id"])
        k = {"id": "k" + uuid.uuid4().hex[:8], "title": "", "guest": SHELF, "brief": ce._line(brief, 600) or WISH, "look": look, "podcasts": ids, "done": {}, "moments": [], "stills": {}, "topics": [],
             "added_at": cc.now(), "status": "new", "message": "", "note": ""}
        st["compilations"].insert(0, k)
        ce.save(st)
    ce._enter(k["id"], "Opening the podcasts…", _read, background=background)
    return status()


def again(kid: str, brief: str | None = None, *, background: bool = True) -> dict:
    """Go on where it stopped, or, with another wish, look for other moments. The podcasts aren't read again."""
    k = ce.get(kid)
    if brief is not None:
        brief = ce._line(brief, 600) or WISH
        if k["moments"]:
            learning.note(f"For a compilation from several podcasts they asked for other moments. Their wish was \"{k['brief']}\", now \"{brief}\"", k["title"], b=ce.book())
    else:
        brief = k["brief"]
    new = brief != k["brief"] or bool(k["moments"]) and not any(v for v in k["done"].values())

    def job(x: str) -> None:
        if new:                                          # only now: until then the old list stands
            ce._update(x, brief=brief, fresh=True)
        _read(x)
    ce._enter(kid, "Claude is looking for the moments…", job, background=background)
    return status()


# ------------------------------------------------------------------ 2. reading, and the moments

def _name(s: dict) -> str:
    return s.get("guest") or s.get("title") or "this podcast"


def _read(kid: str) -> None:
    ce._update(kid, trouble=False, faces=[], asks="")
    k = ce.get(kid)
    done = dict(k["done"])                               # {podcast: why it couldn't be used, or ""}
    for i, sid in enumerate(k["podcasts"], 1):
        s = ce.get(sid)
        if not (ce._transcript(sid) and (k["look"] == "thumb" or ce._seen(s) or sid in done and not done[sid])):
            ce._say(kid, f"Reading podcast {i} of {len(k['podcasts'])}…")
            try:
                if s.get("words_only") and k["look"] != "thumb":
                    s = ce._update(sid, words_only=False)
                (ce._read_youtube if s["kind"] == "youtube" else ce._read_drive)(sid, ce._work(sid))
                if s["status"] in ("new", "failed"):
                    ce._update(sid, status="ready", message="", trouble=False)
            except faces.AskWho:
                ce._update(kid, asks=sid)
                raise
            except (cc.CoverProblem, youtube.YouTubeProblem) as e:
                done[sid] = str(e)
                ce._update(kid, done=done)
                continue
        done[sid] = ""
        _thumbnail(sid)
        ce._update(kid, done=done)
    there = [sid for sid in k["podcasts"] if not done.get(sid)]
    if len(there) < 2:
        raise ce.CarouselProblem("Fewer than two of the podcasts could be read. " + " ".join(f"{_name(ce.get(sid))}: {why}" for sid, why in done.items() if why))
    _moments(kid, there)


def _thumbnail(sid: str) -> None:
    """The picture this podcast has on YouTube. Without it, everything else still works."""
    s = ce.get(sid)
    if s["kind"] != "youtube" or any(x["kind"] == "thumb" for x in s.get("flat") or []):
        return
    data = fetch_thumbnail(s["video"])
    if data:
        try:
            _keep(sid, data, "thumb")
        except ce.CarouselProblem:
            pass


def fetch_thumbnail(vid: str) -> bytes | None:
    for name in ("maxresdefault", "sddefault", "hqdefault"):      # the first is there for every video uploaded in HD
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{vid}/{name}.jpg", timeout=20)
        except requests.RequestException:
            return None
        if r.ok and len(r.content) > 3000:               # YouTube's grey stand-in is smaller
            return r.content
    return None


def _keep(sid: str, data: bytes, kind: str) -> dict:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ce.CarouselProblem("That file isn't a picture this computer can read. Use a JPG or PNG.")
    im.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
    x = {"id": "f" + uuid.uuid4().hex[:7], "kind": kind}
    x["file"] = f"{x['id']}.jpg"
    im.save(ce._work(sid) / x["file"], quality=94)
    with ce._lock:
        st = ce.load()
        s = ce._find(st, sid)
        s["flat"] = [x, *(s.get("flat") or [])] if kind == "own" else [*(s.get("flat") or []), x]
        ce.save(st)
    return x


def _moments(kid: str, there: list[str]) -> None:
    """The strongest moments of every podcast for this wish, then the ones that belong together."""
    k = ce.get(kid)
    old = [] if k.get("fresh") else [m for m in k["moments"] if m["sid"] in there]
    todo = [sid for sid in there if sid not in {m["sid"] for m in old}]
    many = "5" if len(there) <= 3 else "4" if len(there) <= 6 else "3"
    notes: list[str] = []

    def read(sid: str) -> list[dict]:
        s, said, d = ce.get(sid), ce._transcript(sid), ce._folder(f"{kid}/{sid}")
        (d / "transcript.txt").write_text(ce._text(said), encoding="utf-8")
        text = FIND.format(host=cc.host(), count=len(there), who=f"The guest of this one: {s['guest']}." if s.get("guest") else f"Its title: \"{s.get('title') or 'not known'}\".", wish=k["brief"], file="transcript.txt",
                           many=many, learned=learning.for_prompt("topics", b=ce.book()))
        raw = cc._json(cc._ask(d, text))
        good, bad = check_moments(raw, sid, said)
        if bad and not good:
            raw = cc._json(cc._ask(d, text + "\n\nAn earlier answer was refused for this, so avoid it:\n" + "\n".join(f"- {b}" for b in bad[:12])))
            good, bad = check_moments(raw, sid, said)
        name = ce._line(raw.get("guest"), 60) if isinstance(raw, dict) else ""
        if name and not s.get("guest"):
            try:
                ce._update(sid, guest=cc.clean_name(name))
            except cc.CoverProblem:
                pass
        if not good:
            notes.append(f"{_name(ce.get(sid))}: {ce._line(raw.get('note') if isinstance(raw, dict) else '', 160) or 'nothing in it fits.'}")
        return good
    if todo:
        ce._say(kid, f"Claude is looking for the best moments in {len(todo)} podcast{'' if len(todo) == 1 else 's'}…")
    with concurrent.futures.ThreadPoolExecutor(ce.READERS, **stopping.helpers()) as ex:
        found = old + [m for got in ex.map(read, todo) for m in got]
    if len(found) < FEWEST:
        raise ce.CarouselProblem(f"Only {len(found)} moment{'' if len(found) == 1 else 's'} in these podcasts fit that. Say more broadly what you want, or add podcasts. " + " ".join(notes))
    ce._say(kid, "Claude is choosing the moments that belong together…")
    d = ce._folder(f"{kid}/pick")
    (d / "moments.json").write_text(json.dumps([{"id": m["id"], "podcast": _name(ce.get(m["sid"])), "learning": m["learning"], "words": m["quote"]["english"] or m["quote"]["words"], "why": m["why"], "score": m["score"]} for m in found],
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    raw = cc._json(cc._ask(d, PICK.format(host=cc.host(), wish=k["brief"], fewest=FEWEST, most=MOST)))
    raw = raw if isinstance(raw, dict) else {}
    by = {m["id"]: m for m in found}
    pick = list(dict.fromkeys(i for i in raw.get("pick") or [] if isinstance(i, str) and i in by))[:MOST]
    if len(pick) < FEWEST:
        pick = [m["id"] for m in sorted(found, key=lambda m: -m["score"])[:max(FEWEST, min(6, len(found)))]]
    rest = sorted((m for m in found if m["id"] not in pick), key=lambda m: -m["score"])
    note = " ".join(x for x in (ce._line(raw.get("note"), 240), *notes) if x)
    ce._update(kid, status="ready", moments=[{**by[i], "on": True} for i in pick] + [{**m, "on": False} for m in rest], title=ce._line(raw.get("title"), 60) or k["title"] or "Compilation", note=note, fresh=False,
               message=f"{len(found)} moments found, {len(pick)} are ticked. Tick the ones you want, then press Make the carousel.", trouble=False)


def check_moments(raw, sid: str, said: list[dict]) -> tuple[list[dict], list[str]]:
    """Only what was really said in this podcast gets through."""
    good, bad = [], []
    for x in (raw.get("moments") if isinstance(raw, dict) else None) or []:
        if not isinstance(x, dict) or not ce._line(x.get("learning")):
            continue
        at = cc.seconds(x.get("at"))
        q, why = ce._quote(x.get("quote"), said, None if at is None else (at, at))
        if q and not q["english"] and not ce._english(q["words"]):
            q, why = None, f"the quote \"{q['words'][:50]}\" needs its meaning in English."
        if not q:
            bad.append(f"{ce._line(x['learning'], 60)}: {why or 'it has no quote.'}")
            continue
        try:
            score = max(1, min(10, round(float(x.get("score") or 5))))
        except (TypeError, ValueError):
            score = 5
        good.append({"id": "m" + uuid.uuid4().hex[:6], "sid": sid, "learning": ce._line(x["learning"], 200), "why": ce._line(x.get("why"), 160), "at": at or 0, "score": score, "quote": q})
    return good[:6], bad


def this_is_host(kid: str, face: int | None, *, background: bool = True) -> dict:
    """The team clicked on the host's face in one of the podcasts. It is remembered for all of them."""
    k = ce.get(kid)
    sid = k.get("asks") or ""
    if k["status"] != "asking" or not sid:
        raise ce.CarouselProblem("That question was already answered.")
    if face is None:
        ce._update(sid, host_absent=True)
    else:
        people = json.loads((ce._work(sid) / "who.json").read_text(encoding="utf-8"))
        if not 0 <= face < len(people):
            raise ce.CarouselProblem("Click on one of the faces.")
        faces.remember(cc.host(), people[face])
    ce._update(kid, status="new", asks="")
    return again(kid, background=background)


# ------------------------------------------------------------------ the podcasts in it

def _free(kid: str) -> dict:
    k = ce.get(kid)
    if k["status"] in ("working", "waiting"):
        raise ce.CarouselProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
    return k


def _part(kid: str, sid: str) -> dict:
    k = _free(kid)
    if sid not in k["podcasts"]:
        raise ce.CarouselProblem("That podcast isn't in this compilation any more.")
    return k


def set_guest(kid: str, sid: str, name: str) -> dict:
    """The name on the slides, here and in every other carousel made from this podcast."""
    _part(kid, sid)
    ce.set_guest(sid, name)
    with ce._lock:
        for c in [c for c in ce.load()["carousels"] if c.get("compile") and c.get("versions") and c["status"] not in ("working", "waiting") and any(x.get("sid") == sid for x in ce._shown(c)["slides"])]:
            st = ce.load()
            v = ce._shown(ce._find(st, c["id"]))
            for x in v["slides"]:
                if x.get("sid") == sid and x["quote"] and x["quote"]["who"] == "guest":
                    x["name"] = ce._find(st, sid)["guest"]
            ce.save(st)
            ce._paint(c["id"], v["slides"], v["n"])
            ce._file_away(c["id"])
    return status()


def said_by(kid: str, mid: str, who: str) -> dict:
    """The transcript has no names, so Claude can mistake who said it. The team puts it right before the carousel is made."""
    _free(kid)
    if who not in ("host", "guest"):
        raise ce.CarouselProblem("Choose who said it.")
    with ce._lock:
        st = ce.load()
        m = next((m for m in ce._find(st, kid)["moments"] if m["id"] == mid), None)
        if not m:
            raise ce.CarouselProblem("That moment isn't there any more.")
        m["quote"]["who"] = who
        ce.save(st)
    return status()


def leave_out(kid: str, sid: str) -> dict:
    """One podcast less. What was made with it stays as it is."""
    k = _part(kid, sid)
    if len(k["podcasts"]) <= 2:
        raise ce.CarouselProblem("A compilation needs at least two podcasts.")
    ce._update(kid, podcasts=[x for x in k["podcasts"] if x != sid], done={a: b for a, b in k["done"].items() if a != sid}, moments=[m for m in k["moments"] if m["sid"] != sid])
    return status()                                      # its pictures may still be on a finished carousel: they go with the compilation (forget)


def upload(kid: str, sid: str, data: bytes) -> dict:
    """The team's own picture for one podcast. From now on it comes first there."""
    _part(kid, sid)
    x = _keep(sid, data, "own")
    return {**status(), "picture": x["id"]}


def forget(st: dict, k: dict) -> None:
    """Called by carousels.remove. The podcasts that were only read for this one go too."""
    if any(c["source"] == k["id"] for c in st["carousels"]):
        raise ce.CarouselProblem("There are carousels made from this compilation. Delete those first.")
    st["compilations"].remove(k)
    used = {sid for x in st["compilations"] for sid in x["podcasts"]} | {x.get("sid") for c in st["carousels"] if c.get("compile") for v in c["versions"] for x in v["slides"]}
    for s in [s for s in st["sources"] if s.get("hidden") and s["id"] not in used]:
        st["sources"].remove(s)
        shutil.rmtree(ce.root() / "work" / s["id"], ignore_errors=True)


# ------------------------------------------------------------------ pictures

def _all(sources: list[dict]) -> dict[str, dict]:
    """Every picture of these podcasts by its id, with its files. The stills have a "face", the flat ones don't."""
    out = {}
    for s in sources:
        d = ce._work(s["id"])
        out |= ce._stills(s) if s.get("stills") else {}
        out |= {x["id"]: {**x, "file": d / x["file"]} for x in s.get("flat") or []}
    return out


def _choice(s: dict, who: str, look: str) -> list[str]:
    """This podcast's pictures, the best first: the team's own, then what this compilation shows, then anything there is."""
    flat = s.get("flat") or []
    stills = [x["id"] for x in (pictures.usable(s.get("stills") or {}).get(who) or [])]
    own, thumb = [x["id"] for x in flat if x["kind"] == "own"], [x["id"] for x in flat if x["kind"] == "thumb"]
    if look == "trio":
        return own + thumb
    return own + (thumb + stills if look == "thumb" else stills or thumb)      # rather a photo twice than a thumbnail among the photos


def _facing(s: dict, who: str) -> list[str]:
    """Photos of one of the two for "trio": those that look to the middle first."""
    some = pictures.usable(s.get("stills") or {}).get(who) or []
    return [x["id"] for x in sorted(some, key=lambda x: _away(x, who))]


def _away(x: dict, who: str) -> int:
    """0 when they look to the middle, 1 when straight ahead, 2 when out of the slide. The guest is on the left; turn is above 0 when somebody looks to the right."""
    t = float(x.get("turn") or 0) * (1 if who == "guest" else -1)
    return 0 if t >= cc.TURNED else 1 if t > -cc.TURNED else 2


def _pictures(slides: list[dict], sources: list[dict], look: str, wished: dict | None = None) -> None:
    """Puts the pictures on slides that have none yet. No photo twice, as long as there are others. A thumbnail is always the podcast's thumbnail, however often it comes."""
    by, used = {s["id"]: s for s in sources}, set()

    def fresh(can: list[str]) -> list[str]:
        return [can[0] if look == "thumb" else next((p for p in can if p not in used), can[0])] if can else []
    for x in slides:
        if x["role"] != "moment" or x["pics"]:
            continue
        want = (wished or {}).get(x["mid"])
        if look == "trio":                               # guest, host, thumbnail: in this order from the left, the thumbnail in front
            mine = by[x["sid"]]
            guest, host = _facing(mine, "guest"), _facing(mine, "host") or [p for s in sources for p in _facing(s, "host")]
            way = {x["id"]: _away(x, "guest") for x in (mine.get("stills") or {}).get("guest") or []}
            if want in guest and want not in used and way[want] == way[guest[0]]:      # Claude's choice, unless it looks away and another one doesn't
                guest = [want, *guest]
            x["pics"] = [*fresh(guest), *fresh(host), *_choice(mine, "guest", look)[:1]]
            used.update(x["pics"][:-1])
            continue
        can = _choice(by[x["sid"]], x["quote"]["who"] if x["quote"] else "guest", look)
        x["pics"] = [want] if want in can and want not in used and look == "guest" else fresh(can)
        used.update(x["pics"])
    order = list(dict.fromkeys(x["sid"] for x in slides if x["role"] == "moment"))
    host = [p["id"] for s in sources for p in pictures.usable(s.get("stills") or {}).get("host") or []]
    host = [p for p in host if p not in used] or host    # rather one twice than slide 1 without the host
    for x in slides:
        if x["role"] == "cover" and not x["pics"]:
            speak = [sid for sid in order if look != "guest" or any(y["sid"] == sid and (not y["quote"] or y["quote"]["who"] == "guest") for y in slides)]      # no face of a guest who says nothing in it
            each = [p for sid in speak for p in (_choice(by[sid], "guest", look)[:1] if look != "guest" else fresh(_choice(by[sid], "guest", look)))]
            x["pics"] = ([*each[:len(each) // 2], host[0], *each[len(each) // 2:]] if look == "guest" and host else each)[:9 if look == "guest" else 10]
        if x["role"] == "save" and not x["pics"]:
            x["pics"] = host[-1:]


def use_picture(cid: str, n: int, new: str, instead: str = "") -> dict:
    """Another picture on one slide. instead: which one of slide 1's it replaces."""
    with ce._lock:
        c = ce._open(cid)
        slides = copy.deepcopy(ce._shown(c)["slides"])
        ce._slide(c, n)
        pics = slides[n - 1].get("pics")
        if not c.get("compile") or new not in _all(_sources(c)):
            raise ce.CarouselProblem("That picture isn't there.")
        slides[n - 1]["pics"] = [new if p == instead else p for p in pics] if instead in pics else [new]
        ce._new_version(cid, slides, f"Slide {n}: another picture")
        ce._update(cid, message=f"Slide {n} has the other picture.", trouble=False)
    return status()


def _sources(c: dict) -> list[dict]:
    """The podcasts of a finished one. "podcasts" is kept on it: the compilation can go on changing."""
    st = ce.load()
    return [s for s in st["sources"] if s["id"] in c["podcasts"]]


# ------------------------------------------------------------------ 3. the carousel

def make(kid: str, picked: list, *, background: bool = True) -> dict:
    """The team ticked its moments. Only now something is designed."""
    with ce._lock:
        k = _free(kid)
        by = {m["id"]: m for m in k["moments"]}
        mine = [by[i] for i in dict.fromkeys(str(i) for i in picked) if i in by]
        if not FEWEST <= len(mine) <= MOST:
            raise ce.CarouselProblem(f"Tick {FEWEST} to {MOST} moments. {len(mine)} {'is' if len(mine) == 1 else 'are'} ticked now.")
        st = ce.load()
        sources = {s["id"]: s for s in st["sources"]}
        bare = next((sources[m["sid"]] for m in mine if k["look"] != "guest" and not (sources[m["sid"]].get("flat") or [])), None)
        if bare:
            raise ce.CarouselProblem(f"There is no thumbnail for {_name(bare)} yet. Press Add a picture beside it first.")
        chosen = {m["id"] for m in mine}
        for m in ce._find(st, kid)["moments"]:
            m["on"] = m["id"] in chosen
        c = {"id": "c" + uuid.uuid4().hex[:8], "source": kid, "topic": "", "title": k["title"], "angle": {"name": k["brief"], "hook": [], "why": ""}, "direction": "", "made_at": cc.now(), "status": "new", "message": "",
             "versions": [], "shown": 0, "ways": [], "draft": None, "folder": "", "explainer": False, "compile": True, "look": k["look"], "brief": k["brief"], "picked": mine,
             "podcasts": list(dict.fromkeys(m["sid"] for m in mine))}
        st["carousels"].insert(0, c)
        ce.save(st)
    added, left = [m for m in mine if not m.get("on")], [m for m in k["moments"] if m.get("on") and m["id"] not in chosen]
    if added or left:
        learning.note(f"For a compilation (\"{k['brief']}\") they " + " and ".join(x for x in ("added the moments " + "; ".join(f"\"{m['learning']}\"" for m in added) if added else "",
                                                                                         "took out " + "; ".join(f"\"{m['learning']}\"" for m in left) if left else "") if x), k["title"], b=ce.book())
    ce._enter(c["id"], "Claude is writing the slides…", ce._make, background=background)
    return status()


def _whose(m: dict, s: dict) -> str:
    return (cc.load()["settings"].get("brand") or cc.BRAND).title() if m["quote"]["who"] == "host" else s.get("guest") or ""


def desk(c: dict) -> tuple[dict, dict, Path]:
    """As carousels._desk: the folder Claude works in."""
    d, sources = ce._folder(c["id"]), _sources(c)
    if any(s.get("stills") for s in sources):            # with thumbnails too: the last slide has a photo of the host
        with concurrent.futures.ThreadPoolExecutor(ce.READERS, **stopping.helpers()) as ex:
            list(ex.map(lambda s: ce._look_at_pictures(s["id"]), sources))
        sources = _sources(c)
    by = {s["id"]: s for s in sources}
    sheets = {}
    for i, s in enumerate(sources, 1):
        for who in ("guest", "host"):
            some = pictures.usable(s.get("stills") or {}).get(who)
            if some and any(m["sid"] == s["id"] and (m["quote"]["who"] == who if c["look"] == "guest" else c["look"] == "trio" and who == "guest") for m in c["picked"]):
                sheets[s["id"], who] = f"podcast_{i}_{who}.jpg"
                pictures.sheet(some, ce._work(s["id"]), d / f"podcast_{i}_{who}.jpg")
    (d / "moments.json").write_text(json.dumps([{"id": m["id"], "podcast": _name(by[m["sid"]]), "who": _whose(m, by[m["sid"]]) or "the guest", "learning": m["learning"], "words": m["quote"]["words"], "english": m["quote"]["english"], "from": m["quote"]["from"],
                                                 **({"pictures": sheets[m["sid"], face]} if (m["sid"], face := "guest" if c["look"] == "trio" else m["quote"]["who"]) in sheets else {})} for m in c["picked"]], ensure_ascii=False, indent=1), encoding="utf-8")

    def around(m: dict) -> str:                          # what is said just before and after it, for whoever rewrites one slide
        return f"# {_name(by[m['sid']])}: {m['learning']}\n" + ce._text([t for t in ce._transcript(m["sid"]) if m["at"] - 60 <= t["start"] <= m["at"] + 90])
    (d / "transcript.txt").write_text("\n".join(map(around, c["picked"])), encoding="utf-8")
    return {"id": c["id"], "sheets": sorted(set(sheets.values()))}, {}, d


def _ended(lines: list[dict], role: str) -> list[dict]:
    """Full stops the same way on every slide: slide 1 has none unless it is more than one sentence, every other heading ends with one."""
    if not lines:
        return lines
    text, last = " ".join(x["text"] for x in lines), lines[-1]["text"]
    if role == "cover" and last.endswith(".") and not last.endswith("..") and not re.search(r"[.?!…]\s", text):
        last = last[:-1]
    elif last[-1].isalnum() and (role != "cover" or re.search(r"[.?!…]\s", text)):
        last += "."
    return [*lines[:-1], {**lines[-1], "text": last}]


def ask_slides(c: dict, d: Path, direction: str, *, again: bool = False) -> dict:
    sheets = sorted(f.name for f in d.glob("podcast_*.jpg"))
    n, sources = len(c["picked"]), _sources(c)
    text = WRITE.format(host=cc.host(), podcasts=len(c["podcasts"]), wish=c["brief"], n=n, direction=prompts.DIRECTION.format(asked=direction) if direction else "", now=NOW if again else "",
                        looks=LOOKS.format(sheets=", ".join(sheets)) + (BOTH if c["look"] == "trio" else "") if sheets else "", learned=learning.for_prompt("texts", "pictures", b=ce.book()))
    raw = cc._json(cc._ask(d, text))
    slides, bad = check(raw, c, sources)
    for _ in range(2):
        if not bad:
            break
        ce._say(c["id"], "Claude is putting a few things right…")
        raw = cc._json(cc._ask(d, text + "\n\nYour last answer was:\n```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```\nThe console checked it. Put this right and give the whole answer again:\n" + "\n".join(f"- {b}" for b in bad)))
        slides, bad = check(raw, c, sources)
    if bad:
        raise ce.CarouselProblem("Claude's slides still broke the rules after two corrections: " + " ".join(bad[:2]) + " Press Try again.")
    if again:                                            # the pictures stay with their moments
        was = {(x["role"], x["mid"]): x["pics"] for x in ce._shown(c)["slides"]}
        for x in slides:
            x["pics"] = was.get((x["role"], x["mid"]), [])
    _pictures(slides, sources, c["look"], {x.get("id"): x.get("picture") for x in raw.get("slides") or [] if isinstance(x, dict)})
    ways = [{"name": ce._line(w.get("name"), 40), "hook": ce._line(w.get("hook"), 90), "why": ce._line(w.get("why"), 160)} for w in raw.get("directions") or [] if isinstance(w, dict) and ce._line(w.get("name"))][:6]
    return {"slides": slides, "ways": ways, "visual": "", "note": ce._line(raw.get("note"), 300)}


def check(raw, c: dict, sources: list[dict]) -> tuple[list[dict], list[str]]:
    """Slide 1, one slide for every moment, the last one. The quotes are those the team saw: Claude's answer can't change them."""
    raw, bad = raw if isinstance(raw, dict) else {}, []
    by, moments = {s["id"]: s for s in sources}, {m["id"]: m for m in c["picked"]}

    def slide(role: str, x, where: str, m: dict | None = None) -> dict:
        x = x if isinstance(x, dict) else {}
        lines, most = ce._clean_lines(x.get("lines"), role != "moment"), 15 if role == "moment" else 12      # the year-end lines the editor liked have up to 14
        wrong = ce.text_problem(lines) or (f"it has more than {most} words." if len(" ".join(v["text"] for v in lines).split()) > most else "")
        if wrong:
            bad.append(f"{where}: {wrong}")
        takes = ce._story(x.get("story")) if m else ""
        wrong = ce.story_problem(takes, lines) if m else ""
        if wrong:
            bad.append(f"{where}: {wrong}")
        others = [{"name": ce._line(o.get("name"), 40), "lines": _ended(ce._clean_lines(o.get("lines"), role != "moment"), role)} for o in x.get("others") or [] if isinstance(o, dict)]
        return {"role": role, "lead": "", "lines": _ended(lines, role), "key": False, "show": "none", "stills": {}, "pieces": [], "pics": [], "others": [o for o in others if o["name"] and not ce.text_problem(o["lines"])][:4],
                "quote": copy.deepcopy(m["quote"]) if m else None, "story": takes, "sid": m["sid"] if m else "", "mid": m["id"] if m else "", "name": _whose(m, by[m["sid"]]) if m else "", "at": m["at"] if m else 0}
    given = [x for x in raw.get("slides") or [] if isinstance(x, dict) and x.get("id") in moments]
    if sorted(x["id"] for x in given) != sorted(moments):
        bad.append(f"slides: give each of these ids exactly once: {', '.join(moments)}.")
    out = [slide("cover", raw.get("cover"), "The cover"), *(slide("moment", x, f"The slide {x['id']}", moments[x["id"]]) for x in given), slide("save", raw.get("save"), "The last slide")]
    if str(len(moments)) not in re.findall(r"\d+", " ".join(x["text"] for x in out[0]["lines"])):
        bad.append(f"The cover has to say the number {len(moments)} as a digit.")
    return out, bad


def write(cid: str) -> None:
    """The job behind make, and Try again."""
    c = ce._update(cid, trouble=False, draft=None)
    view, _, d = desk(c)
    got = ask_slides(c, d, "")
    ce._say(cid, "Drawing the slides…")
    ce._new_version(cid, got["slides"], "First version", got)
    try:
        _second_look(cid, view, d)
    except cc.CoverProblem:                              # a bonus, as in carousels._make
        pass
    ce._update(cid, status="ready", message="Ready. Check the quotes and the names before you post it." + (f" {got['note']}" if got["note"] else ""))


def _second_look(cid: str, view: dict, d: Path) -> None:
    ce._say(cid, "Claude is looking at the finished slides…")
    c = ce.get(cid)
    v = ce._shown(c)
    shutil.copy(ce._drawn(cid, v["n"]) / "overview.jpg", d / "overview.jpg")
    (d / "slides.json").write_text(json.dumps([{"n": i, "lines": x["lines"], "who": x["name"], "story": x.get("story") or "", "words": (x["quote"] or {}).get("words", "")} for i, x in enumerate(v["slides"], 1)], ensure_ascii=False, indent=1), encoding="utf-8")
    raw = cc._json(cc._ask(d, LOOK + ce._stranger(view, v["slides"]), minutes=ce.LOOK_MINUTES))
    fixes = raw.get("slides") if isinstance(raw, dict) and not raw.get("good") and isinstance(raw.get("slides"), dict) else {}
    slides = copy.deepcopy(v["slides"])
    for n, x in fixes.items():
        if str(n).isdigit() and 1 <= int(n) <= len(slides):
            y = slides[int(n) - 1]
            lines = ce._clean_lines(x.get("lines") if isinstance(x, dict) else x, y["role"] != "moment")
            if not ce.text_problem(lines) and (int(n) > 1 or str(len(c["picked"])) in re.findall(r"\d+", " ".join(z["text"] for z in lines))):
                y["lines"] = _ended(lines, y["role"])
            takes = ce._story(x.get("story")) if isinstance(x, dict) else ""
            if takes and y["role"] == "moment" and not ce.story_problem(takes, y["lines"]):
                y["story"] = takes
    if slides != v["slides"]:
        ce._paint(cid, slides, v["n"])
        with ce._lock:
            st = ce.load()
            ce._shown(ce._find(st, cid))["slides"] = slides
            ce.save(st)
        ce._file_away(cid)


# ------------------------------------------------------------------ drawing

L, WIDE, TOP, FLOOR = explainer.L, explainer.WIDE, 130, 1235


class _Page(explainer._Page):
    guests: dict[str, str] = {}

    def picture(self, i: int, p: dict, box: tuple, pop: int = 0, clip: int = 0) -> None:
        """A still with the face well inside the frame, or a flat picture filling it."""
        if p.get("face"):
            self.photo(i, p, box, pop)
            return
        x0, y0, x1, y1 = map(round, box)
        w, h = x1 - x0 - 10, y1 - y0 - 10                # inside the frame: a thumbnail has words right up to its edge
        with Image.open(p["file"]) as im:
            im = im.convert("RGB")
            whole = abs(im.width / im.height / (w / h) - 1) < 0.03
            im = im.resize((w, h), Image.Resampling.LANCZOS) if whole else ImageOps.fit(im, (w, h), Image.Resampling.LANCZOS)
        if clip:                                         # what would lie on the frame of the slide or on the next one is cut off
            a, b = max(x0 + 5, clip), min(x0 + 5 + w, cd.W)
            im = im.crop((a - x0 - 5, 0, b - x0 - 5, h))
            x0, x1 = a - 5, min(b + 5, cd.W)
        self.im.paste(im, (i * cd.W + x0 + 5, y0 + 5))
        self.d.rectangle((i * cd.W + x0, y0, i * cd.W + x1 - 1, y1 - 1), outline=cd.YELLOW, width=5)

    def beside(self, i: int, p: dict, cx: int, cy: float, tall: float, floor: int, front: tuple) -> None:
        """Somebody cut out, the head with its hair this tall, faded into the black at the bottom, with a soft shadow. front: what will
        lie before them. A hand or a microphone that only hangs together with them behind it would float in the air, so it goes."""
        with Image.open(p["cut"]) as im:
            im = im.convert("RGBA")
        fx, fy, fw, fh = p["face"]
        hair = explainer._hair(str(p["cut"]), tuple(p["face"]))
        k = min(tall / ((fy + fh - hair) * im.height), 2.2)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
        x, y = round(cx - (fx + fw / 2) * im.width), round(cy - (fy + fh + hair) / 2 * im.height)
        a = np.asarray(im.getchannel("A")).astype(float)
        whole = a.copy()
        h, w = a.shape
        a *= np.clip((min(floor, y + h) - (np.arange(h) + y)) / 110, 0, 1)[:, None] ** 1.1
        if not hair:                                     # the camera cut the hair off: faded, not a straight edge
            a *= np.clip(np.arange(h) / 60, 0, 1)[:, None]
        if x > 0:
            a *= np.clip(np.arange(w) / 60, 0, 1)[None]
        if x + w < cd.W:
            a *= np.clip((w - np.arange(w)) / 60, 0, 1)[None]
        seen = (whole > 150).astype("uint8")             # faint leftovers of the background join nothing
        fx0, fy0, fx1, fy1 = (max(0, round(v)) for v in (front[0] - x, front[1] - y, front[2] - x, front[3] - y))
        seen[fy0:fy1, fx0:fx1] = 0
        n, parts = cv2.connectedComponents(seen)
        box = parts[max(0, round(fy * h)):max(1, round((fy + fh) * h)), max(0, round(fx * w)):max(1, round((fx + fw) * w))]
        if n > 2 and box.any():
            head = np.bincount(box[box > 0].ravel(), minlength=n).argmax()
            big = np.bincount(parts.ravel(), minlength=n) > 0.02 * box.size      # a hand or a microphone, not a piece of the glasses
            big[[0, head]] = False
            to_head, to_loose = (cv2.distanceTransform((~m).astype("uint8"), cv2.DIST_L2, 5) if m.any() else np.full(m.shape, 1e6) for m in (parts == head, big[parts]))
            loose = (to_loose < to_head) | (whole <= 150) & (to_head > 14) & (to_loose < 60)      # with its soft edge, and what is faint between it and the body
            loose[fy0:fy1, fx0:fx1] = False
            loose[max(0, round((fy - fh / 2) * h)):max(0, round((fy + fh) * h)), max(0, round((fx - fw / 2) * w)):max(0, round((fx + fw * 1.5) * w))] = False      # never at the head: thin glasses are faint too
            a[loose] = 0
        im.putalpha(Image.fromarray(a.astype("uint8")))
        own = Image.new("RGBA", (cd.W, cd.H), (0, 0, 0, 0))
        own.paste(im, (x, y))
        shade = Image.new("RGBA", own.size, (0, 0, 0, 0))
        shade.putalpha(own.getchannel("A").filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * 0.75)))
        for layer in (shade, own):
            self.im.paste(layer, (i * cd.W, 0), layer)

    def trio(self, i: int, ps: list[dict], y0: int, y1: int) -> None:
        """The guest on the left, the host on the right, the podcast's thumbnail in front of them. Shashank on the sample, 2026-12-31: "this is good. I like it"."""
        people, flat = [p for p in ps if p.get("face")][:2], [p for p in ps if not p.get("face")][-1]
        tall = round(min(325, (y1 - y0) * 0.53))
        h = round(y1 - y0 - tall + 16)
        w = round(h * 16 / 9)
        x, y = (cd.W - w) // 2, y1 - h
        if len(people) == 1:
            sides = [cd.W - 225 if people[0].get("who") == "host" else 225]
        else:
            sides = [225, cd.W - 225]
        for p, cx in zip(people, sides):
            self.beside(i, p, cx, y + 18 - tall / 2, tall, y1 + 20, (x, y, x + w, y1))
        shade = Image.new("L", (cd.W, cd.H), 0)
        ImageDraw.Draw(shade).rectangle((x - 6, y - 2, x + w + 6, y1 + 8), fill=215)
        self.im.paste(Image.new("RGB", (cd.W, cd.H), (0, 0, 0)), (i * cd.W, 0), shade.filter(ImageFilter.GaussianBlur(18)))
        self.picture(i, flat, (x, y, x + w, y1))

    def on(self, s: dict) -> list[dict]:
        return [self.stills[p] for p in s["pics"] if p in self.stills]

    def grid(self, ps: list[dict], y: int) -> int:
        """Everybody on slide 1. Gives the y below."""
        if not ps:
            return y
        n, gap, flat = len(ps), 12, not any(p.get("face") for p in ps)
        if flat and n == 10:                             # the year-end cover: 3, 4 and 3, the row of 4 running over the edges
            w, h = 296, 167
            for r, k in enumerate((0, 3, 7)):
                row = ps[k:k + (3, 4, 3)[r]]
                x = (cd.W - len(row) * w - gap * (len(row) - 1)) // 2
                for p in row:
                    self.picture(0, p, (x, y, x + w, y + h), clip=12)
                    x += w + gap
                y += h + gap
            return y - gap
        cols = 1 if n == 1 else 2 if n == 2 or n == 4 or flat and n < 5 else 3
        rows = -(-n // cols)
        w = (WIDE - gap * (cols - 1)) // cols
        h = round(w * 9 / 16) if flat else (520, 288, 200)[rows - 1]
        for r in range(rows):
            some = ps[r * cols:(r + 1) * cols]
            wide = w if flat else (WIDE - gap * (len(some) - 1)) // len(some)      # photos fill a short last row, thumbnails keep their shape
            x = (cd.W - len(some) * wide - gap * (len(some) - 1)) // 2
            for p in some:
                self.picture(0, p, (x, y, x + wide, y + h))
                x += wide + gap
            y += h + gap
        return y - gap

    def cover(self, s: dict) -> None:
        ps = self.on(s)
        y = self.grid(ps, TOP) + 70 if ps else 380
        lines, size = self.heading(s, 92, 54, 1130 - y, True)
        y += max(0, min(90, (1130 - y - len(lines) * size * 1.24) / 2))
        self.put(0, lines, L, y, size, "ExtraBold", 1.24)
        self.strip.caps(f"THE {self.strip.names['host']} PODCAST".upper(), L + 11, 1190, 31, cd.BLACK, WIDE - 90, "SemiBold", box=cd.YELLOW)

    def told(self, t: str | None, size: int, weight: str) -> list[str]:
        """A quote in lines, none of them with one word alone at the end."""
        if not t:
            return []
        t, wide = "“" + cc.curly(t).strip("“”\"") + "”", WIDE - 30
        return self.strip.even(t, size, weight, wide, 3)

    def moment(self, i: int, s: dict) -> None:
        """The picture, its number and whose it is, the learning, and the real words."""
        head, big = self.heading(s, 74, 50, 280, False)
        q = s["quote"] or {}
        shown = {} if "story" in s else q             # carousels made before 2026-12-31 have none and keep their quotes
        size = 36
        said = self.told(shown.get("words"), size, "SemiBold")
        means = self.told(shown.get("english"), 31, "Medium")
        here = self.on(s)
        flat = bool(here) and not here[-1].get("face")
        z, row = (50, 64) if flat else (40, 54)          # beside a thumbnail there is room for bigger letters
        gives = self.strip.even(cc.curly(s["story"]), z, "SemiBold", WIDE - 30) if s.get("story") else []
        quote = len(said) * 48 + len(means) * 43 + 34 if said else len(gives) * row + 8 if gives else 0
        text = 84 + len(head) * round(big * 1.22) + (26 + quote if quote else 0)
        ps, free = self.on(s)[:1], FLOOR - TOP - text - 46
        y = TOP
        if len(here) > 1 and flat:
            h = min(round(WIDE * 9 / 16), free)
            y += max(0, min(60, free - h))
            self.trio(i, here, y - 18, y + h)
            y += h + 46
        elif ps:
            flat = not ps[0].get("face")
            h = max(200, min(round(WIDE * 9 / 16), free) if flat else min(600, free))
            w = min(WIDE, round(h * 16 / 9)) if flat else WIDE
            pop = 80 if not flat and h >= 400 else 0
            y += max(0, (free - h) // 2)
            x = (cd.W - w) // 2
            self.picture(i, ps[0], (x, y + pop, x + w, y + h), pop)
            y += h + 46
        else:
            y += max(0, free // 2)
        x = i * cd.W + L
        self.d.rounded_rectangle((x, y, x + 60, y + 60), 10, fill=cd.YELLOW)
        self.d.text((x + 30, y + 31), str(i), font=cc.font("Inter", 40, "ExtraBold"), fill=cd.BLACK, anchor="mm")
        if s["name"]:
            name = s["name"]
            if ps and (flat or not ps[0].get("face")) and q.get("who") == "host" and self.guests.get(s["sid"]):
                name += f" with {self.guests[s['sid']]}"     # the podcast's own picture may show only the guest
            self.strip.caps(cc._caps_text(cc.curly(name)), x + 80, y + 16, 29, cd.YELLOW, WIDE - 90, "SemiBold")
        y = self.put(i, head, L, y + 84, big, "ExtraBold", 1.22)
        if quote:
            y += 26
            self.d.rectangle((x, y, x + 7, y + quote - 8), fill=cd.YELLOW)
            for k, t in enumerate(gives):
                self.strip.small(t, x + 28, y + round(z * 0.95) + k * row, z, cd.WHITE, "SemiBold")
            for k, t in enumerate(said):
                self.strip.small(t, x + 28, y + 36 + k * 48, size, cd.WHITE, "SemiBold")
            for k, t in enumerate(means):
                self.strip.small(t, x + 28, y + 36 + len(said) * 48 + k * 43 - 2, 31, cd.GREY)

    def save(self, i: int, s: dict) -> None:
        ps = self.on(s)[:1]
        head, big = self.heading(s, 90, 54, 480, False)
        tall = len(head) * round(big * 1.22)
        y = TOP
        if ps:
            h = 560
            y += max(0, (FLOOR - TOP - tall - h - 60) // 2)
            pop = 80 if ps[0].get("face") else 0
            self.picture(i, ps[0], (L, y + pop, cd.W - L, y + h), pop)
            y += h + 60
        else:
            y = (cd.H - tall) // 2 - 20
        self.put(i, head, L, y, big, "ExtraBold", 1.22)


def paint(slides: list[dict], out: Path) -> list[Path]:
    """Every slide, and the one with the logo, as carousels_draw.draw does."""
    ids = {p for x in slides for p in x["pics"]}
    st = ce.load()
    stills = {k: v for k, v in _all([s for s in st["sources"] if ids & {x["id"] for x in [*(s.get("flat") or []), *(y for v in (s.get("stills") or {}).values() for y in v)]}]).items() if k in ids}
    for x in slides:                                     # its picture went when new ones were taken
        if any(p not in stills for p in x["pics"]):
            x["pics"] = [p for p in x["pics"] if p in stills]
            lost = [s for s in st["sources"] if s["id"] == x["sid"]]
            if lost and not x["pics"]:
                _pictures([x], lost, "guest")
                stills |= {k: v for k, v in _all(lost).items() if k in x["pics"]}
    names = {"host": (cc.load()["settings"].get("brand") or cc.BRAND).title(), "guest": ""}
    p = _Page(slides, stills, names)
    p.guests = {s["id"]: s.get("guest") or "" for s in st["sources"]}
    for i, s in enumerate(slides):
        {"cover": lambda i, s: p.cover(s), "moment": p.moment, "save": p.save}[s["role"]](i, s)
    p.strip.frame()
    p.strip.ending()
    return cd.files(p.strip, out)


# ------------------------------------------------------------------ the page

def status() -> dict:
    st = ce.load()
    by = {s["id"]: s for s in st["sources"]}

    def shown(s: dict) -> dict:
        d = f"work/{s['id']}"
        return {"id": s["id"], "guest": s.get("guest") or "", "title": s.get("title") or "", "kind": s["kind"], "video": s["video"], "seconds": s.get("seconds") or 0, "message": s.get("message") or "",
                "pictures": [{"id": x["id"], "file": f"{d}/{x['file']}", "kind": x["kind"]} for x in s.get("flat") or []] + [{"id": x["id"], "file": f"{d}/{x['file']}", "kind": who} for who in ("guest", "host") for x in (s.get("stills") or {}).get(who) or []]}
    out = []
    for k in st["compilations"]:
        done = [{**ce._for_page(c, {}), "podcasts": [shown(by[sid]) for sid in c["podcasts"] if sid in by]} for c in st["carousels"] if c["source"] == k["id"]]
        out.append({**{x: k.get(x) for x in ("id", "title", "brief", "look", "status", "message", "trouble", "note", "faces", "moments", "added_at")},
                    "podcasts": [{**shown(by[sid]), "trouble": k["done"].get(sid) or "", "read": sid in k["done"] and not k["done"][sid]} for sid in k["podcasts"] if sid in by], "carousels": done})
    return {"compilations": out, "busy": bool(ce.busy()), "stopping": bool(ce._worker["at"]) and stopping.asked(ce.KIND), "host": cc.host(), "saved": str(ce.saved_dir() / SHELF), "fewest": FEWEST, "most": MOST, "podcasts": MOST_PODCASTS}
