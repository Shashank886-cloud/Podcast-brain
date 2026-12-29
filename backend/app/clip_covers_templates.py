"""The templates of the YouTube thumbnail. Shashank, 2026-12-23, about two of the five he was shown: "along with our previous
template which we are using right now, I want you to build these templates in podcast brain as well, there should be a toggle
... where the user can choose a template before the images are generated and once the images are generated, there should be a
drop down menu in individual thumbnails where the user can change the design if they want to".

- "Two photos" is the one used so far (clip_covers_youtube.py draws it): both of them, a headline, two tilted prints. Only for a text that tells
  a change (fitting): "We need to make sure this template is ONLY used in texts that show transformation of some kind" (Shashank, 2026-12-28).
- "One quote": the guest alone, close up on the right, beside the words. Covers made in it get the guest's own words, taken from the
  transcript and checked against it. The words always stand in double quotes, with "FT." and the guest's name under them.
- "Full picture": one picture fills the thumbnail behind them both, with the headline at the bottom, its end on yellow. The picture
  is a thing or somebody everyone knows, never a place or an event: a wedding behind them would say they were there.

The template is chosen on the page (settings), can be another one for one clip, and can be changed on each finished thumbnail.
That changes the design only: the text and the photos stay. A picture the new design needs and the cover doesn't have yet is found then.
"""
from __future__ import annotations

import difflib
import hashlib
import itertools
import json
import random
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import clip_covers as cc
from . import clip_covers_story
from . import clip_covers_youtube as yt

W, H = yt.W, yt.H
TEMPLATES = {
    "prints": {"label": "Two photos", "about": "Both of them, a big headline and two photo prints: before and after. Only for texts that show a change; the others get Full picture."},
    "quote": {"label": "One quote", "about": "The guest alone, close up, beside their own words from the clip."},
    "full": {"label": "Full picture", "about": "One strong picture fills the thumbnail behind both of them, with the headline at the bottom."},
}
DEFAULT = "prints"
YELLOW = cc.STYLES["Blueprint"]["band"]
WHITE, BLACK = yt.WHITE, yt.BLACK

# Measured from the two examples Shashank chose, in 1280 x 720 units.
QUOTE = {"cx": 975, "top": 136, "face": 418,                      # the guest: face centre, top and height
         "x": 70, "maxw": 520, "cap": 140, "small": 84, "lead": 1.27,      # the words: left edge, widest, tallest and small capitals, line to line
         "head": 104, "foot": 58, "tall": 578, "middle": 341}     # above them the quote mark, below the name; room for it all
LEAST = 0.55                   # a full picture is never drawn smaller than this share of the thumbnail
GAP = (335, 52, 945, 452)      # the full picture's own place: between the two, under the tab and above the words
TAB = {"tall": 46, "most": 400}                                 # the logo and the guest's name, top middle
FULL = {"cx": {"guest": 176, "host": 1106}, "top": 112, "face": 346,
        "bottom": 691, "maxw": 800, "cap": 80, "line": 60, "gap": 25}      # the yellow box's lowest edge, the words' sizes
NARROW = 0.8                                                      # how narrow a long line may be drawn, so it stays tall
GRAIN = 4.0                                                       # a photo with more grain than this is calmed (_calmed)
CALM_VERSION = 1
# The menu's stand-ins (see CREDITS.md there): two cartoon crash test dummies, where their faces are, and stock pictures.
NAME_IT = "The guest's name goes under the words as “FT.”: type it under Guest."
STAND_INS = Path(__file__).with_name("stand_ins")
DUMMY_FACE = (0.30, 0.152, 0.41, 0.365)
SAMPLE_SCALE = 0.75
SAMPLE_VERSION = 3                                                # bump when a template's drawing changes, so the menu shows it as it is


def of(o: dict) -> str:
    """The template a cover is drawn in. A cover from before there were templates has the one used then."""
    return o["template"] if o.get("template") in TEMPLATES else DEFAULT


def words_on(o: dict) -> tuple[str, str, bool]:
    """(the words on this thumbnail, the main one, whether they are a quote of the guest's). A cover has one text, whatever its design: "When i
    change the template on a thumbnail THE TEXT REMAINS THE SAME" (Shashank, 2026-12-23). "One quote" draws double quotes around any
    text (Shashank, 2026-12-28, asked about words the guest never said: "yes i'm okay with that"); this says whether it is known that they did."""
    s = checked(o) or {}
    return o.get("hook") or "", o.get("accent") or "", of(o) == "quote" and bool(s.get("from") or s.get("own"))


def checked(o: dict) -> dict | None:
    """What is known about whether the guest says the words on this cover: {"words", "from": the line in the clip, or "" when they don't,
    "own": typed by the editor as the quote}. None when nobody has looked yet, or the words have changed since."""
    s = o.get("said") or {}
    return s if s and cc.plain(s.get("words") or "") == cc.plain(o.get("hook") or "") else None


def for_clip(c: dict, st: dict | None = None) -> str:
    """The template new covers of this clip get: the clip's own choice, else the one chosen on the page."""
    mine = c.get("template") or ((st or cc.load()).get("settings") or {}).get("template")
    return mine if mine in TEMPLATES else DEFAULT


CHANGES = tuple(k for k, change in yt.STORIES.items() if change)      # the stories that are a transformation


def fitting(o: dict, template: str) -> str:
    """The template this cover gets when the clip's is `template`: two photos only when it tells a change, else one full picture."""
    return "full" if template == "prints" and o.get("story") not in CHANGES else template


def known(template: str) -> str:
    if template not in TEMPLATES:
        raise cc.CoverProblem(f"Choose one of the templates: {', '.join(v['label'] for v in TEMPLATES.values())}.")
    return template


def choose(cid: str, template: str) -> dict:
    """The template for this clip's next covers. Thumbnails that are there already stay as they are (change)."""
    known(template)
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        if c["status"] == "working":
            raise cc.CoverProblem("Claude is working on this clip. Wait for it to finish.")
        c["template"] = template
        cc.save(st)
    return cc.get(cid)


# ------------------------------------------------------------------ what each template needs from Claude

