"""The menu of thumbnail texts. Shashank, 2026-12-28: "build a system where you extract the best possible texts for the said clips and
present it to me as a menu in the main window allowing me to choose ... once you give the texts, we choose it, you give a mockup of how the
thumbnail will look and then, we make the final 3 thumbnails for the clip".

1. write: Claude names the clip's core emotion and the belief behind it, finds the different stories in it, and writes texts for each. The
   rules are Shashank's own master prompt for the words, kept word for word in clip_covers_text_prompt.md. The code checks each text
   (length, language, and that the line it rests on is really said) and leaves out what doesn't pass.
2. mock_up: the texts the editor ticked are drawn by the real renderer, with the real faces from the moment each is about. The pictures
   that tell the story take minutes each, so here a sketch says what will be there.
3. finish: the mockups the editor chose, three at most, become the finished covers (clip_covers._make). Their words, faces and
   feeling stay exactly as they were chosen.

Covers a clip already has stay on the page until the new ones are finished."""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

from PIL import Image, ImageDraw

from . import clip_covers as cc
from . import clip_covers_learning as learning

MOST_MOCKUPS = 6
MOST_FINAL = 3
FEWEST = 6                    # with fewer good texts than this, Claude is asked once more
BEST = 8

WRITE_PROMPT = """You write the thumbnail texts for one clip of {host}'s podcast. The editor picks from them, so give real choice: strong texts that
pull in different directions, never one idea in other words.

Read text_prompt.md in this folder first and follow it: it is the show's own master prompt for thumbnail texts. Then read transcript.txt: what
is said in this clip, with times, often Hindi and English mixed, written down by a machine that garbles names and some words. {guest_hint}

Before you write a single text, work out what this clip makes a person FEEL. Shashank, who runs the show: "understand the emotion that is
being portrayed in the clips and we need to show it through the thumbnail. The expressions, the images, it should all reflect the core
emotion and ideology of the clip". Texts that only report a fact from the clip were turned down: they were correct and nobody felt anything.

{mass}

1. emotion: the clip's core emotion, in a few words. belief: what the speaker believes about life that this clip shows, in one sentence.
   audience: who feels this about their own life, and why they would stop scrolling.
2. directions: the 4 to 6 genuinely different stories or reasons to click in this clip, the strongest first. Each has a feeling of its own,
   and its text, both faces and its pictures all express that one feeling:
   - name: two or three words. emotion, belief: as above, for this story.
   - mood: one of {moods}.
   - moment: when it is told: {{"time": "1:42", "until": "2:19", "what": "what is told there, in one plain sentence"}}.
   - speaks_to: who sees themselves in it. why: why they click.
   - guest_face and host_face: the expression that shows this feeling, each one of {expressions}.
   - story: the transformation this direction tells, one of {changes}; else "two sides". A transformation: somebody or something was one
     thing and became another, and that teaches the viewer something, inspires them, or shows how the guest changed. Look for one or two of these in the clip,
     because they make the strongest thumbnails, but never make one up. An observation or advice is none ("You celebrate everyone except yourself").
   - left and right: only for a transformation, the two small photos at the bottom of the thumbnail: before, and after. "" when there is none. full: what
     could fill the whole thumbnail behind the two of them instead: one small scene, thing or person that shows what this direction's texts say. reel: the
     picture behind them on the reel cover. A short plain phrase each: what a camera can photograph, that shows what the
     words say and carries the feeling. No text, no symbols, never {host}. The guest only in left and right, at the time that is told ("Sharry Mann as a child").
     {known} (In this answer the full name goes in the phrase itself: "Chris Martin of Coldplay singing on stage".)
   - texts: 5 to 10 texts for it, the best first. Fewer when the rest would be weak: never fill up.
3. Each text:
   - text: in CAPITALS, at most {max_words} words, as many as the thought needs (this replaces the 3 to 5, and the 7, in text_prompt.md), {letters} letters at most. Simple English. One Hindi word everybody
     knows may stay when it is felt more. The name of a song, film, book or show goes in quote marks and counts as one word (“3 PEG”).
     Say what it is about and hold back one thing. It must sound like something a person would say out loud.
   - accent: the one word (or the name in quote marks) that carries it, copied from the text. It is drawn huge.
   - lines: the text broken into 2 or 3 lines the way one would say it, the accent on a line of its own.
   - viewer: what somebody who doesn't know the guest thinks about their OWN life when they read it, in their words ("I never celebrate myself
     either"). "" when it is only about the guest: such a text is thrown away.
   - change: true when these words are about the direction's transformation, so that its before and after photos complete them ("Would younger you be
     proud?" over a childhood photo and one from today); else false. The editor sees "Fits the transformation template" on these.
   - trigger: the reason to click from the master prompt. reason: why this viewer clicks, in one short sentence.
   - question: the question it leaves in their mind.
   - from: the line in the clip it rests on, copied letter for letter from transcript.txt, without the times.
   - listen: true when that line is garbled, or a name, number or claim in the text could be misheard; else false.
   - score: 0 to 100, your honest view of it against the best thumbnails on YouTube India. Not a prediction of views.
4. best: the {best} strongest texts of all, best first, copied exactly, from at least 3 directions. The first three are the ones you would test
   against each other: three different reasons to click. When the clip tells a transformation, at least one text with change true is among the best.
5. titles: one YouTube title that goes with any of the best texts and doesn't repeat them, then two others.
6. names: every name used in a text, each {{"name": "Aate Di Chiri", "what": "song", "by": "Sharry Mann"}}. what: song, film, show, book, person, place,
   company or event; by: who made it ("" if nobody did). The bot looks up how they are spelled.

What we learned from other channels: say what it is about and hold back one thing; a feeling beats trivia; too vague and too detailed both lose
the click. Test every text before you give it: is it true to the clip? Does it make you feel something? Could it stand on 100 other clips?
Then it is out. A tale about somebody else must not read as {host}'s or the guest's own.
{before}
Answer with one JSON block and nothing after it:
```json
{{"emotion": "...", "belief": "...", "audience": "...",
  "directions": [{{"name": "...", "emotion": "...", "belief": "...", "mood": "...", "moment": {{"time": "0:00", "until": "0:00", "what": "..."}},
    "speaks_to": "...", "why": "...", "guest_face": "...", "host_face": "...", "story": "two sides", "left": "", "right": "", "full": "...", "reel": "...",
    "texts": [{{"text": "...", "accent": "...", "lines": ["..."], "viewer": "...", "change": false, "trigger": "...", "reason": "...", "question": "...", "from": "...", "listen": false, "score": 0}}]}}],
  "best": ["..."], "titles": ["..."], "names": [{{"name": "...", "what": "...", "by": "..."}}]}}
```"""


