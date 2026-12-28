"""Is every picture clear at one look? Shashank, 2026-12-28, about Kareena Kapoor Khan on "When did you last celebrate yourself?" and worn shoes on
marble steps on "Why we ignore what's closest": "the audience is absolutely dumb, they can't figure out anything on their own we need to serve
them stuff on a platter like they see it and they figure it out".

Before a mockup is shown, or a picture is looked for, somebody who knows nothing about the clip gets only the words and what is in the picture.
When they can't say at once why that picture is there, Claude chooses one that shows exactly what the words say, and it is looked at again."""
from __future__ import annotations

import json
from pathlib import Path

from . import clip_covers as cc

ROUNDS = 2                    # better pictures asked for, at most
LOOK = """You are an ordinary viewer in India, half asleep, scrolling through YouTube on your phone with your thumb already moving. Below are thumbnails of a
two-man podcast: the words on each, and what the picture beside them shows. You get half a second for each. You know nothing about the videos.
Don't open any file.

{items}

You do no thinking for a thumbnail. You don't solve riddles, and you don't remember film lines, songs, news or what a star once said or stands for.
For each one:
- why: why this picture is with these words, in one short plain sentence, only from what is SEEN in it. "No idea" is a good answer.
- link: "shown" when the picture shows the very thing, person, place or act the words name or ask about. "clever" when it takes a step in between: it
  stands for something, hints at it, is an example one has to know about, is a detail or leftover of it, or needs the rest of the story. "none"
  when you see no reason.
Be strict. If your sentence needs "symbolises", "represents", "reminds of", "maybe", "because he or she is known for", or a guess, it isn't
"shown". A famous face is only "shown" when the words ask about people like them in the plainest sense (a foreign star for "Why foreigners love
India"), not because of a role, a quote or their character. A guest's own photos from then and now are "shown" for words about their younger
self or how far they came.

Answer with one JSON block and nothing after it:
```json
{{"thumbnails": [{{"n": 1, "why": "...", "link": "shown"}}]}}
```"""
BETTER = """These thumbnails of a podcast clip have a picture that viewers don't get. Read transcript.txt in this folder: what is said in the clip, with times,
often Hindi and English mixed. The host is {host}, the guest is {guest}.

{items}

For each one choose another picture that a tired viewer gets in half a second, with nothing to work out. The words stay as they are. For every place give
   - {ask}

Answer with one JSON block and nothing after it. Only the places that are named with each thumbnail:
```json
{{"thumbnails": [{{"n": 1, "full": {shape}}}]}}
```"""
PLACES = {"left": "left (small photo, before)", "right": "right (small photo, after)", "full": "full (one wide photo behind the two of them; only its middle is seen)",
          "reel": "reel (behind the two of them on an upright cover; made with AI, so nobody real)"}


def _said(places: dict) -> str:
    return "; ".join(f"{PLACES[k].split(' (')[0]}: {v}" for k, v in places.items()) if len(places) > 1 else next(iter(places.values()), "")


def look(items: dict[int, dict], work: Path) -> dict[int, dict]:
    """What a stranger makes of each: {n: {"why", "clear"}}. items: {n: {"hook": ..., "places": {side: what is in it}}}."""
    blind = work / "glance"                            # nothing about the clip lies here
    blind.mkdir(parents=True, exist_ok=True)
    raw = cc._json(cc._ask(blind, LOOK.format(items="\n".join(f"{n}. Words: \"{x['hook']}\". Picture: {_said(x['places'])}" for n, x in items.items()))))
    out = {}
    for x in raw.get("thumbnails") or [] if isinstance(raw, dict) else []:
        if isinstance(x, dict) and x.get("n") in items:
            out[x["n"]] = {"why": " ".join(str(x.get("why") or "").split())[:240], "clear": x.get("link") == "shown"}
    return out


def clear(items: dict[int, dict], work: Path, c: dict) -> tuple[dict[int, dict], set[int]]:
    """Other pictures for the ones a stranger doesn't get: {n: {side: a picture as Claude describes one}}, and the ones that never got clear.
    items as in look; each may say what the clip tells there ("about"). When nothing answers, the pictures stay as they are."""
    from . import clip_covers_templates as templates
    new, now = {}, {n: {**x, "places": {**x["places"]}} for n, x in items.items() if any(x["places"].values())}
    todo, tried = dict(now), {n: [] for n in now}
    for turn in range(ROUNDS + 1):
        if not todo:
            break
        try:
            seen = {}
            for formats in ({"left", "right", "full"}, {"reel"}):        # the two covers are never seen together
                part = {n: {**x, "places": {k: v for k, v in x["places"].items() if k in formats and v}} for n, x in todo.items()}
                part = {n: x for n, x in part.items() if x["places"]}
                for n, x in (look(part, work) if part else {}).items():
                    seen.setdefault(n, []).append({**x, "places": part[n]["places"]})
            bad = {n: [x for x in got if not x["clear"]] for n, got in seen.items()}
            todo = {n: now[n] for n, x in bad.items() if x}
            if not todo or turn == ROUNDS:
                break
            for n in todo:
                tried[n] += [f"{_said(x['places'])} (the viewer: \"{x['why']}\")" for x in bad[n]]
            folder = work / "better"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "transcript.txt").write_text(cc.transcript_text(c) + "\n", encoding="utf-8")
            raw = cc._json(cc._ask(folder, BETTER.format(
                host=cc.host(), guest=cc.shown_guest(c) or "not known by name: write \"the guest\"",
                ask=templates.ask_for("full"), shape=templates.PICTURE,
                items="\n".join(f"{n}. Words: \"{x['hook']}\". {x.get('about') or ''}\n   Places: {', '.join(PLACES[k] for b in bad[n] for k in b['places'])}\n"
                                + "\n".join(f"   Not clear: {t}" for t in tried[n]) for n, x in todo.items()))))
            for x in raw.get("thumbnails") or [] if isinstance(raw, dict) else []:
                if not isinstance(x, dict) or x.get("n") not in todo:
                    continue
                for side in [k for b in bad[x["n"]] for k in b["places"]]:
                    p = x.get(side)
                    if isinstance(p, dict) and str(p.get("show") or "").strip():
                        now[x["n"]]["places"][side] = " ".join(str(p["show"]).split())[:200]
                        new.setdefault(x["n"], {})[side] = p
        except Exception as e:  # noqa: BLE001 - a mockup can be drawn without it
            cc._plain_error(e)
            return new, set()
    return new, set(todo)