FOCUS = {"prints": "so the story and its two pictures are what people will see. It is only for covers that tell a transformation, so look for those first; "
                   "an option whose story is \"two sides\" gets the \"Full picture\" design, and its full_picture is what people will see",
         "quote": "so the three quotes are what people will see: find the strongest lines the guest says",
         "full": "so full_picture is what people will see, with the hook under it on two short lines (the second stands on yellow and has "
                 "room for about 12 letters)"}
QUOTE_ASK = """quote: {{"words": "...", "accent": "...", "from": "..."}}, for the "One quote" design: the guest alone, close up, beside
     their own words, in quote marks and with their name under them. So it is something the GUEST really says in this clip, never
     {host} (work out from the conversation who is speaking).
       * from: that line as it stands in transcript.txt, copied letter for letter, without the times.
       * words: the line in English, AT MOST {max_words} words. Word for word when it was said in English (part of a sentence is fine, as
         long as it still means the same); a faithful translation when it wasn't. Never sharper than what was said. Punctuation as
         it is spoken ("My life, my decision.").
       * accent: the one word of it that carries it, copied from words. It is drawn in yellow, on a line of its own.
     Short and personal is strongest: a belief, a refusal, a confession. Every option has a different one."""
FULL_ASK = """full_picture: {{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}}, filled in like left_picture
     (show: exactly what is in the picture; articles: 3 to 5 exact titles of English Wikipedia articles whose own photos show it; search: 2
     searches of 1 or 2 plain English nouns; who: the full name when it is a real person, else ""; scene: ALWAYS, unless it is a real person, the picture that would tell this moment best, described exactly for an AI picture
     maker: the one thing in the middle, what is behind it, the light, dark and moody around it; from: the words in the transcript it comes
     from), for the "Full picture" design: ONE wide
     photo fills the whole thumbnail behind the guest and {host}, with the hook under it. Their heads cover the left and the right
     third and the words the bottom, so only the middle is seen.
       * """ + clip_covers_story.KNOWN + """
       * One small scene, thing or person that fits in the middle, large and in strong colours, that shows what the hook says in half a second.
       * A real place only when the words are about it or about what people do there. Never the guest or {host} in it, no text. A named person: close up and
         alone, on a stage or at an event of their own.
       * Built from the concrete things that are said, never a worn-out symbol: no chess piece, hourglass, clock, light bulb, crossroads
         or road sign.
     Every option has a different one."""
IDEAS_PROMPT = """YouTube thumbnails of a podcast clip are being drawn in the "{label}" design, and that needs something they don't have yet.
Read transcript.txt in this folder: what is said in the clip, with times, often Hindi and English mixed. The host is {host}, the guest
is {guest}. The clip: {why}

For each thumbnail below give
   - {ask}

{items}

Answer with one JSON block and nothing after it:
```json
{{"options": [{{"n": 1, {shape}}}]}}
```"""
PICTURE = '{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}'
SHAPE = {"prints": f'"story": "...", "left_picture": {PICTURE}, "right_picture": {PICTURE}',
         "quote": '"quote": {"words": "...", "accent": "...", "from": "..."}', "full": f'"full_picture": {PICTURE}'}
PICTURES = {"prints": ("left", "right"), "quote": (), "full": ("full",)}      # the places with a picture in each design


SAID_PROMPT = """A YouTube thumbnail of a podcast clip shows the guest, {guest}, alone beside the words "{words}", with their name under them.
The words only get quote marks when {guest} really says this in the clip.

Read transcript.txt in this folder: what is said in the clip, with times, often Hindi and English mixed. The host is {host}.

Does {guest} say this: these words, or a sentence with these words in it, or the same thing in Hindi? Not when it is {host} who says it (work
out from the conversation who is speaking), and not when the words sum up, sharpen or turn around what is said.

Answer with one JSON block and nothing after it. from is the line as it stands in transcript.txt, copied letter for letter, without the
times, or "" when {guest} doesn't say it:
```json
{{"from": "..."}}
```"""


def ask_for(template: str) -> str:
    """What Claude gives for this design, as it stands in the plan's question."""
    from . import clip_covers_story as story
    if template == "prints":
        return story.ASK.format(stories=", ".join(story.STORIES), host=cc.host())
    return (QUOTE_ASK if template == "quote" else FULL_ASK).format(host=cc.host(), max_words=cc.MAX_WORDS)


def was_said(line: str, said: str) -> bool:
    """Whether this line is in what is said in the clip, give or take a word."""
    a, b = cc.plain(line).split(), cc.plain(said).split()
    if not a:
        return False
    match = difflib.SequenceMatcher(None, autojunk=False)
    match.set_seq2(a)
    for i in range(max(1, len(b) - len(a) + 1)):
        match.set_seq1(b[i:i + len(a)])
        if match.real_quick_ratio() >= 0.8 and match.ratio() >= 0.8:
            return True
    return False


def _quote_problem(q, said: str) -> str:
    """What is wrong with a quote, in words for Claude, or nothing."""
    q = q if isinstance(q, dict) else {}
    words = _bare(q.get("words"))
    bad = cc.hook_problem(words)
    if bad:
        return f"the quote \"{words}\" breaks the word rules. {bad}"
    if not was_said(str(q.get("from") or ""), said):
        return f"the quote \"{words}\": its \"from\" isn't in the transcript. Quote only what the guest really says there."
    return ""


def _bare(words) -> str:
    return str(words or "").strip().strip('"“”„«»').strip()


def quote_of(q, said: str) -> dict | None:
    """A quote in a known shape; None when it breaks a word rule or nobody says it in the clip."""
    if _quote_problem(q, said):
        return None
    words, accent = _bare(q["words"]), _bare(q.get("accent"))
    low = [w.lower().strip("?!.,") for w in words.split()]
    if not accent or any(w.lower().strip("?!.,") not in low for w in accent.split()):
        accent = words.split()[-1]
    return {"words": words, "accent": accent, "from": str(q["from"]).strip()[:300]}


def typed_quote(words: str) -> dict:
    """The editor typed these words as the quote, and knows what was said (checked)."""
    return {"words": words, "from": "", "own": True}