# ------------------------------------------------------------------ starting a job

def _claim(cid: str, message: str, **more) -> dict:
    """This clip is worked on now. If the job fails, everything on the page is as it was before."""
    with cc._lock:
        if cc.busy():
            raise cc.CoverProblem("Claude is already working on a clip. Wait for it to finish.")
        st = cc.load()
        c = cc._clip(st, cid)
        if not Path(c["file"]).is_file():
            raise cc.CoverProblem("The clip's file isn't in the folder any more.")
        cc._running.add(cid)
        was = {"status": c["status"], "message": c.get("message") or ""} if c.get("options") or c.get("texts") else None
        c.update(status="working", started_at=cc.now(), message=message, editing=was, **more)
        cc.save(st)
    return c


def write(cid: str, feedback: str = "", *, background: bool = True) -> dict:
    """Texts for this clip, or more of them. feedback: what the editor thought of the ones before, in their own words."""
    c = cc.get(cid)
    said = [*(c.get("text_feedback") or []), feedback.strip()[:600]] if feedback.strip() else c.get("text_feedback") or []
    _claim(cid, "Starting…", want="texts", text_feedback=said[-6:])
    if feedback.strip():
        learning.note(f'About the texts on the menu: "{feedback.strip()[:600]}"', c["name"])
    cc._start([cid], background)
    return cc.get(cid)


def write_all(*, background: bool = True) -> dict:
    todo = [c["id"] for c in reversed(cc.load()["clips"]) if c["status"] == "new" and Path(c["file"]).is_file()]
    if not todo:
        raise cc.CoverProblem("There are no new clips. Drop clips in the folder and press Check for new clips.")
    return cc.make_these(todo, background=background, want="texts")


