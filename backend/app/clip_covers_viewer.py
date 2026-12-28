"""A stranger looks at the finished thumbnails, the way a viewer meets them: small, for a second, without the title.

The podcast team's head, 2026-12-24: "show what the clip is really about"; and somebody has to check every draft by hand. So this
does the first look:

1. look: Claude gets nothing but the small thumbnails, in a folder with nothing else in it, and says what each clip seems to be about,
   how sure it is, and what it didn't understand.
2. _judge: a second Claude, who has read the clip, says whether the stranger got the point, and what would make it clear.
3. A thumbnail the stranger didn't get is made better, once: other words, other pictures, or both. When the stranger then understands it
   less than before, the first version comes back.

What the stranger said is shown under each thumbnail. It is one opinion of an AI, not a test with real viewers."""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image

from . import clip_covers as cc

SEEN_AT = (640, 360)
LOOK = """You are an ordinary viewer in India, scrolling through YouTube on your phone. Open each of these pictures with the Read tool, one after
the other: {files}. You see each thumbnail for one second, without its title. Look at nothing else on this computer, and don't try to
find out where they come from.

For each one, as someone who has never heard of this clip:
- about: what you think the video is about, in one plain sentence. Your honest first guess, also when it could mean two things.
- sure: how sure you are, from 1 (no idea) to 5 (completely clear).
- unclear: what you didn't understand or what looks wrong (the words, a picture that doesn't go with them, a face), in a few words.
  "" if nothing.
- feels: the feeling it gives you in that second, in one to three words ("none" if it leaves you cold).
Be blunt: a low number helps more than a polite one. Don't name or guess who the people are from their faces.

Answer with one JSON block and nothing after it:
```json
{{"thumbnails": [{{"file": "thumbnail-1.jpg", "about": "...", "sure": 3, "unclear": "", "feels": "..."}}]}}
```"""
JUDGE = """These YouTube thumbnails were made for one clip of {host}'s podcast. A viewer who knows nothing about it saw each for one second and said
what they think it is about. Read transcript.txt in this folder: what is said in the clip, with times, often Hindi and English mixed.
{subject}

{items}

For each thumbnail:
- got: true when the viewer's guess is what this moment of the clip is really about; a small gap is fine. false when they guessed
  something else, or only a general topic, or felt something that fights the feeling it is meant to give, or could take a tale about somebody else for {host}'s, the guest's or their family's own.
- When got is false, make the thumbnail clear, so that the next stranger gets it in a second. Give ONLY what has to change:
   - hook, accent and lines, when the words are the trouble: at most {max_words} words, plain and concrete, true to the clip, in simple English. It
     names the thing it is about: the name of a song, film, book or show goes in quote marks and counts as one word (“3 Peg” written in 5
     minutes), spelled as on the thumbnail. It has to sound like something a person would say out loud, with no word missing. accent: its
     one payoff word, copied from it (a name in quote marks is taken whole). lines: the hook broken into 2 or 3 short lines the way one would
     say it, the accent on a line of its own. The viewer stays at stake, never news about the guest, and on a "Two photos" thumbnail
     the words still tell its change.
   - {ask}
- When got is true, the words stay. But when they couldn't make out one of its pictures, or a picture only shows the guest's face a second time,
  give a better picture for that place, and nothing else.
  Never touch the words of a thumbnail marked "the editor's own words".

Answer with one JSON block and nothing after it:
```json
{{"thumbnails": [{{"n": 1, "got": true}}, {{"n": 2, "got": false, "hook": "...", "accent": "...", "lines": ["..."]{shape}}}]}}
```"""
PICTURES = {"prints": "left_picture and right_picture, when the pictures are the trouble, each as below. ",
            "full": "full_picture, when the picture is the trouble, as below. "}