def put_quote(o: dict) -> None:
    """The guest's line becomes the text of a planned cover, unless the editor typed its text."""
    q = o.get("quote")
    if q and not o.get("own_words"):
        o.update(hook=q["words"], accent=q["accent"], said={"words": q["words"], "from": q["from"]})


def ask_whether_said(c: dict, words: str, folder: Path) -> dict | None:
    """Whether the guest says this in the clip (checked). The line has to be in the transcript. None when Claude couldn't be asked."""
    _transcript(c, folder)
    try:
        reply = cc._json(cc._ask(folder, SAID_PROMPT.format(guest=_guest(c), host=cc.host(), words=words)))
    except cc.CoverProblem:
        return None
    line = str(reply.get("from") or "").strip()[:300] if isinstance(reply, dict) else ""
    return {"words": words, "from": line if was_said(line, said_in(c)) else ""}


def _guest(c: dict) -> str:
    return cc.shown_guest(c) or "the guest"


def _transcript(c: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "transcript.txt").write_text(f"# Clip: {c['name']}\n" + cc.transcript_text(c) + "\n", encoding="utf-8")


def said_in(c: dict) -> str:
    return " ".join(t["text"] for t in c.get("transcript") or [])


def problems(o: dict, i: int, template: str, said: str) -> list[str]:
    """What this design can't do without and one planned cover doesn't have."""
    if template == "quote" and not o.get("own_words"):
        bad = _quote_problem(o.get("quote"), said)
        return [f"Option {i}: {bad}"] if bad else []
    p = o.get("full_picture")
    if template == "full" and not (isinstance(p, dict) and str(p.get("show") or "").strip() and p.get("articles")):
        return [f"Option {i}: full_picture needs \"show\" and \"articles\"."]
    return []


def tidy(o: dict, said: str) -> None:
    """The templates' part of one planned cover, in a known shape."""
    from . import clip_covers_story as story
    p = o.get("full_picture")
    o["quote"] = quote_of(o.get("quote"), said)
    o["full_picture"] = story.wanted(p) if isinstance(p, dict) else None


def lacks(o: dict, template: str) -> bool:
    if template == "quote":
        return not o.get("quote") and not o.get("own_words")
    return not any(o.get(f"{side}_picture") for side in PICTURES[template])


def fill(opts: dict[int, dict], template: str, folder: Path, c: dict, why: str) -> None:
    """Ask Claude for what this design needs, for the covers ({number: planned cover}) that don't have it. What isn't good is left out."""
    from . import clip_covers_story as story
    gone = {n: o for n, o in opts.items() if lacks(o, template)}
    if not gone:
        return
    _transcript(c, folder)
    text = IDEAS_PROMPT.format(label=TEMPLATES[template]["label"], host=cc.host(), guest=cc.shown_guest(c) or "not named", why=why,
                               ask=ask_for(template), items="\n".join(f"- Thumbnail {n}, which now says \"{o.get('hook')}\"" for n, o in gone.items()),
                               shape=SHAPE[template])
    try:
        reply = cc._json(cc._ask(folder, text))
    except cc.CoverProblem:
        return
    for x in reply.get("options") or []:
        o = gone.get(x.get("n")) if isinstance(x, dict) else None
        if o is None:
            continue
        x = {**x}
        story.tidy(x)
        tidy(x, said_in(c))
        o.update({f: x[f] for f in (("quote",) if template == "quote" else ("full_picture",) if template == "full"
                                    else ("story", "left_picture", "right_picture")) if x.get(f)})


# ------------------------------------------------------------------ another design for a finished thumbnail

def change(cid: str, n: int, template: str, *, background: bool = True) -> dict:
    """Another design for one finished thumbnail (Shashank: "a drop down menu in individual thumbnails where the user can change the
    design"). Its text and photos stay as they are, always, and its pictures stay with it, so changing back brings back exactly what was
    there. A picture the new design needs and this cover doesn't have yet is found first, and beside a guest alone it is looked up once
    whether they say the words (words_on); otherwise the new design is there at once."""
    from . import clip_covers_story as story
    from . import clip_covers_learning as learning
    known(template)
    with cc._lock:
        st, c = cc._editable(cid)
        o = cc._opt(c, n)
        if "youtube" not in cc.formats_of(c):
            raise cc.CoverProblem("Templates are for YouTube thumbnails, and this clip is for a reel cover only.")
        if of(o) == template:
            return c
        search = not checked(o) if template == "quote" else \
            not any(o.get(side) or story._found(c, n, side) for side in PICTURES[template])
        if search:
            if cc.busy():
                raise cc.CoverProblem("Claude is working on another clip. Change this design when it has finished.")
            cc._running.add(cid)
            c.update(editing={"status": c["status"], "message": c.get("message") or ""}, status="working", started_at=cc.now(),
                     message=f"Getting cover {n} ready for the \"{TEMPLATES[template]['label']}\" template…")
            cc.save(st)
    learning.note(f'Changed the design of "{o.get("hook")}" from {TEMPLATES[of(o)]["label"]} to {TEMPLATES[template]["label"]}', c["name"])
    if search:
        cc._start([cid], background, lambda x: _change(x, n, template))
    else:
        cc.draw_option(cid, n, prepare(c, o, template)[0])
        cc._update(cid, message=_done(cid, n, c["status"], []))
    return cc.get(cid)


def _change(cid: str, n: int, template: str) -> None:
    """Find what the new design needs, then draw it. If anything goes wrong on the way, the job runner leaves the cover as it was."""
    c = cc.get(cid)
    before = c["editing"]
    new, notes = prepare(c, cc._opt(c, n), template)
    cc._update(cid, message=f"Drawing cover {n}…")
    cc.draw_option(cid, n, new)
    cc._update(cid, status=before["status"], editing=None, message=_done(cid, n, before["status"], notes))


def _done(cid: str, n: int, status: str, notes: list[str]) -> str:
    """What the page says after a change of design."""
    c = cc.get(cid)
    o = cc._opt(c, n)
    left = cc._missing({"makes": "youtube", "options": [o], "backdrop": {"notes": notes}})
    if of(o) == "quote" and not words_on(o)[2]:
        left += (f" They stand in quote marks, but {_guest(c)} doesn't say exactly this in the clip." if checked(o) else
                 f" They stand in quote marks, but Claude couldn't check whether {_guest(c)} says this in the clip.")
    if of(o) == "quote" and not cc.shown_guest(c):
        left += " " + NAME_IT
    if of(o) == "prints" and o.get("story") not in CHANGES:
        left += " This design is meant for texts that show a change, and this one doesn't: Full picture suits it better."
    again = " Download it again to get it in 4K." if status == "picked" else ""
    return f"Cover {n} is now in the \"{TEMPLATES[of(o)]['label']}\" template, with the same words.{left}{again}"