# ------------------------------------------------------------------ 1. the texts

def _write(cid: str) -> None:
    from . import clip_covers_progress as progress
    c = cc.get(cid)
    work = cc.root() / "work" / cid
    work.mkdir(parents=True, exist_ok=True)
    progress.begin(cid, cc.to_prepare(c) + ["texts"], "texts", cc.seconds_of(Path(c["file"])))
    unseen = cc._prepare(cid, work)
    if unseen is None:
        return
    cc._step(cid, "texts", "Claude is working out what this clip makes people feel, then writing the texts…")
    c = cc.get(cid)
    new = _ask_for_texts(c, work / "texts")
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        c["texts"] = _together(c.get("texts"), new)
        done = c.get("editing") or {}
        status = done.get("status") if c.get("options") else "choosing"
        count = sum(len(d["texts"]) for d in new["directions"])
        c.update(status=status or "ready", choosing=True, editing=None, faces=[],
                 message=f"{count} {'more ' if len(c['texts']['directions']) > len(new['directions']) else ''}texts are ready. Tick the ones you like, then press "
                         f"Show mockups.{unseen}{_name_missing(c)}")
        cc.save(st)


def _name_missing(c: dict) -> str:
    return " The guest's name wasn't in the clip: type it under Guest." if (c.get("guest") or "").startswith(cc.UNKNOWN) else ""


def _ask_for_texts(c: dict, folder: Path) -> dict:
    from . import clip_covers_story as story
    from . import clip_covers_templates as templates
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "text_prompt.md").write_text(cc.TEXTS.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "transcript.txt").write_text(f"# Clip: {c['name']}\n" + cc.transcript_text(c) + "\n", encoding="utf-8")
    guest = cc.shown_guest(c)
    text = WRITE_PROMPT.format(host=cc.host(), moods=", ".join(cc.MOODS), expressions=", ".join(cc.EXPRESSIONS), max_words=cc.MAX_WORDS,
                               letters=cc.MAX_LETTERS, best=BEST, before=_before(c) + learning.for_prompt(), mass=cc.MASS_APPEAL, known=story.KNOWN,
                               changes=", ".join(templates.CHANGES),
                               guest_hint=f"The guest is {guest}." if guest else "The guest's name isn't known: never write one for them.")
    raw = cc._json(cc._ask(folder, text))
    new, out = checked(raw, c)
    if sum(len(d["texts"]) for d in new["directions"]) < FEWEST:
        raw = cc._json(cc._ask(folder, text + "\n\nYour last answer was:\n```json\n" + json.dumps(raw, ensure_ascii=False)
                               + "\n```\nThe console checked it, and too few texts were left. Put this right and give the whole answer again:\n"
                               + "\n".join(f"- {x}" for x in out[:20] or ["Give 4 to 6 directions with 5 to 10 texts each."])))
        again, _ = checked(raw, c)
        new = max(new, again, key=lambda x: sum(len(d["texts"]) for d in x["directions"]))
    if not new["directions"]:
        raise cc.CoverProblem("Claude found no text that is true to this clip and short enough. Press Write texts again.")
    return new


def _before(c: dict) -> str:
    """What was there already: no text comes twice, and what the editor said about them counts."""
    had = [x["hook"] for d in (c.get("texts") or {}).get("directions") or [] for x in d["texts"]]
    had += [o["hook"] for o in c.get("options") or [] if o.get("hook") and o["hook"] not in had]
    out = ""
    if had:
        out += "\nThe editor has seen these already. Never give one again, nor one of them in other words: find new angles.\n" + "\n".join(f"- {x}" for x in had[-80:]) + "\n"
    liked = [x["hook"] for x in c.get("mockups") or []]
    if liked:
        out += "\nOf those, the editor liked these best:\n" + "\n".join(f"- {x}" for x in liked) + "\n"
    if c.get("text_feedback"):
        out += "\nThe editor's own words about the texts (the last one counts most; do what it asks):\n" + "\n".join(f"- {x}" for x in c["text_feedback"]) + "\n"
    return out


