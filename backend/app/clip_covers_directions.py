"""New words for one finished cover, in the direction the editor gives. Shashank, 2026-12-29: "when it is clicked, it asks the user the direction
they want to take the text, they type in what they want it can be "Use the word brain here" ... and the bot, thinks of the new text based on
the direction provided by the user and presents them with option of what we can use".

The editor's direction comes first, also before a rule of the show's (Shashank: "yeah the note thing works"): such a text carries a note that says
which rule it breaks. What never gives way: it has to be true to the clip, and the covers' letters have to be able to write it."""
from __future__ import annotations

import json
import uuid

from . import clip_covers as cc
from . import clip_covers_learning as learning
from . import clip_covers_templates as templates

WANT = 6
FEWEST = 3
LETTERS = 60       # longer than this no cover can show it

PROMPT = """You write new words for one finished thumbnail of {host}'s podcast. The editor says which direction they want and then picks one.

Read text_prompt.md in this folder: the show's own rules for thumbnail texts. Then transcript.txt: what is said in this clip, with times, often
Hindi and English mixed, written down by a machine that garbles names and some words. {guest}

The words on the thumbnail now: "{now}"
{around}The editor's direction, in their own words, maybe in Hinglish:
<direction>
{asked}
</direction>

Give {want} texts that all do exactly what the direction says, each in a different way: another angle, another feeling, another build. When it names
a word, that word is in every text. When it is about one part of the words, keep the rest. When it can be read in two ways, give some of each.

{mass}

- text: in CAPITALS, at most {max_words} words and {letters} letters, simple English. As many words as the thought needs: this replaces the 3 to 5, and
  the 7, in text_prompt.md. The name of a song, film, book or show goes in quote marks and counts as one word (“3 PEG”).
- accent: the one word that carries it, copied from the text. lines: the text broken into 2 or 3 lines the way one would say it, the accent alone.
- why: in a few plain words, what this one does that the others don't.
- from: the line in the clip it rests on, copied letter for letter from transcript.txt, without the times. It must stay true to the clip, whatever
  the direction says.
- said: true only when the text is what the guest says there, word for word or faithfully translated.
- against: "" nearly always. Only when the direction itself can't be followed without breaking a rule above or in text_prompt.md: follow the
  direction, and say here in one short plain sentence which rule this text breaks ("Longer than 6 words, as you asked"). Never break one on your own.
{pictures}{before}{learned}
cannot: "" or, when the direction can't be followed truthfully, one short sentence that says why. Then give the closest texts that are true.

Answer with one JSON block and nothing after it:
```json
{{"texts": [{{"text": "...", "accent": "...", "lines": ["..."], "why": "...", "from": "...", "said": false, "against": ""}}], "cannot": ""}}
```"""


def ask(cid: str, n: int, direction: str, *, background: bool = True) -> dict:
    direction = " ".join((direction or "").split())[:600]
    if not direction:
        raise cc.CoverProblem("Write the direction first, for example: use the word mindset.")
    with cc._lock:
        if cc.busy():
            raise cc.CoverProblem("Claude is already working on a clip. Wait for it to finish.")
        st, c = cc._editable(cid)
        hook = cc._opt(c, n)["hook"]
        cc._running.add(cid)
        c.update(editing={"status": c["status"], "message": c.get("message") or ""}, status="working", started_at=cc.now(),
                 message=f"Claude is writing new words for cover {n}…")
        cc.save(st)
    learning.note(f'Asked for other words than "{hook}" on a thumbnail. Their direction: "{direction}"', c["name"])
    cc._start([cid], background, lambda x: _write(x, n, direction))
    return cc.get(cid)


def _write(cid: str, n: int, direction: str) -> None:
    cc._update(cid, message=f"Claude is writing new words for cover {n}…")
    c = cc.get(cid)
    o, was = cc._opt(c, n), c["editing"]
    folder = cc.root() / "work" / cid / "direction"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "text_prompt.md").write_text(cc.TEXTS.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "transcript.txt").write_text(f"# Clip: {c['name']}\n" + cc.transcript_text(c) + "\n", encoding="utf-8")
    had = (c.get("directed") or {}).get(str(n)) or {}
    text = _prompt(c, o, direction, had)
    raw = cc._json(cc._ask(folder, text))
    good, bad = checked(raw, c, o["hook"])
    if len(good) < FEWEST:
        raw = cc._json(cc._ask(folder, text + "\n\nYour last answer was:\n```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```\nThe console checked it, and "
                               "too few texts were left. Put this right and give the whole answer again:\n" + "\n".join(f"- {x}" for x in bad or [f"Give {WANT} texts."])))
        again, _ = checked(raw, c, o["hook"])
        seen = {cc.plain(x["hook"]) for x in again}
        good = (again + [x for x in good if cc.plain(x["hook"]) not in seen])[:WANT + 2]
    cannot = " ".join(str((raw if isinstance(raw, dict) else {}).get("cannot") or "").split())[:240]
    if not good:
        raise cc.CoverProblem(cannot or "Claude found no words in that direction that are true to this clip. Try another direction.")
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, cid)
        c["directed"] = c.get("directed") or {}
        c["directed"][str(n)] = {"asked": direction, "texts": good, "cannot": cannot, "at": cc.now(),
                                               "before": ([x["hook"] for x in had.get("texts") or []] + (had.get("before") or []))[:40]}
        c.update(status=was["status"], editing=None, message=f"{len(good)} new text{'' if len(good) == 1 else 's'} for cover {n}. Pick one under Edit words.")
        cc.save(st)