def prepare(c: dict, o: dict, template: str) -> tuple[dict, list[str]]:
    """(the settings that put this cover in another design, what the picture library couldn't answer). Never its text. A picture it doesn't
    have yet is found first. Nothing on the cover is changed here."""
    from . import clip_covers_edits as edits
    from . import clip_covers_story as story
    cid, n, work = c["id"], o["n"], cc.root() / "work" / c["id"]
    new, notes, sides = {"template": template}, [], PICTURES[template]
    if template == "quote":
        if not checked(o):
            cc._update(cid, message=f"Checking whether {_guest(c)} says these words in the clip…")
            new["said"] = ask_whether_said(c, o.get("hook") or "", work / "plan")
        return new, notes
    if any(o.get(side) for side in sides):
        return new, notes
    found = {side: story._found(c, n, side) for side in sides}
    if any(found.values()):                            # pictures found before for this design come back
        return {**new, **{side: (found[side] or [None])[0] for side in sides}}, notes
    planned = {"hook": o.get("hook") or "", **{f"{side}_picture": (o.get("wanted") or {}).get(side) for side in story.PLACES}}
    if lacks(planned, template):
        cc._update(cid, message="Claude is thinking of a picture…")
        fill({n: planned}, template, work / "plan", c, (c.get("plan") or {}).get("why") or "")
    places = {side: {"id": story.place_id(n, side), "hook": planned["hook"], "wide": side == "full", **planned[f"{side}_picture"]}
              for side in sides if planned.get(f"{side}_picture")}
    cc._update(cid, message="Finding a strong picture to put behind them…" if template == "full" else "Finding the two pictures that tell the story…")
    got = story.look(list(places.values()), work / "backdrop", (c.get("guest"), cc.host()), notes=notes) if places else {}
    for side, place in places.items():
        pics = got.get(place["id"]) or []
        if pics:
            edits._remember(cid, n, side, pics)
            new[side] = pics[0]
    new["wanted"] = {**(o.get("wanted") or {}), **{side: planned[f"{side}_picture"] for side in places}}
    if planned.get("story"):
        new.update(story=planned["story"], arrow=yt.STORIES[planned["story"]])
    return new, notes


# ------------------------------------------------------------------ breaking the words into lines

def _breaks(text: str) -> list[list[str]]:
    """Every way to put these words on lines."""
    ws = text.split()
    if not ws:
        return [[]]
    return [[" ".join(ws[a:b]) for a, b in zip((0, *cuts), (*cuts, len(ws)))]
            for n in range(len(ws)) for cuts in itertools.combinations(range(1, len(ws)), n)]


def _wide(text: str, name: str, weight: str) -> float:
    """How wide a line is for capitals one unit tall."""
    f = cc.font(name, 400, weight)
    m = f.getbbox(text, anchor="ls")
    return (m[2] - m[0]) / cc._cap(f)


def quote_lines(words: str, accent: str, planned: list | None = None) -> list[tuple[str, bool]]:
    """The quote on up to five lines, as large as its place allows: [(line, whether it is the main one)]. The main word has a line of
    its own, and a line rather ends where the sentence pauses. planned: the lines Claude would break it into, so words that belong
    together stay together ("a news story"); used when they are these very words and hardly smaller."""
    top, big, bottom = (cc._caps_text(t) for t in cc.three_lines(words, accent))
    best, score = [], None
    for a, b in itertools.product(_breaks(top), _breaks(bottom)):
        lines = a + ([big] if big else []) + b
        cap = _quote_cap(lines)
        pauses = sum(x[-1] in ",.;:!?" for x in lines[:-1])
        uneven = max(map(len, lines)) - min(map(len, lines))
        s = (round(cap / 4), pauses, -len(lines), -uneven)
        if score is None or s > score:
            best, score = [(t, False) for t in a] + ([(big, True)] if big else []) + [(t, False) for t in b], s
    mine = [cc._caps_text(" ".join(str(x).split())) for x in planned or []]
    if len(mine) > 1 and " ".join(mine) == cc._caps_text(" ".join(words.split())) and big in mine and best \
            and _quote_cap(mine) >= 0.8 * _quote_cap([t for t, _ in best]):
        at = mine.index(big)
        return [(t, i == at) for i, t in enumerate(mine)]
    return best


def _quote_cap(lines: list[str]) -> float:
    """How tall the capitals of these lines can be, all the same: by the widest line, and by the room from top to bottom. Only a
    line that would get small is drawn narrower instead."""
    room = (QUOTE["tall"] - QUOTE["head"] - QUOTE["foot"]) / (len(lines) * QUOTE["lead"])
    wide = QUOTE["maxw"] / max(_wide(t, "Oswald", "Bold") * (1 + 2 * yt.HEAVIER) for t in lines)
    return min(QUOTE["cap"], room, wide if wide >= QUOTE["small"] else min(QUOTE["small"], wide / NARROW))


def two_lines(hook: str, accent: str) -> tuple[str, str]:
    """The headline on two lines that are about as wide as each other, the end of it on the yellow one. The first one rather ends where the
    sentence pauses ("My life, / my decision.")."""
    ws = cc._caps_text(hook).split()
    if len(ws) < 2:
        return "", " ".join(ws)
    ways = [(" ".join(ws[:i]), " ".join(ws[i:])) for i in range(1, len(ws))]
    main = [w.strip("?!.,") for w in cc._caps_text(accent).split()]

    def cuts(way: tuple[str, str]) -> bool:
        """Two main words that belong together ("₹50 crore") never end up on two lines."""
        return [way[0].split()[-1].strip("?!.,"), way[1].split()[0].strip("?!.,")] == main
    return min([w for w in ways if not cuts(w)] or ways,
               key=lambda w: abs(_wide(w[0], "Inter", "Black") * FULL["line"] - _wide(w[1], "Inter", "Black") * FULL["cap"])
               - (400 if w[0][-1] in ",.;:!?" else 0))