def _quoted(hooks) -> str:
    return ", ".join(f'"{x}"' for x in hooks)


def _short(v, most: int) -> str:
    return " ".join(str(v or "").split())[:most]


def checked(raw, c: dict) -> tuple[dict, list[str]]:
    """Claude's answer in a known shape, with only the texts that pass; and what was wrong with the others."""
    from . import clip_covers_names as names
    from . import clip_covers_templates as templates
    raw = raw if isinstance(raw, dict) else {}
    said = templates.said_in(c)
    seen = {cc.plain(x["hook"]) for d in (c.get("texts") or {}).get("directions") or [] for x in d["texts"]}
    stories = [d for d in raw.get("directions") or [] if isinstance(d, dict)][:7]
    given = [(d, x) for d in stories for x in (d.get("texts") if isinstance(d.get("texts"), list) else []) if isinstance(x, dict)]
    plan = {"names": raw.get("names") if isinstance(raw.get("names"), list) else [],
            "options": [{"hook": cc.curly(str(x.get("text") or "")).strip(), "accent": cc.curly(str(x.get("accent") or "")).strip(), "lines": x.get("lines")} for _, x in given]}
    spelled = names.put_right(plan)
    out, best = [], [cc.plain(str(x)) for x in raw.get("best") or [] if str(x).strip()]
    directions = []
    for d in stories:
        mine, tells = [], str(d.get("story") or "").strip().lower()
        tells = tells if tells in templates.CHANGES else "two sides"
        for (of, x), o in zip(given, plan["options"]):
            if of is not d:
                continue
            hook = cc._caps_text(o["hook"])
            bad = cc.hook_problem(hook)
            if not bad and not templates.was_said(str(x.get("from") or ""), said):
                bad = "its \"from\" isn't in transcript.txt. Copy the line it rests on letter for letter."
            if not bad and not _short(x.get("viewer"), 200):
                bad = "it is only about the guest. Put the viewer at stake, or leave it out."
            if not bad and cc.plain(hook) in seen:
                bad = "it was given before."
            if bad:
                out.append(f"\"{hook}\": {bad}")
                continue
            seen.add(cc.plain(hook))
            was = cc.plain(str(x.get("text") or ""))
            try:
                score = max(0, min(100, round(float(x.get("score")))))
            except (TypeError, ValueError):
                score = 0
            mine.append({"id": "t" + uuid.uuid4().hex[:8], "hook": hook, "accent": _accent(hook, cc._caps_text(o["accent"])),
                         "lines": [cc._caps_text(cc.curly(str(v))).strip() for v in o["lines"]][:3] if isinstance(o["lines"], list) else [],
                         "viewer": _short(x.get("viewer"), 200), "change": x.get("change") is True and tells in templates.CHANGES,
                         "trigger": _short(x.get("trigger"), 60), "reason": _short(x.get("reason"), 220), "question": _short(x.get("question"), 160),
                         "from": _short(x.get("from"), 300), "listen": x.get("listen") is True, "score": score,
                         "best": best.index(was) + 1 if was in best else 0})
        if mine:
            story = {k: _short(d.get(k), n) for k, n in (("name", 40), ("emotion", 80), ("belief", 240), ("speaks_to", 200), ("why", 240),
                                                         ("left", 200), ("right", 200), ("full", 200), ("reel", 300))}
            o = {"moment": d.get("moment"), "guest_face": d.get("guest_face"), "host_face": d.get("host_face")}
            cc._tidy_moment(o, c)
            directions.append({"id": "d" + uuid.uuid4().hex[:8], **story, "story": tells, "mood": d.get("mood") if d.get("mood") in cc.MOODS else "emotional",
                               "moment": o["moment"], "guest_face": o["guest_face"], "host_face": o["host_face"], "texts": mine})
    ranked = sorted((x for d in directions for x in d["texts"] if x["best"]), key=lambda x: x["best"])
    for n, x in enumerate(ranked, 1):                  # the ones left out leave no gap
        x["best"] = n
    if directions and not ranked:
        for n, x in enumerate(sorted((x for d in directions for x in d["texts"]), key=lambda x: -x["score"])[:BEST], 1):
            x["best"] = n
    return {"emotion": _short(raw.get("emotion"), 120), "belief": _short(raw.get("belief"), 300), "audience": _short(raw.get("audience"), 300),
            "directions": directions, "titles": [_short(x, 110) for x in raw.get("titles") or [] if str(x).strip()][:3], "names": spelled,
            "at": cc.now()}, out