def look(cid: str, work: Path, only=None) -> dict[int, dict]:
    """{number of the cover: {"about", "sure", "unclear"}}. Empty when there is nothing to look at or Claude can't be asked."""
    d = work / "viewer"
    shutil.rmtree(d, ignore_errors=True)              # nothing else may be in there: the stranger knows nothing
    d.mkdir(parents=True)
    names = {}
    for o in cc.get(cid).get("options") or []:
        f = cc.root() / o["youtube_draft"] if o.get("youtube_draft") else None
        if f and f.is_file() and (only is None or o["n"] in only):
            names[f"thumbnail-{o['n']}.jpg"] = o["n"]
            with Image.open(f) as im:
                im.convert("RGB").resize(SEEN_AT, Image.LANCZOS).save(d / f"thumbnail-{o['n']}.jpg", quality=88)
    if not names:
        return {}
    try:
        reply = cc._json(cc._ask(d, LOOK.format(files=", ".join(names))))
    except cc.CoverProblem:
        return {}
    out = {}
    for x in _dicts(reply, "thumbnails"):
        n = names.get(Path(str(x.get("file") or "")).name)
        about = str(x.get("about") or "").strip()[:240]
        if n and about:
            try:
                sure = max(1, min(5, round(float(x.get("sure")))))
            except (TypeError, ValueError):
                sure = 3
            out[n] = {"about": about, "sure": sure, "unclear": str(x.get("unclear") or "").strip()[:200],
                      "feels": str(x.get("feels") or "").strip()[:60]}
    return out