# ------------------------------------------------------------------ drawing

def _line(canvas: Image.Image, text: str, x: float, y: float, cap: float, colour, s: float, *, font: str, weight: str, most: float,
          heavier: float = 0.0, centred: bool = False, box=None) -> dict:
    """One line of capitals this tall, from its top: narrower when it is too wide, and smaller only after that. box: a colour behind it.
    Returns what was drawn: its height, its box in thumbnail units, and how well it can be read (contrast)."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    z = max(12, round(cap * s * 400 / cc._cap(cc.font(font, 400, weight))))
    while True:
        f = cc.font(font, z, weight)
        k = max(1, round(z * heavier)) if heavier else 0
        m = f.getbbox(text, anchor="ls")
        q = min(1.0, most * s / (m[2] - m[0] + 2 * k))
        if (cc._cap(f) <= cap * s + 0.5 and q >= NARROW) or z <= 12:
            break
        z -= 1
    ink = Image.new("L", (m[2] - m[0] + 4 * k + 4, m[3] - m[1] + 4), 0)
    ImageDraw.Draw(ink).text((2 * k + 2 - m[0], 2 - m[1]), text, font=f, fill=255, anchor="ls")
    if k:                                              # heavier letters: wider, not rounder, so their corners stay crisp
        ink = Image.fromarray(cv2.dilate(np.asarray(ink), np.ones((1, 2 * k + 1), np.uint8)))
    b = ink.getbbox() or (0, 0, 1, 1)
    ink = ink.crop((b[0], 0, b[2], ink.height))
    if q < 1:
        ink = ink.resize((max(1, round(ink.width * q)), ink.height), Image.LANCZOS)
    tall = cc._cap(f)
    left, base = round(x * s - (ink.width / 2 if centred else 0)), round(y * s) + tall
    if box:
        dx, dy = round(0.30 * tall), round(0.24 * tall)
        ImageDraw.Draw(canvas).rectangle((left - dx, base - tall - dy, left + ink.width + dx, base + dy), fill=box)
    behind = np.asarray(canvas.crop((left, base - tall, left + ink.width, base)).convert("RGB"), np.float32).reshape(-1, 3)
    ground = np.percentile(behind, 92 if cc._lum(colour) > 0.3 else 8, axis=0)          # the part of it that is hardest to read on
    canvas.paste(colour, (left, base + m[1] - 2), ink)
    return {"cap": tall, "box": (left / s, (base - tall) / s, (left + ink.width) / s, base / s),
            "contrast": float(cc._ratio(cc._lum(colour), cc._lum(tuple(float(v) for v in ground))))}


def _stand(st: dict, key: str, who: str, toward: str, cx: float, top: float, face: float) -> dict | None:
    """One person with their face in this place, looking that way: what clip_covers_youtube draws a person from."""
    import numpy as np  # noqa: PLC0415
    got = yt._person(st, key, toward)
    if not got:
        return None
    lay, (x, y, w, h) = got
    iw, ih = lay["a"].size
    r = face / max(1.0, h * ih)
    if (np.asarray(lay["a"].reduce(4), np.uint8)[:2] > 128).any() and y * ih * r < top:       # the photo cuts the head off
        top = max(60, y * ih * r)
    return {"who": who, "lay": lay, "r": r, "x0": cx - (x + w / 2) * iw * r, "y0": top - y * ih * r, "cx": cx, "top": top}


def _finish(arr) -> Image.Image:
    import numpy as np  # noqa: PLC0415
    arr = arr + np.random.default_rng(7).random((*arr.shape[:2], 1), np.float32)      # a hair of grain, so dark blends never band
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def _down(arr, y0: float, y1: float, share: float, s: float) -> None:
    """The bottom settles into the dark."""
    import numpy as np  # noqa: PLC0415
    arr *= 1 - share * yt._smooth(np.arange(arr.shape[0], dtype=np.float32)[:, None, None] / s, y0, y1)


def _quoted(lines: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """The lines as they stand inside double quotes: marks around the whole text are drawn anyway, and a name keeps single ones (‘3 PEG’)."""
    text = "\n".join(t for t, _ in lines)
    if text.startswith("“") and text.endswith("”") and text.count("“") == 1:
        text = text[1:-1]
    return [(t, m) for t, (_, m) in zip(text.replace("“", "‘").replace("”", "’").split("\n"), lines)]


def draw_quote(c: dict, o: dict, s: float, st: dict):
    """(the thumbnail, the checklist): the guest alone beside their own words."""
    import numpy as np  # noqa: PLC0415
    w, h = round(W * s), round(H * s)
    guest = _stand(st, o.get("guest_photo") or "", "host", "left", QUOTE["cx"], QUOTE["top"], QUOTE["face"])      # "host": the right-hand side
    arr = yt._wall([guest] if guest else [], w, h, s)
    xs = np.arange(w, dtype=np.float32)[None, :, None] / s
    arr *= 0.62 + 0.38 * yt._smooth(xs, 420, 820)
    column = arr[:, : round((QUOTE["x"] + QUOTE["maxw"]) * s)].mean(-1)
    arr *= min(1.0, 52 / max(1.0, float(np.percentile(column, 95))))                  # a bright room never makes the words weak
    if guest:
        yt._add_person(arr, guest, s)
    _down(arr, 560, 730, 0.8, s)
    canvas = _finish(arr)
    del arr

    # Shashank, 2026-12-28: the HM logo "on top in the center of the frame like the others", "FT." and the guest where the logo was, and "the
    # main text should be in double quotes".
    words, accent, _ = words_on(o)
    lines = _quoted((quote_lines(words, accent, o.get("lines")) if words else []) or [("", False)])
    cap = _quote_cap([t for t, _ in lines[:-1]] + [lines[-1][0] + "”"]) if words else 0
    step = cap * QUOTE["lead"]
    y = max(TAB["tall"] + 24.0, QUOTE["middle"] - (len(lines) * step + QUOTE["foot"]) / 2)
    hang = _wide(yt.apart("“"), "Oswald", "Bold") * cap + 5
    left = max(QUOTE["x"], yt.FRAME + 14 + hang)       # large words move in a little, so the mark keeps clear of the frame
    drawn = []
    for i, (text, main) in enumerate(lines if words else []):
        colour = YELLOW if main else WHITE
        if i == 0:                                     # it hangs to the left, so every line still starts at the same edge
            _line(canvas, yt.apart("“"), left - hang, y, cap, colour, s, font="Oswald", weight="Bold", most=200, heavier=yt.HEAVIER)
        drawn.append(_line(canvas, yt.apart(text + ("”" if i == len(lines) - 1 else "")), left, y, cap, colour, s, font="Oswald", weight="Bold",
                           most=QUOTE["maxw"], heavier=yt.HEAVIER))
        y += step
    name = cc.shown_guest(c)
    if name:
        _line(canvas, f"FT. {name.upper()}", left + 9, y + 26, 27, BLACK, s, font="Oswald", weight="SemiBold", most=QUOTE["maxw"] - 18, box=YELLOW)
    logo = cc.hm_plate(TAB["tall"] * s)
    canvas.paste(logo, (round((canvas.width - logo.width) / 2), round(yt.FRAME * s)), logo)
    yt._frame(canvas, s)

    right = max((x["box"][2] for x in drawn), default=0)
    reach = _reach(guest, drawn[0]["box"][1], drawn[-1]["box"][3]) if guest and drawn else None
    clear = reach is None or reach >= right + 8
    tall, worst = min((x["cap"] for x in drawn), default=0), min((x["contrast"] for x in drawn), default=99.0)
    return canvas, cc._mobile({
        "hierarchy": {"ok": True, "note": f"every line {tall} px tall, the main one in yellow"},
        "tracking": {"ok": True, "note": "Oswald, drawn a little heavier"},
        "leading": {"ok": True, "note": f"{QUOTE['lead'] - 1:.0%} of the capitals between the lines"},
        "alignment": {"ok": True, "note": "every line starts at the same edge"},
        "contrast": {"ok": worst >= cc.MIN_CONTRAST, "note": f"at least {worst:.1f} to 1"},
        "spacing": {"ok": clear, "note": "the words are clear of the guest" if clear else "a hand or a sleeve of the guest shows behind the words: "
                    "choose another photo", "who": [] if clear else ["guest"]},
        "_people": ([("guest", guest, QUOTE["face"], "left")] if guest else [], st, {"guest": o.get("guest_photo") or ""}),
        "_caps": (0, tall)}, "youtube", w, QUOTE["face"] * s if guest else 0)


def _reach(p: dict, y0: float, y1: float) -> float | None:
    """How far left the bright part of a person comes between two heights, in thumbnail units. Dark hair may run behind the words, a
    hand or a light sleeve may not."""
    import numpy as np  # noqa: PLC0415
    a = np.asarray(p["lay"]["a"].reduce(4), np.uint8) > 128
    light = np.asarray(p["lay"]["pre"].reduce(4).convert("L"), np.uint8) > 112
    k = 4 * p["r"]
    rows = (a & light[: a.shape[0], : a.shape[1]])[max(0, int((y0 - p["y0"]) / k)):max(0, int((y1 - p["y0"]) / k)) + 1]
    rows = rows[rows.any(axis=1)] if rows.size else rows
    return float(np.percentile(np.argmax(rows, axis=1), 2) * k + p["x0"]) if rows.size else None


def draw_full(c: dict, o: dict, s: float, st: dict):
    """(the thumbnail, the checklist): one picture behind them both, the headline under it."""
    import numpy as np  # noqa: PLC0415
    w, h = round(W * s), round(H * s)
    mood = (c.get("plan") or {}).get("mood", "curious")
    host_key = o.get("host_photo") or (cc.ordered_photos(cc.host(), mood, st, "host", c) or [""])[0]
    people = [p for p in (_stand(st, key, who, toward, FULL["cx"][who], FULL["top"], FULL["face"])
                          for who, key, toward in (("host", host_key, "left"), ("guest", o.get("guest_photo") or "", "right"))) if p]
    pic = o.get("full") or {}
    file = cc.root() / pic["file"] if pic.get("file") else None
    if file and file.is_file():
        # a made picture always fills the thumbnail: the small star its maker leaves in the lower right corner is then behind Himeesh
        arr = _backdrop(file, w, h, s, pic.get("at"), 1.0 if pic.get("source") == "ai" else LEAST)
        for p in people:                               # a soft dark around each of them lifts them off the picture
            arr *= 1 - 0.8 * _halo(p, w, h)[..., None]
    else:
        arr = yt._wall(people, w, h, s)
    for p in people:                                   # Himeesh first, so the guest is in front if they ever meet
        yt._add_person(arr, p, s)
    _down(arr, 380, 680, 0.96, s)

    words, accent, _ = words_on(o)
    first, last = two_lines(words, accent)
    cap = min(FULL["cap"], FULL["maxw"] / _wide(last, "Inter", "Black") / NARROW) if last else 0
    small = min(FULL["line"], 0.75 * cap, FULL["maxw"] / _wide(first, "Inter", "Black")) if first else 0
    y = FULL["bottom"] - 1.24 * cap                    # the yellow line's top; its box is a quarter of the capitals larger
    y1 = y - 0.24 * cap - FULL["gap"] - small
    if first:                                          # a bright picture is darkened behind the first line until it reads
        half = _wide(first, "Inter", "Black") * small / 2
        at = arr[round(y1 * s):round((y1 + small) * s), round((W / 2 - half) * s):round((W / 2 + half) * s)].mean(-1)
        k = min(1.0, 100 / max(1.0, float(np.percentile(at, 95))))
        arr *= 1 - (1 - k) * yt._smooth(np.arange(h, dtype=np.float32)[:, None, None] / s, y1 - 70, y1)
    canvas = _finish(arr)
    del arr
    A = _line(canvas, first, W / 2, y1, small, WHITE, s, font="Inter", weight="Black", most=FULL["maxw"], centred=True) if first else None
    B = _line(canvas, last, W / 2, y, cap, BLACK, s, font="Inter", weight="Black", most=FULL["maxw"], centred=True, box=YELLOW) if last else None
    _tab(canvas, cc.shown_guest(c), s)

    worst = min((x["contrast"] for x in (A, B) if x), default=99.0)
    a, b = A["cap"] if A else 0, B["cap"] if B else 0
    return canvas, cc._mobile({
        "hierarchy": {"ok": not a or b >= 1.2 * a, "note": f"yellow line {b} px tall, first line {a or 'none'}"},
        "tracking": {"ok": True, "note": "Inter Black"},
        "leading": {"ok": True, "note": f"{FULL['gap']} units above the yellow box"},
        "alignment": {"ok": True, "note": "both lines centred"},
        "contrast": {"ok": worst >= cc.MIN_CONTRAST, "note": f"at least {worst:.1f} to 1"},
        "spacing": {"ok": True, "note": "the words are below both faces", "who": []},
        "pictures": yt.told(o, ("full",)),
        "_people": ([(p["who"], p, FULL["face"], "right" if p["who"] == "guest" else "left") for p in people], st,
                    {"host": host_key, "guest": o.get("guest_photo") or ""}),
        "_caps": (a, b)}, "youtube", w, FULL["face"] * s if people else 0)


def _tab(canvas: Image.Image, name: str, s: float) -> None:
    """At the top, where no face can be under it: the HM logo, and the guest's name beside it on yellow."""
    tall = round(TAB["tall"] * s)
    logo = cc.hm_plate(tall)
    d = ImageDraw.Draw(canvas)
    text, z, side = f"FT. {name.upper()}" if name else "", 27, 17 * s
    while text and z > 16 and logo.width + d.textlength(text, font=cc.font("Oswald", round(z * s), "SemiBold")) + 2 * side > TAB["most"] * s:
        z -= 1
    f = cc.font("Oswald", round(z * s), "SemiBold")
    wide = logo.width + (d.textlength(text, font=f) + 2 * side if text else 0)
    x = round((canvas.width - wide) / 2)
    if text:
        d.rectangle((x, 0, round(x + wide) - 1, tall - 1), fill=YELLOW)
        d.text((round(x + logo.width + side), round(tall / 2 + cc._cap(f) / 2)), text, font=f, fill=BLACK, anchor="ls")
    canvas.paste(logo, (x, 0), logo)