def _accent(hook: str, accent: str) -> str:
    """The word drawn huge: the one given, if it is in the text; else a name in quote marks, else the last word."""
    if accent and accent in hook:
        return accent
    name = cc.NAMED.search(hook)
    return name[0] if name else hook.split()[-1]


def _together(old: dict | None, new: dict) -> dict:
    """More texts go in front of the ones that were there. Only the newest have a rank among the best."""
    if not old:
        return new
    before = [{**d, "texts": [{**x, "best": 0} for x in d["texts"]]} for d in old["directions"]]
    return {**new, "directions": new["directions"] + before, "names": list(dict.fromkeys(new["names"] + old.get("names", [])))}


def _find(c: dict, tid: str) -> tuple[dict, dict]:
    for d in (c.get("texts") or {}).get("directions") or []:
        for x in d["texts"]:
            if x["id"] == tid:
                return d, x
    raise cc.CoverProblem("One of those texts isn't on the menu any more. Choose again.")


def add(cid: str, text: str, direction: str = "") -> dict:
    """A text the editor typed, with the story it goes with (its feeling, moment, faces and pictures). It is used letter for letter."""
    hook = cc.curly(" ".join(text.split()))
    bad = cc.hook_problem(hook)
    if bad:
        raise cc.CoverProblem(bad)
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        if c["status"] == "working":
            raise cc.CoverProblem("Claude is working on this clip. Wait for it to finish.")
        stories = (c.get("texts") or {}).get("directions") or []
        d = next((d for d in stories if d["id"] == direction), stories[0] if stories and not direction else None)
        if not d:
            raise cc.CoverProblem("Write the texts first, then add your own.")
        d["texts"].insert(0, {"id": "t" + uuid.uuid4().hex[:8], "hook": hook, "accent": _accent(hook, ""), "lines": [], "trigger": "", "reason": "",
                              "question": "", "from": "", "listen": False, "score": 0, "best": 0, "typed": True, "viewer": "",
                              "change": d.get("story", "two sides") != "two sides"})
        cc.save(st)
    learning.note(f'Typed a text of their own: "{hook}"', c["name"])
    return cc.get(cid)


# ------------------------------------------------------------------ 2. the mockups

def mock_up(cid: str, ids: list[str], *, background: bool = True) -> dict:
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise cc.CoverProblem("Tick at least one text first.")
    if len(ids) > MOST_MOCKUPS:
        raise cc.CoverProblem(f"Tick at most {MOST_MOCKUPS} texts at a time.")
    c = cc.get(cid)
    for t in ids:
        _find(c, t)
    _claim(cid, "Looking for the faces that show the feeling of each text…")
    top = [x["hook"] for d in c["texts"]["directions"] for x in d["texts"] if x["best"] and x["id"] not in ids]
    learning.note("Ticked these texts for mockups: " + _quoted(_find(c, t)[1]["hook"] for t in ids) + (". Passed over the bot's favourites " + _quoted(top) if top else ""), c["name"])
    cc._start([cid], background, lambda x: _mock_up(x, ids))
    return cc.get(cid)


