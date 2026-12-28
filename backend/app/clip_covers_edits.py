"""Changing a finished cover the way the designer's master prompt asks (clip_covers_master_prompt.md, sections 4 and 9 and
its "most important rule"): "Apply only the requested changes ... NEVER redesign the entire thumbnail when I request a
small modification ... Do not claim an edit was completed if it was not."

The editor writes what should change, in English or Hinglish. Claude turns that into the smallest set of settings; this
file checks them, changes those settings and nothing else, draws only the covers they touch, and says plainly what changed
and what couldn't be done. New covers are made only when the editor asks for new covers.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import clip_covers as cc
from . import clip_covers_story as story
from . import clip_covers_templates as templates
from . import clip_covers_youtube as yt

EDIT_PROMPT = """You carry out the editor's changes to finished podcast clip covers, like a careful Photoshop artist working on an
existing file. In this folder: covers.json (the covers as they are now), photos.json (the photos you may use, tagged),
transcript.txt (what is said in the clip) and master_prompt.md (the designer's rules for edits: sections 2 to 6).

The editor's request, {which}. It may be in Hinglish:
<request>
{text}
</request>

Turn it into the SMALLEST set of changes that does exactly what was asked. Whatever the editor didn't mention stays as it
is: don't improve, tidy or restyle anything else.

What can change ("n" is the cover's number):
- {{"n": 1, "what": "words", "hook": "...", "accent": "..."}}: the headline. When the editor gives the words, copy them
  letter for letter. When they only say what kind of words they want, write them from what is said in the clip: at most
  {max_words} words, better 3 to 5, in simple English; they name what the clip is about, and the name of a song, film, book or show goes in quote marks (“3 Peg”),
  keeps its own language and counts as one word. accent is the payoff word, drawn huge, copied from the hook.
  On a cover in the "quote" template they stand beside the guest alone, in quote marks: unless the editor gives them, pick a line the
  guest really says and add "from": that line as it stands in transcript.txt, copied letter for letter, without the times. hook is
  the line in English: word for word, or a faithful translation.
- {{"n": 1, "what": "template", "template": "..."}}: the design of the YouTube thumbnail, one of {templates}.
  Another template never changes the words: change them only when the editor asks for other words as well.
- {{"n": 1, "what": "guest_photo", "photo": "<key>"}}, or "host_photo": another photo of the same person from photos.json,
  the one that best fits what was asked.
- {{"n": 1, "what": "left_picture", "show": "...", "articles": ["..."], "search": ["..."], "who": ""}}, or "right_picture": another picture at the
  bottom of the YouTube thumbnail. show: what was asked for, plainly and in few words; add no details of your own,
  because each one (a "live" sign on the phone's screen, a stage behind it) rules out good photos; articles: 3 to 5 exact titles of
  English Wikipedia articles whose own photos show it, the closest first; search: 2 searches for a photo library, each 1
  or 2 plain English nouns; who: the full name if it must be a photo of a real person, else "".
  To take the picture off: {{"n": 1, "what": "left_picture", "remove": true}}.
- {{"n": 1, "what": "full_picture", "show": "...", "articles": ["..."], "search": ["..."], "who": ""}}: another picture behind them both, only
  on a cover in the "full" template. A wide photo of a thing, never a place or an event, because that would say they were there.
- {{"n": 1, "what": "arrow", "on": true}}: the arrow from the left picture to the right one.
- {{"n": 1, "what": "colours", "colours": "..."}}: the YouTube headline's colours, one of {colours}.
- {{"n": 1, "what": "box", "on": "..."}}: which words stand in the red box on the YouTube thumbnail, one of {boxes}.
  The arrow, the colours and the box are only there on covers in the "prints" template.
- {{"n": 1, "what": "layout", "layout": "..."}}: the reel cover only, one of {layouts}.
- {{"what": "topic", "topic": "..."}}: what the clip is about, which colours the reel covers' words, one of {pillars}.

How the editor talks: the guest is always on the left and {host} always on the right, so "the left image" is the guest's photo
and "the right image" is {host}'s. "The bottom images", "the small pictures" or "the left supporting image" are the
pictures at the bottom. In the "quote" template the guest is alone, on the right. "The background" or "the big picture" in the "full" template is
full_picture.

new_covers: true only when they ask for completely new covers or new ideas; then leave changes empty.
cannot: one short, plain sentence for each thing they asked that these changes can't do, or that you could only do by
guessing (say what you need to know). Never do something else in its place.

Answer with one JSON block and nothing after it:
```json
{{"changes": [], "new_covers": false, "cannot": []}}
```"""

NAMES = {"template": "the template", "hook": "the words", "guest_photo": "the guest's photo", "host_photo": "Himeesh's photo", "left": "the left picture",
         "right": "the right picture", "full": "the picture behind them", "arrow": "the arrow", "colours": "the word colours", "box": "the red box",
         "layout": "the reel cover's layout"}


def start(cid: str, text: str, n: int | None = None, *, background: bool = True) -> dict:
    with cc._lock:
        if cc.busy():
            raise cc.CoverProblem("Claude is already working on a clip. Wait for it to finish.")
        st, c = cc._editable(cid)
        if n is not None:
            cc._opt(c, n)
        cc._running.add(cid)
        c.update(editing={"status": c["status"], "message": c.get("message") or ""}, status="working", started_at=cc.now(),
                 message="Claude is reading what should change…")
        cc.save(st)
    cc._start([cid], background, lambda x: _edit(x, text, n))
    return cc.get(cid)


def _edit(cid: str, text: str, n: int | None) -> None:
    """If anything goes wrong on the way, the job runner puts the covers' status back and says so."""
    cc._update(cid, message="Claude is reading what should change…")
    c = cc.get(cid)
    status = c["editing"]["status"]
    folder = _folder(c)
    reply = cc._json(cc._ask(folder, _prompt(text, n)))
    if reply.get("new_covers") is True and not reply.get("changes"):
        cc._update(cid, changes=(c.get("changes") or []) + [text], editing=None)
        return cc._make(cid)
    todo, topic, cannot = _settings(c, reply, text, n, folder.parent / "backdrop")
    if topic:
        cc._update(cid, pillar=topic)
    for o in c["options"]:
        if o["n"] in todo or topic:
            cc._update(cid, message=f"Changing cover {o['n']}…")
            cc.draw_option(cid, o["n"], {f: v for f, v in todo.get(o["n"], {}).items() if not f.startswith("_")})
    cc._update(cid, status=status, editing=None, message=_said(todo, topic, cannot, status))


def _folder(c: dict) -> Path:
    """What Claude reads: the covers as they are, the photos, the transcript and the designer's rules."""
    d = cc.root() / "work" / c["id"] / "edit"
    d.mkdir(parents=True, exist_ok=True)
    covers = [{"n": o["n"], "template": templates.of(o), "words": templates.words_on(o)[0], "payoff": templates.words_on(o)[1], "guest_photo": o.get("guest_photo"),
               "host_photo": o.get("host_photo"), "left_picture": (o.get("left") or {}).get("show") or None,
               "right_picture": (o.get("right") or {}).get("show") or None, "full_picture": (o.get("full") or {}).get("show") or None, "arrow": bool(o.get("arrow")),
               "colours": o.get("colours") or yt.DEFAULT_COLOURS, "layout": o.get("layout")} for o in c["options"]]
    about = {"guest": cc.shown_guest(c) or "not known yet", "mood": (c.get("plan") or {}).get("mood"), "about": (c.get("plan") or {}).get("why"),
             "topic": cc.pillar_of(c), "made_for": cc.MAKES[c.get("makes") or "both"]["label"], "covers": covers}
    (d / "covers.json").write_text(json.dumps(about, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "photos.json").write_text(json.dumps(cc.photo_tags((c.get("guest"), cc.host()), c), ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "transcript.txt").write_text(cc.transcript_text(c), encoding="utf-8")
    (d / "master_prompt.md").write_text(cc.MASTER.read_text(encoding="utf-8"), encoding="utf-8")
    return d


def _prompt(text: str, n: int | None) -> str:
    return EDIT_PROMPT.format(
        which=f"about cover {n} only" if n else "about these covers (it says which one; if it doesn't, it means all of them)",
        text=text, max_words=cc.MAX_WORDS, host=cc.host(), layouts=", ".join(cc.LAYOUTS),
        colours="; ".join(f"{k} ({v['label'].lower()})" for k, v in yt.COLOURS.items()),
        boxes="; ".join(f"{k} ({v})" for k, v in yt.BOXES.items()),
        templates="; ".join(f"{k} ({v['label']}: {v['about'][0].lower()}{v['about'][1:].rstrip('.')})" for k, v in templates.TEMPLATES.items()),
        pillars="; ".join(f"{k} ({v['about']})" for k, v in cc.PILLARS.items()))


def _settings(c: dict, reply: dict, asked: str, only: int | None, d: Path) -> tuple[dict, str | None, list[str]]:
    """({cover: the settings to change}, a new topic or None, what couldn't be done). Nothing is changed here, and nothing
    that wasn't asked for gets through."""
    st = cc.load()
    todo: dict[int, dict] = {}
    topic, cannot = None, [str(x).strip() for x in reply.get("cannot") or [] if str(x).strip()][:4]
    places, designs = [], {}
    for x in reply.get("changes") or []:
        if isinstance(x, dict) and x.get("what") == "template" and x.get("template") in templates.TEMPLATES:
            n = str(x.get("n") or only or "")
            if n.isdigit():
                designs[int(n)] = x["template"]
    for x in reply.get("changes") or []:
        if not isinstance(x, dict):
            continue
        what = x.get("what")
        if what == "topic":
            if x.get("topic") in cc.PILLARS and x["topic"] != cc.pillar_of(c):
                topic = x["topic"]
            continue
        try:
            n = int(x.get("n") or only or 0)
        except (TypeError, ValueError):
            continue
        o = next((o for o in c["options"] if o["n"] == n), None)
        if not o or (only and n != only):
            continue
        new: dict = {}
        if what == "words":
            hook = cc.curly(str(x.get("hook") or "").strip())
            bad = cc.hook_problem(hook)
            if bad:
                cannot.append(f"The words \"{hook}\" on cover {n}: {bad}")
                continue
            typed = cc.plain(hook) in cc.plain(asked)
            beside = designs.get(n, templates.of(o)) == "quote" and "youtube" in cc.formats_of(c)
            if beside and not typed:                   # in quote marks: only what the guest really says
                quote = templates.quote_of({"words": hook, "accent": x.get("accent"), "from": x.get("from")}, templates.said_in(c))
                if not quote:
                    cannot.append(f"\"{hook}\" isn't something the guest says in this clip, so it can't be the quote on cover {n}. Type your own with Edit words.")
                    continue
                new = {"hook": quote["words"], "accent": quote["accent"], "own_words": False, "said": {"words": quote["words"], "from": quote["from"]}}
            else:
                new = {"hook": hook, "accent": str(x.get("accent") or "").strip(), "own_words": typed,
                       **({"said": templates.typed_quote(hook)} if beside else {})}
        elif what in ("guest_photo", "host_photo"):
            person = c.get("guest") if what == "guest_photo" else cc.host()
            if (st["photos"].get(x.get("photo") or "") or {}).get("person") != person or not person:
                cannot.append(f"No photo of {person or 'the guest'} fits that. Add one with Use my own photo.")
                continue
            new = {what: x["photo"]}
        elif what == "full_picture" and designs.get(n, templates.of(o)) != "full":
            cannot.append(f"Cover {n} has no picture behind them. Change its template to \"{templates.TEMPLATES['full']['label']}\" first.")
            continue
        elif what in ("left_picture", "right_picture", "full_picture"):
            side = what.split("_")[0]
            if x.get("remove") is True:
                new = {side: None}
            else:
                want = story.wanted(x)
                if want:
                    places.append((n, side, want, story.place_id(n, side)))
                continue
        elif what == "arrow":
            new = {"arrow": x.get("on") is True}
        elif what == "colours" and x.get("colours") in yt.COLOURS:
            new = {"colours": x["colours"]}
        elif what == "box" and x.get("on") in yt.BOXES:
            new = {"box": x["on"]}
        elif what == "layout" and x.get("layout") in cc.LAYOUTS:
            new = {"layout": x["layout"]}
        if new:
            todo.setdefault(n, {}).update(new)
    if places:
        cc._update(c["id"], message="Finding the picture you asked for…")
        busy: list[str] = []
        got = story.look([{"id": pid, "wide": side == "full", **want} for _, side, want, pid in places], d, (c.get("guest"), cc.host()), exact=True, notes=busy)
        cannot += busy
        for n, side, want, pid in places:
            pics = got.get(pid) or []
            if pics:
                todo.setdefault(n, {})[side] = pics[0]
                _remember(c["id"], n, side, pics)
            else:
                cannot.append(f"No good picture of \"{want['show']}\" was found for cover {n}, so its {'' if side == 'full' else side + ' '}picture stays. "
                              "Put in your own with Use my own.")
    for n, design in designs.items():
        o = next((o for o in c["options"] if o["n"] == n), None)
        if o and (not only or n == only) and templates.of(o) != design and "youtube" in cc.formats_of(c):
            had = todo.get(n, {})
            more, busy = templates.prepare(cc.get(c["id"]), {**o, **had}, design)
            cannot += busy
            cannot += [x.strip() for x in [cc._missing({"makes": "youtube", "options": [{**o, **more, **had}], "backdrop": None})] if x]
            todo[n] = {**more, **had, "_with": [k for k in more if k not in ("template", *had)]}
    for n, new in todo.items():                 # a cover made before there were bottom pictures gets both places now
        if ("left" in new or "right" in new) and "left" not in cc._opt(c, n) and "right" not in cc._opt(c, n):
            new.setdefault("left", None)
            new.setdefault("right", None)
            new["_first"] = True
    return todo, topic, cannot


def _remember(cid: str, n: int, side: str, pics: list[dict]) -> None:
    """The pictures found join the ones the page can swap through."""
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        if not c.get("backdrop"):
            c["backdrop"] = {"scene": [], "famous": []}
        sup = c["backdrop"].setdefault("support", [])
        while len(sup) < n:
            sup.append({"left": [], "right": []})
        sup[n - 1][side] = pics + (sup[n - 1].get(side) or [])
        cc.save(st)


def _said(todo: dict, topic: str | None, cannot: list[str], status: str) -> str:
    done = []
    for n, new in sorted(todo.items()):
        what = list(dict.fromkeys(NAMES[k].replace("Himeesh", cc.host()) for k in NAMES if k in new and k not in new.get("_with", ())
                                  and not (new.get("_first") and new[k] is None)))
        if what:
            done.append(f"cover {n}: {cc._and(what)}")
    out = []
    if done:
        out.append(f"Changed on {'; '.join(done)}. Everything else is as it was.")
    if topic:
        out.append(f"The topic is now {cc.PILLARS[topic]['label'].lower()}, so the reel covers' colour changed.")
    if not out:
        out.append("Nothing was changed.")
    if cannot:
        out.append("Not done: " + " ".join(x if x.endswith((".", "?", "!")) else x + "." for x in cannot))
    if status == "picked" and (done or topic):
        out.append("Download it again to get the new version in 4K.")
    return " ".join(out)


# ------------------------------------------------------------------ settings changed straight from the page

def set_look(cid: str, n: int, *, colours: str | None = None, arrow: bool | None = None, box: str | None = None) -> dict:
    """The YouTube headline's colours, which words stand in the red box, or the arrow between the two pictures. Nothing else
    changes."""
    if colours is not None and colours not in yt.COLOURS:
        raise cc.CoverProblem("Those colours aren't one of the choices.")
    if box is not None and box not in yt.BOXES:
        raise cc.CoverProblem("The red box goes behind the main word or the first line.")
    with cc._lock:
        st, c = cc._editable(cid)
        o = cc._opt(c, n)
        if colours is not None:
            o["colours"] = colours
        if arrow is not None:
            o["arrow"] = arrow
        if box is not None:
            o["box"] = box
        cc.save(st)
    cc.draw_option(cid, n)
    return cc.get(cid)


def put_photo(cid: str, n: int, who: str, data: bytes, name: str = "") -> dict:
    """The editor's own photo of the guest or Himeesh on one cover, used as it is ("when I provide multiple photographs, use the
    exact photograph I specify"). It is kept in that person's People Photos folder, so later covers can use it too."""
    im = story.opened(data)
    kind = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(_format(data))
    if not kind:
        raise cc.CoverProblem("Save the photo as JPG or PNG and try again.")
    if not cc.face_box(im):
        raise cc.CoverProblem("No face was found in that photo. Use one where the whole face can be seen.")
    c = cc.get(cid)
    person = cc.host() if who == "host" else c.get("guest")
    if not person:
        raise cc.CoverProblem("Pick who the guest is first.")
    folder = cc.photos_dir() / person
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w\- ]+", "", Path(name).stem).strip()[:60] or "photo"
    dest, k = folder / f"{stem}{kind}", 2
    while dest.exists() and dest.read_bytes() != data:
        dest, k = folder / f"{stem} {k}{kind}", k + 1
    if not dest.exists():
        dest.write_bytes(data)
    key = cc._fingerprint(dest)
    with cc._lock:
        cc.scan_photos()
        st = cc.load()
        rec = st["photos"][key]
        cc.measure(rec)
        rec.setdefault("facing", cc.facing_of(im))       # until Claude tags it with the others at the next Make covers
        cc.save(st)
    return cc.swap_photo(cid, n, "host" if who == "host" else "guest", key)


def _format(data: bytes) -> str:
    import io
    from PIL import Image
    return Image.open(io.BytesIO(data)).format or ""