def _dicts(reply, field: str) -> list[dict]:
    v = reply.get(field) if isinstance(reply, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _shows(o: dict) -> str:
    """What is on a thumbnail, in words."""
    from . import clip_covers_templates as templates
    pics = [(o[s].get("show") or (o[s].get("credit") or {}).get("title") or "a picture the editor put in")
            for s in templates.PICTURES[templates.of(o)] if o.get(s)]
    return " It shows " + " and ".join(pics) + "." if pics else ""


def _judge(cid: str, work: Path, seen: dict[int, dict]) -> dict[int, dict]:
    """{number: {"got", and what to change}} from a Claude who has read the clip."""
    from . import clip_covers_names as names
    from . import clip_covers_story as story
    from . import clip_covers_templates as templates
    c = cc.get(cid)
    items, plan = [], c.get("plan") or {}
    for o in c["options"]:
        s = seen.get(o["n"])
        if s:
            own = " (the editor's own words)" if o.get("own_words") else ""
            what = (o.get("moment") or {}).get("what")
            items.append(f'- Thumbnail {o["n"]} ("{templates.TEMPLATES[templates.of(o)]["label"]}" design) says "{o["hook"]}"{own}.{_shows(o)}' + (f" Its moment: {what}" if what else "")
                         + (f" It is meant to make people feel: {o['emotion']}." if o.get("emotion") else "")
                         + f'\n  The viewer: "{s["about"]}" (sure: {s["sure"]} of 5).' + (f' Unclear to them: {s["unclear"]}.' if s["unclear"] else "")
                         + (f' It made them feel: {s["feels"]}.' if s.get("feels") else ""))
    designs = [t for t in PICTURES if any(templates.of(o) == t and o["n"] in seen for o in c["options"])]
    asks = {"prints": story.ASK.format(stories=", ".join(story.STORIES), host=cc.host()), "full": templates.FULL_ASK.format(host=cc.host())}
    ask = "\n   - ".join((f'For a "{templates.TEMPLATES[t]["label"]}" thumbnail: ' if len(designs) > 1 else "") + PICTURES[t] + asks[t] for t in designs) \
        or "nothing else: this design has no pictures."
    folder = work / "plan"
    templates._transcript(c, folder)
    about = (plan.get("subject") or {}).get("is")
    try:
        reply = cc._json(cc._ask(folder, JUDGE.format(
            host=cc.host(), subject=f"The clip is about {about}." if about else "", items="\n".join(items), max_words=cc.MAX_WORDS, ask=ask,
            shape="".join(", " + templates.SHAPE[t] for t in designs))))
    except cc.CoverProblem:
        return {}
    out = {}
    for x in _dicts(reply, "thumbnails"):
        o = next((o for o in c["options"] if str(o["n"]) == str(x.get("n"))), None)
        if o and o["n"] in seen:
            new: dict = {"got": x.get("got") is not False}
            def words(v) -> str:
                return names.as_checked(cc.curly(str(v or "")).strip(), plan.get("checked_names"))
            hook, accent, lines = words(x.get("hook")), words(x.get("accent")), x.get("lines")
            if not new["got"]:
                if hook and hook != o["hook"] and not o.get("own_words") and not templates.words_on(o)[2] and not cc.hook_problem(hook):
                    new.update(hook=hook, accent=accent if accent and cc.plain(accent) in cc.plain(hook) else hook.split()[-1],
                               lines=[words(v) for v in lines][:5] if isinstance(lines, list) else [])
            for side in templates.PICTURES[templates.of(o)]:
                p = x.get(f"{side}_picture")
                if isinstance(p, dict) and story.wanted(p) and (not new["got"] or seen[o["n"]]["unclear"]):
                    new[side] = story.wanted(p)
            out[o["n"]] = new
    return out


def check(cid: str, work: Path) -> str:
    """The first look at three new thumbnails, and one better try for those a stranger doesn't get. Returns a sentence for the editor
    when one stays unclear, else nothing."""
    seen = look(cid, work)
    if not seen:
        return ""
    judged = _judge(cid, work, seen)
    _keep(cid, {n: {**s, "got": judged.get(n, {}).get("got", s["sure"] >= 3)} for n, s in seen.items()})
    todo = {n: x for n, x in judged.items() if set(x) - {"got"}}
    if todo:
        cc._update(cid, message="Something was unclear to a stranger on " + cc._and([f"thumbnail {n}" for n in sorted(todo)]) + ": making "
                   + ("it" if len(todo) == 1 else "them") + " clearer…")
        before = {o["n"]: o for o in cc.get(cid)["options"] if o["n"] in todo}
        _change(cid, work, todo)
        again = look(cid, work, set(todo))
        # as clear as before isn't better: a strong steering wheel once gave way to a car key nobody understood either
        worse = [n for n in todo if n not in again or again[n]["sure"] < seen[n]["sure"]
                 or again[n]["sure"] == seen[n]["sure"] and again[n]["unclear"] and todo[n]["got"]]
        _keep(cid, {n: {**s, "got": s["sure"] >= 3} for n, s in again.items() if n not in worse})
        for n in worse:                                # it only got less clear, or nobody could look: the first one comes back
            cc.draw_option(cid, n, {k: before[n].get(k) for k in ("hook", "accent", "lines", "said", "left", "right", "full", "wanted")})
            _keep(cid, {n: {**seen[n], "got": todo[n]["got"]}})
    still = [f"thumbnail {o['n']}" for o in cc.get(cid)["options"] if (said_of(o) or {}).get("got") is False]
    return f" A stranger couldn't tell what {cc._and(still)} {'is' if len(still) == 1 else 'are'} about: look at the words and pictures there first." if still else ""


def _keep(cid: str, seen: dict[int, dict]) -> None:
    """What was said, and of which drawing: after a change it is about another thumbnail (said_of)."""
    with cc._lock:
        st = cc.load()
        for o in cc._clip(st, cid)["options"]:
            if o["n"] in seen:
                o["viewer"] = {**seen[o["n"]], "of": o.get("youtube_draft")}
        cc.save(st)


def said_of(o: dict) -> dict | None:
    """What the stranger said about this cover as it looks now, for the page."""
    v = o.get("viewer")
    return {k: v.get(k) or "" if k == "feels" else v[k] for k in ("about", "sure", "unclear", "got", "feels")} if v and v.get("of") == o.get("youtube_draft") else None


def _change(cid: str, work: Path, todo: dict[int, dict]) -> None:
    """The better words and pictures, looked for and drawn."""
    from . import clip_covers_story as story
    c = cc.get(cid)
    places = [{"id": story.place_id(n, side), "n": n, "side": side, "hook": x.get("hook") or cc._opt(c, n)["hook"], "wide": side == "full", **x[side]}
              for n, x in todo.items() for side in story.PLACES if x.get(side)]
    got = story.look(places, work / "backdrop", (cc.shown_guest(c), cc.host()), quick=True) if places else {}
    for n, x in todo.items():
        o = cc._opt(cc.get(cid), n)
        new: dict = {k: x[k] for k in ("hook", "accent", "lines") if k in x}
        found = {p["side"]: got.get(p["id"]) or [] for p in places if p["n"] == n}
        for side, pics in found.items():
            if pics:
                new[side] = pics[0]
                new["wanted"] = {**(new.get("wanted") or o.get("wanted") or {}), side: x[side]}
        if new:
            cc.draw_option(cid, n, new)
        with cc._lock:                                 # the others found can be taken with "Next picture"
            st = cc.load()
            bd = cc._clip(st, cid).setdefault("backdrop", {}) or {}
            sup = bd.setdefault("support", [])
            while len(sup) < n:
                sup.append({})
            for side, pics in found.items():
                if pics:
                    sup[n - 1][side] = pics + [p for p in sup[n - 1].get(side) or [] if p["file"] != pics[0]["file"]]
            cc.save(st)