def _mock_up(cid: str, ids: list[str]) -> None:
    from . import clip_covers_progress as progress
    from . import clip_covers_stills
    from . import clip_covers_templates as templates
    work = cc.root() / "work" / cid
    c = cc.get(cid)
    chosen = [_find(c, t) for t in ids]
    progress.begin(cid, ["moments", "glance", "mockups"], "mockups")
    cc._step(cid, "moments", "Looking for the faces that show the feeling of each text…")
    try:
        clip_covers_stills.at_moments(cid, work, [d["moment"] for d, _ in chosen])
        cc.tag_photos(work)                            # also photos that came in from Drive since
    except Exception as e:  # noqa: BLE001 - the photos that are there will do
        cc._plain_error(e)
    cc._step(cid, "glance", "A stranger is looking at each picture: is it clear at once why it is there?")
    chosen, unclear = _clear_pictures(chosen, c, work)
    cc._step(cid, "mockups", "Drawing the mockups…")
    st, c = cc.load(), cc.get(cid)
    used = {"host": set(), "guest": set()}
    template = templates.for_clip(c, st)
    sheets = []
    for n, (d, x) in enumerate(chosen, 1):
        o = {"hook": x["hook"], "accent": x["accent"], "lines": x["lines"], "moment": d["moment"], "guest_face": d["guest_face"], "host_face": d["host_face"],
             "mood": d["mood"], "emotion": d["emotion"], "belief": d["belief"], "own_words": True, "from_menu": True, "layout": "duo", "why": x["reason"],
             "story": d.get("story", "two sides") if x.get("change") else "two sides"}
        o["template"] = templates.fitting(o, template)
        bd = {"scene": [{"file": sketch(d["reel"], (1080, 1230))}], "famous": [],
              "support": [{} for _ in range(n - 1)] + [{side: [{"file": sketch(d[side], (1280, 720) if side == "full" else None), "show": d[side]}]
                                                        for side in templates.PICTURES[o["template"]] if d[side]}]}
        o = cc._option_from(o, n, bd, {"mood": d["mood"]}, c, st, used)
        o["wanted"] = {}
        sheets.append({**o, "id": x["id"], "direction": d["name"], "scene": 0, "pictures": {k: d[k] for k in ("left", "right", "full", "reel")},
                       "guest_face": d["guest_face"], "host_face": d["host_face"], "listen": x["listen"], "from": x["from"], "backdrop": bd})
    for m in sheets:
        _draw(cid, m, st, c)
        if m["id"] in unclear:
            m["note"] = f"{UNCLEAR} {m['note']}".strip()
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        was = c.get("editing") or {}
        c.update(mockups=sheets, choosing=True, status=was.get("status") or "choosing", editing=None,
                 message=f"{len(sheets)} mockup{' is' if len(sheets) == 1 else 's are'} ready. Pick up to {MOST_FINAL}, then press Make the final thumbnails.{_name_missing(c)}")
        cc.save(st)


UNCLEAR = "A stranger didn't see at once why this picture is here. Think of a clearer one before you choose it."


def _clear_pictures(chosen: list[tuple[dict, dict]], c: dict, work: Path) -> tuple[list[tuple[dict, dict]], set[str]]:
    """The chosen texts, each with pictures that a stranger gets at one look, and the texts whose picture never got there."""
    from . import clip_covers_glance as glance
    from . import clip_covers_templates as templates
    template, items = templates.for_clip(c), {}
    for n, (d, x) in enumerate(chosen, 1):
        design = templates.fitting({"story": d.get("story", "two sides") if x.get("change") else "two sides"}, template)
        sides = [*(templates.PICTURES[design] if "youtube" in cc.formats_of(c) else ()), *(["reel"] if "instagram" in cc.formats_of(c) else [])]
        items[n] = {"hook": x["hook"], "places": {k: d[k] for k in sides if d.get(k)},
                    "about": f"Feeling: {d['emotion']}. What it rests on: {(d.get('moment') or {}).get('what') or d['belief']}"}
    better, unclear = glance.clear(items, work, c)
    return ([({**d, **{side: _short(p["show"], 200) for side, p in better.get(n, {}).items()}}, x) for n, (d, x) in enumerate(chosen, 1)],
            {chosen[n - 1][1]["id"] for n in unclear})