def _prompt(c: dict, o: dict, direction: str, had: dict) -> str:
    others = [x["hook"] for x in c["options"] if x["n"] != o["n"] and x.get("hook")]
    around = "The other thumbnails of this clip say: " + "; ".join(f'"{x}"' for x in others) + ". Don't repeat them.\n" if others else ""
    shows = [str((o.get(k) or {}).get("show") or "") for k in templates.PICTURES[templates.of(o)]]
    pictures = "The picture on it stays, and has to make sense beside the new words: " + "; ".join(x for x in shows if x) + ".\n" if any(shows) else ""
    seen = [x["hook"] for x in had.get("texts") or []] + (had.get("before") or [])
    before = "The editor has seen these and wants others:\n" + "\n".join(f"- {x}" for x in seen[:40]) + "\n" if seen else ""
    guest = cc.shown_guest(c)
    return PROMPT.format(host=cc.host(), guest=f"The guest is {guest}." if guest else "The guest's name isn't known: never write one for them.", now=o["hook"],
                         around=around, asked=direction, want=WANT, mass=cc.MASS_APPEAL, max_words=cc.MAX_WORDS, letters=cc.MAX_LETTERS, pictures=pictures,
                         before=before, learned=learning.for_prompt("texts"))


def checked(raw, c: dict, now: str) -> tuple[list[dict], list[str]]:
    """The texts that can be used, and what was wrong with the others."""
    from . import clip_covers_texts as texts
    said, seen, good, bad = templates.said_in(c), {cc.plain(now)}, [], []
    for x in (raw.get("texts") if isinstance(raw, dict) else None) or []:
        if not isinstance(x, dict):
            continue
        hook = cc._caps_text(cc.curly(" ".join(str(x.get("text") or "").split())))
        against = " ".join(str(x.get("against") or "").split())[:200]
        never = not cc.words(hook) or bool(cc.DEVA.search(hook)) or len(hook) > LETTERS
        wrong = cc.hook_problem(hook)
        if never and not wrong:
            wrong = f"Longer than {LETTERS} letters can't be drawn."
        if wrong and against and not never:              # the direction asked for it: the note says so
            wrong = None
        if not wrong and not templates.was_said(str(x.get("from") or ""), said):
            wrong = "its \"from\" isn't in transcript.txt. Copy the line it rests on letter for letter."
        if not wrong and cc.plain(hook) in seen:
            wrong = "it was given before."
        if wrong:
            bad.append(f"\"{hook}\": {wrong}")
            continue
        seen.add(cc.plain(hook))
        lines = x.get("lines") if isinstance(x.get("lines"), list) else []
        good.append({"id": "w" + uuid.uuid4().hex[:8], "hook": hook, "accent": texts._accent(hook, cc._caps_text(cc.curly(str(x.get("accent") or "")).strip())),
                     "lines": [cc._caps_text(cc.curly(str(v))).strip() for v in lines][:3], "why": " ".join(str(x.get("why") or "").split())[:200],
                     "from": " ".join(str(x.get("from") or "").split())[:300], "said": x.get("said") is True, "against": against})
    return good[:WANT + 2], bad


def use(cid: str, n: int, wid: str) -> dict:
    """The words the editor picked go on the cover. Nothing else on it changes."""
    with cc._lock:
        st, c = cc._editable(cid)
        o = cc._opt(c, n)
        offered = (c.get("directed") or {}).get(str(n)) or {}
        x = next((x for x in offered.get("texts") or [] if x["id"] == wid), None)
        if not x:
            raise cc.CoverProblem("Those words aren't on the list any more. Ask again.")
        was = o["hook"]
        o.update(hook=x["hook"], accent=x["accent"], lines=x["lines"], own_words=True, from_menu=False,      # picked by the editor: the bot never rewrites these
                 said={"words": x["hook"], "from": x["from"] if x["said"] else ""}, against={"words": x["hook"], "note": x["against"]} if x["against"] else None)
        cc.save(st)
    cc.draw_option(cid, n)
    others = "; ".join(f'"{y["hook"]}"' for y in offered["texts"] if y["id"] != wid and y["hook"] != was)
    learning.note(f'For the direction "{offered["asked"]}" they picked "{x["hook"]}" instead of "{was}"' + (f", and passed over {others}" if others else ""), c["name"])
    return cc.get(cid)


def note_on(o: dict) -> str:
    """The rule these words break because the editor asked for it, for the page."""
    a = o.get("against") or {}
    return a.get("note") or "" if a.get("words") == o.get("hook") else ""