def _backdrop(file: Path, w: int, h: int, s: float, at=None, least: float = LEAST):
    """The picture over the whole thumbnail: a little out of focus, like a background, and darker towards the sides. Never zoomed in on
    a face: faces on it are not people (a string puppet's was taken for one).
    at: where the thing the picture is about stands on it (x, y, width, height, as shares of the picture). Then that is what counts: it
    goes in the gap between the two, large and in focus, because behind someone's head nobody sees it."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    if at:
        im = np.asarray((_calmed(file, at, least) or _placed(file, w, h, at, least)).resize((w, h), Image.LANCZOS), np.float32)
        return im * 1.06
    im = np.asarray((_calmed(file) or _whole(file, w, h)).resize((w, h), Image.LANCZOS), np.float32)
    im = cv2.GaussianBlur(im, (0, 0), 0.8 * s)
    xs = np.linspace(-1, 1, w, dtype=np.float32)[None, :, None]
    return im * (0.95 - 0.50 * np.abs(xs) ** 2.2)


def _placed(file: Path, w: int, h: int, at, least: float = LEAST) -> Image.Image:
    """The picture drawn so that its thing fills the gap between the two people. Where the picture ends, its own colours go on, out of
    focus; and what isn't the thing goes dark when it is bright, because behind the two and the words it would only shout. least: how small the
    picture may be drawn, 1 being just large enough to fill the thumbnail."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    im = ImageOps.exif_transpose(Image.open(file)).convert("RGB")
    x, y, bw, bh = (float(v) for v in at)
    gx0, gy0, gx1, gy1 = GAP
    cover = max(W / im.width, H / im.height)
    k = min((gx1 - gx0) / max(1.0, bw * im.width), (gy1 - gy0) / max(1.0, bh * im.height))
    k = max(least * cover, min(2.2 * cover, k))
    left, tall = (gx0 + gx1) / 2 - (x + bw / 2) * im.width * k, bh * im.height * k
    # up or down inside the gap, if the picture then reaches the top and the words
    top = (gy0 + gy1) / 2 - (y + bh / 2) * im.height * k
    room = max(0.0, (gy1 - gy0 - tall) / 2)
    top += min(room, max(0.0, gy1 - top - im.height * k)) if top <= 0 else -min(room, top)
    s = w / W
    size = max(2, round(im.width * k * s)), max(2, round(im.height * k * s))
    px, py = round(left * s), round(top * s)
    x0, y0, x1, y1 = max(0, px), max(0, py), min(w, px + size[0]), min(h, py + size[1])
    seen = np.asarray(im.resize(size, Image.LANCZOS).crop((x0 - px, y0 - py, x1 - px, y1 - py)), np.float32)
    a = cv2.copyMakeBorder(seen, y0, h - y1, x0, w - x1, cv2.BORDER_REFLECT_101)

    def edge(n: int, start: int, end: int):            # 1 inside the picture, 0 outside, softly over 60 units
        v = np.arange(n, dtype=np.float32)
        near = np.clip((v - start) / (60 * s), 0, 1) if start > 0 else np.ones_like(v)
        return near * np.clip((end - 1 - v) / (60 * s), 0, 1) if end < n else near
    inside = edge(w, x0, x1)[None, :, None] * edge(h, y0, y1)[:, None, None]
    if inside.min() < 1:                               # a blur this wide is worked out small
        small = cv2.GaussianBlur(cv2.resize(a, (W // 8, H // 8), interpolation=cv2.INTER_AREA), (0, 0), 4.5)
        a = a * inside + cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC) * (1 - inside)
    # how far each point is from the gap, 0 to 1 over 170 units
    xs, ys = np.arange(w, dtype=np.float32) / s, np.arange(h, dtype=np.float32) / s
    dx = np.maximum(np.maximum(gx0 - xs, xs - gx1), 0)[None, :]
    dy = np.maximum(np.maximum(gy0 - ys, ys - gy1), 0)[:, None]
    far = np.clip(np.hypot(dx, dy) / 170, 0, 1)
    around = float(np.percentile(a.max(-1)[far >= 1], 90)) if (far >= 1).any() else 0.0
    dark = min(1.0, 62 / max(1.0, around))
    a *= 1 - (1 - dark) * (far * far * (3 - 2 * far))[..., None]
    sky = float(np.percentile(a[: max(1, round(60 * s)), round(gx0 * s): round(gx1 * s)].max(-1), 80))      # bright behind the logo's white plate
    if sky > 90:
        a *= 1 - (1 - 90 / sky) * (1 - yt._smooth(ys, 40, 130))[:, None, None]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGB")


def _whole(file: Path, w: int, h: int) -> Image.Image:
    return cc._fit(ImageOps.exif_transpose(Image.open(file)).convert("RGB"), w, h, (0.5, 0.4))


def _calmed(file: Path, at=None, least: float = LEAST) -> Image.Image | None:
    """A grainy photo without its grain, which would show between two clean faces (free photos taken in the dark often have it). None for
    a clean one. Made once for each picture, always at the same size, so a draft and its 4K look the same."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    where = "-" + hashlib.sha1(json.dumps([least, *(round(float(v), 3) for v in at)]).encode()).hexdigest()[:8] if at else ""
    keep = cc.root() / "work" / "cutouts" / f"{cc._fingerprint(file)}-calm{CALM_VERSION}{where}.png"
    if not keep.exists():
        im = np.asarray(_placed(file, W, H, at, least) if at else _whole(file, W, H))
        grey = cv2.resize(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (960, 540), interpolation=cv2.INTER_AREA).astype(np.float32)
        fine = np.abs(cv2.filter2D(grey, -1, np.float32([[1, -2, 1], [-2, 4, -2], [1, -2, 1]]))) * 1.2533 / 6
        # in the calmest fifth of a picture there are no edges: what is left there is grain (about 6 in grainy photos, 2 at most in others)
        if float(np.percentile(cv2.resize(fine, (60, 34), interpolation=cv2.INTER_AREA), 20)) < GRAIN:
            return None
        keep.parent.mkdir(parents=True, exist_ok=True)
        part = keep.with_name(f"{keep.stem}.{uuid.uuid4().hex[:6]}.png")
        Image.fromarray(cv2.fastNlMeansDenoisingColored(im, None, 9, 10, 5, 15)).save(part, compress_level=1)
        part.replace(keep)
    return Image.open(keep).convert("RGB")


def _halo(p: dict, w: int, h: int):
    """Where a person stands, softly: worked out small, because it is only ever a blur."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    a = np.asarray(p["lay"]["a"].reduce(4), np.float32) / 255
    m = np.float32([[p["r"], 0, p["x0"] / 4], [0, p["r"], p["y0"] / 4]])      # a quarter of the photo onto a quarter of the thumbnail
    small = cv2.warpAffine(a, m, (W // 4, H // 4), flags=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), 6.5), (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1)


DRAW = {"quote": draw_quote, "full": draw_full}


# ------------------------------------------------------------------ the menu

def labels(template: str) -> list[tuple[str, int, int]]:
    """Who each stand-in is, and where that is written (the middle of the label)."""
    if template == "quote":
        return [("GUEST", QUOTE["cx"], 648)]
    y = 566 if template == "prints" else 604
    cx = yt.SPOTS if template == "prints" else FULL["cx"]
    return [("GUEST", cx["guest"], y), (cc.host().upper(), cx["host"], y)]


def samples(pick=random.choice) -> dict:
    """The menu for choosing a template: each one drawn by its own code, with stand-ins for everything a clip brings. Shashank,
    2026-12-23: "stand ins for the guest and himeesh, like crash testing dummies and "TEXT GOES HERE" for text and a random stock image
    in the place of images"."""
    stock = sorted(p for p in (STAND_INS / "stock").iterdir() if p.suffix.lower() in cc.PHOTO)
    one = pick(stock)
    two = stock[(stock.index(one) + 1) % len(stock)]
    d = cc.root() / "work" / "templates"
    d.mkdir(parents=True, exist_ok=True)
    photos = {who: {"person": who, "file": str(STAND_INS / f"{who}.webp"), "face": DUMMY_FACE, "facing": "picture-right", "usable": True}
              for who in ("guest", "host")}
    clip = {"guest": "Guest name", "plan": {"mood": "curious"}, "backdrop": None}
    out = {}
    for key, about in TEMPLATES.items():
        a, b = ({"file": str(x), "credit": {}, "source": "stock"} for x in (one, two))
        o = {"n": 1, "template": key, "hook": "Text goes here", "accent": "here", "said": typed_quote("Text goes here"),
             "guest_photo": "guest", "host_photo": "host", "arrow": False, "box": "main", "left": a, "right": b, "full": a}
        shown = [Path(x["file"]).name for x in yt.pictures(clip, o)]
        stamp = hashlib.sha1(json.dumps([key, shown, labels(key), cc.DRAW_VERSION, SAMPLE_VERSION, yt.LAYER_VERSION]).encode()).hexdigest()[:10]
        dest = d / f"{key}-{stamp}.jpg"
        if not dest.exists():
            im = cc.render(clip, o, SAMPLE_SCALE, {"photos": photos, "settings": {}}, "youtube")
            for text, x, y in labels(key):
                _label(im, text, x, y, SAMPLE_SCALE)
            part = dest.with_name(f"{dest.stem}.{uuid.uuid4().hex[:6]}.part.jpg")
            im.save(part, quality=90)
            part.replace(dest)
        out[key] = {**about, "sample": cc._rel(dest)}
    return out


def _label(canvas: Image.Image, text: str, x: float, y: float, s: float) -> None:
    f = cc.font("Inter", round(27 * s), "Black")
    d = ImageDraw.Draw(canvas)
    half, tall = d.textlength(text, font=f) / 2 + 15 * s, 21 * s
    d.rounded_rectangle((x * s - half, y * s - tall, x * s + half, y * s + tall), 9 * s, fill=WHITE)
    d.text((x * s, y * s + cc._cap(f) / 2), text, font=f, fill=BLACK, anchor="ms")