def _draw(cid: str, m: dict, st: dict, c: dict) -> None:
    """One mockup in the formats this clip is for. A face that gets in the way of the words gives way to the next one, a few times."""
    folder = cc.root() / "work" / cid / "mockups"
    folder.mkdir(parents=True, exist_ok=True)
    c = {**c, "backdrop": m["backdrop"]}
    formats = cc.formats_of(c)
    if "youtube" in formats:
        tried = {m.get("host_photo"), m.get("guest_photo")}
        for _ in range(3):
            rep = cc.render_checked(c, m, 0.5, st, "youtube")[1]
            who = {w for k in ("spacing", "faces") for w in (rep.get(k) or {}).get("who") or []}
            new = {}
            for w in who:
                ranked = cc.ordered_photos(cc.host() if w == "host" else c.get("guest") or "", m["mood"], st, w, c)
                k = next((k for k in ranked if k not in tried and st["photos"][k].get("expression") not in cc.WRONG_FOR.get(m["mood"], ())), None)
                if k:
                    new[f"{w}_photo"] = k
                    tried.add(k)
            if not new:
                break
            m.update(new)
    m["draft"] = m["youtube_draft"] = None
    m["note"] = ""
    for fmt, field in (("youtube", "youtube_draft"), ("instagram", "draft")):
        if fmt not in formats:
            continue
        img, rep = cc.render_checked(c, m, cc.DRAFTS[fmt], st, fmt)
        stamp = hashlib.sha1(json.dumps([m["id"], m["host_photo"], m["guest_photo"], c.get("guest"), m["template"], cc.DRAW_VERSION, cc.now()]).encode()).hexdigest()[:10]
        dest = folder / f"{fmt}-{m['id']}-{stamp}.jpg"
        img.save(dest, quality=88)
        for old in folder.glob(f"{fmt}-{m['id']}-*.jpg"):
            if old != dest:
                old.unlink(missing_ok=True)
        m[field] = cc._rel(dest)
        phone = rep.get("mobile") or {}
        if not phone.get("ok", True):
            m["note"] = "On a phone these words come out small. A shorter text would read better."


def sketch(what: str, size: tuple[int, int] | None = None) -> str:
    """The place of a picture that isn't made yet: a pencil note of what it will show. The same note is drawn once."""
    from .clip_covers_youtube import print_size
    w, h = size or tuple(3 * v for v in print_size())
    folder = cc.root() / "work" / "sketches"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (hashlib.sha1(f"{what}|{w}x{h}|3".encode()).hexdigest()[:16] + ".png")
    if not dest.exists():
        im = Image.new("RGB", (w, h), (222, 218, 208))
        d = ImageDraw.Draw(im)
        for x in range(-h, w, 34):
            d.line((x, h, x + h, 0), fill=(212, 207, 196), width=3)
        d.rectangle((14, 14, w - 15, h - 15), outline=(120, 114, 102), width=5)
        # behind the two on a reel cover only the part between the show's name and their heads is seen
        middle, tall = (0.38, 0.2) if h > w and size else (0.36, 0.36) if size else (0.55, 0.68)      # wide: only the gap between their heads
        room, words = w * (0.4 if size and w > h else 0.84), (what or "A picture").split()
        for big in range(round(h * tall * 0.19), 15, -3):      # as large as fits
            f = cc.font("Inter", big, "SemiBold")
            lines, line = [], ""
            for word in words:
                if line and d.textlength(f"{line} {word}", font=f) > room:
                    lines.append(line)
                    line = word
                else:
                    line = f"{line} {word}".strip()
            lines.append(line)
            if len(lines) * big * 1.25 <= h * tall and all(d.textlength(x, font=f) <= room for x in lines):
                break
        small = cc.font("Inter", max(16, round(min(w, h) * 0.06)), "SemiBold")
        d.text((w / 2, h * 0.1), "PICTURE TO COME", font=small, fill=(120, 114, 102), anchor="mm")
        top = h * middle - len(lines) * big * 1.25 / 2
        for i, line in enumerate(lines):
            d.text((w / 2, top + (i + 0.5) * big * 1.25), line, font=f, fill=(48, 45, 40), anchor="mm")
        im.save(dest)
    return cc._rel(dest)


def only_wanted(c: dict) -> bool:
    """Take the format a clip is no longer for off its mockups (Shashank, 2026-12-28: "it should not mock up shorts covers if i have selected
    YT Thumbs and vice versa"). Returns whether one of them still has to be drawn in the format it is for now."""
    lacks = False
    for m in c.get("mockups") or []:
        for fmt, field in (("youtube", "youtube_draft"), ("instagram", "draft")):
            if fmt not in cc.formats_of(c):
                m[field] = None
            elif not m.get(field):
                lacks = True
    return lacks


def redraw(cid: str) -> None:
    """The mockups again, after the guest got a name: it stands on them, and their photos may have moved to it."""
    st, c = cc.load(), cc.get(cid)
    if not c.get("mockups"):
        return
    keys = cc.ordered_photos(c["guest"], c["mockups"][0]["mood"], st, "guest", c) if c.get("guest") else []
    for i, m in enumerate(c["mockups"]):
        if m.get("guest_photo") not in keys:
            m["guest_photo"] = keys[i % len(keys)] if keys else ""
        _draw(cid, m, st, c)
    cc._update(cid, mockups=c["mockups"])


def choosing(c: dict) -> bool:
    """Is the clip at the menu or its mockups, so that they come before the covers that were finished earlier? Shashank, 2026-12-28, with three
    new mockups behind a closed line: "i chose new texts it still shows the old ones"."""
    if not c.get("texts"):
        return False
    if "choosing" in c or not c.get("options"):
        return c.get("choosing", True)
    done = {o.get("hook") for o in c["options"]}                # a clip from before this was written down
    return bool(c.get("mockups")) and not any(m["hook"] in done for m in c["mockups"])


# ------------------------------------------------------------------ 3. the finished ones

def finish(cid: str, ids: list[str], *, background: bool = True) -> dict:
    from . import clip_covers_templates as templates
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise cc.CoverProblem("Pick at least one mockup first.")
    if len(ids) > MOST_FINAL:
        raise cc.CoverProblem(f"Pick at most {MOST_FINAL} mockups.")
    c = cc.get(cid)
    have = {m["id"]: m for m in c.get("mockups") or []}
    if any(x not in have for x in ids):
        raise cc.CoverProblem("One of those mockups isn't there any more. Choose again.")
    keep_these = ("id", "hook", "accent", "lines", "moment", "guest_face", "host_face", "mood", "emotion", "belief", "host_photo", "guest_photo", "pictures", "why", "story")
    _claim(cid, "Starting…", want="covers", final=[{k: have[x].get(k) for k in keep_these} for x in ids], template=templates.for_clip(c))
    left = [m["hook"] for x, m in have.items() if x not in ids]
    learning.note("Chose these mockups for the final thumbnails: " + _quoted(have[x]["hook"] for x in ids) + (". Turned down " + _quoted(left) if left else ""), c["name"])
    cc._start([cid], background)
    return cc.get(cid)


def for_plan(chosen: list[dict]) -> str:
    """What Claude is told about the mockups the editor chose, when it plans the finished covers."""
    out = ("\nThe editor has already chosen these covers from mockups. Option 1 is the first one, and so on. Keep each one's words letter for letter, its "
           "moment, its faces and its feeling, and plan the rest around them. They may share a moment. The pictures were described to the editor "
           "in a few words: keep to that idea, and fill in everything the picture finder needs. If one of them can't be photographed, take the closest "
           "scene that still shows exactly what the words say, never a symbol. The reel ideas are scene_ideas 1, 2 and 3, in this order.\n")
    for n, x in enumerate(chosen, 1):
        p, m = x.get("pictures") or {}, x.get("moment") or {}
        out += (f"- Option {n}: \"{x['hook']}\" (payoff \"{x['accent']}\"). Feeling: {x['emotion']}. Belief behind it: {x['belief']}"
                + (f" Moment: {cc._clock(m['start'])} to {cc._clock(m['end'])}, {m['what']}" if m else "")
                + f"\n  story: {x.get('story') or 'two sides'}; left picture: {p.get('left')}; right picture: {p.get('right')}; full picture: {p.get('full')}; reel cover: {p.get('reel')}\n")
    return out


def keep(o: dict, x: dict) -> None:
    """A planned cover gets back what the editor chose, whatever the plan says."""
    o.update({k: x.get(k) for k in ("hook", "accent", "lines", "mood", "emotion", "belief")}, own_words=True, from_menu=True)
    if x.get("story"):
        o["story"] = x["story"]                        # so it keeps the design of its mockup
    if x.get("moment"):
        o["moment"] = {**x["moment"]}
    for k in ("guest_face", "host_face", "host_photo", "guest_photo"):
        if x.get(k):
            o[k] = x[k]
