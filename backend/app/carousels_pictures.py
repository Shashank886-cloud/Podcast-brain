"""Pictures of the host and the guest for the Carousel Engine: which faces are in a video, who is who, and the best stills of each, cut out.

It knows people the way Clip covers does (clip_covers_stills.py: the faces are remembered on this computer only). What is its own:
- a YouTube video isn't a file here, so small stills are taken all through it first and only the chosen ones full size;
- slide 1 shows both, and Shashank, 2026-12-30: "they should at least look like they're facing each other". So besides the best stills there are always
  some of each looking to either side, when the video has them."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import clip_covers as cc
from . import clip_covers_stills as cs
from . import stopping

SMALL = 540          # px high: stills that are only looked at
MANY = {"clip": 44, "whole": 84}
WANT = 9             # stills of one person, and up to TURNS more looking to each side
TURNS = 3
FULL = 1900          # px on the long side: 1080p


def _times(length: float, n: int) -> list[float]:
    """n moments through a video, without its opening and its end."""
    a, b = min(4.0, length * 0.03), max(length * 0.97 - 2, length * 0.5)
    return [round(a + (b - a) * k / max(1, n - 1), 1) for k in range(n)]


def from_window(w, d: Path, size: str, told) -> list[tuple[float, Path]]:
    """(time, small still) through a YouTube video that is open."""
    d.mkdir(parents=True, exist_ok=True)
    times, out = _times(float(w.info.get("seconds") or 60), MANY[size]), []
    for k, t in enumerate(times):
        stopping.check()
        told(k, len(times))
        f = d / f"f{k:05d}.jpg"
        if w.still(t, f, SMALL):
            out.append((t, f))
        elif w.lost:                                     # the video doesn't load any more: go on with what there is
            break
    return out


def find(frames: list, grab, d: Path, *, height: int, host_there: bool = True) -> dict:
    """{"host": [still...], "guest": [...], "known": the guest's name if this computer remembers the face}. grab(t, file) takes one full size.
    Raises cs.AskWho the first time, when nobody has said yet who the host is."""
    eyes = cs._Eyes()
    cs._learn_from_photos(eyes)
    faces = cs._seen(frames, eyes)
    try:
        mine, theirs, known = cs._who(cs._groups(faces), not host_there)
    except cs.AskWho as e:
        for i, f in enumerate(e.faces):
            f["file"] = d / f"who-{i}.jpg"
            _portrait(f, frames, f["file"])
        (d / "who.json").write_text(json.dumps([f["sigs"] for f in e.faces]), encoding="utf-8")
        raise
    out = {"known": known}
    mine, theirs = (sorted(x, key=lambda f: f["t"]) for x in (mine, theirs))
    for who, some in (("host", mine), ("guest", theirs)):
        talk = cs._in_the_talk(some, theirs if who == "host" else [])
        out[who] = _cut(_choose(talk, height), grab, d, who) if talk else []
    return out


def _choose(faces: list[dict], height: int) -> list[dict]:
    picks = cs._best(faces, height, WANT)
    for side in (1, -1):
        have = sum(f["turn"] * side >= cc.TURNED for f in picks)
        more = [f for f in faces if f["turn"] * side >= cc.TURNED and all(abs(f["t"] - p["t"]) >= 1.5 for p in picks)]
        if have < TURNS and more:
            picks = picks + cs._best(more, height, TURNS - have)
    return picks


def _cut(picks: list[dict], grab, d: Path, who: str) -> list[dict]:
    """Full-size stills with the person cut out, their face and which way it looks."""
    out = []
    for f in picks:
        stopping.check()
        sid = who[0] + uuid.uuid4().hex[:7]
        src = d / f"{sid}.jpg"
        if not grab(f["t"], src):
            continue
        was = sharp(src)
        with Image.open(src) as im:
            face, seen, size = cc.face_box(im), cc._find_face(im), list(im.size)
        man = cc.cutout_file(src) if face else None
        if man is None:
            src.unlink(missing_ok=True)
            continue
        man.save(d / f"{sid}.png")
        out.append({"id": sid, "t": round(f["t"], 1), "file": src.name, "cut": f"{sid}.png", "size": size, "was": was, "face": [round(float(v), 4) for v in face],
                    "turn": round(cc.head_turn(seen[0]), 2) if seen else 0.0})
    return out


def sharp(f: Path) -> int:
    """A still that isn't 1080p is enlarged to it. Its height before that, or 0. Enlarging adds no detail and leaves the face as it is."""
    with Image.open(f) as im:
        w, h = im.size
        if max(w, h) >= FULL:
            return 0
        k = 1920 / max(w, h)
        big = im.convert("RGB").resize((round(w * k), round(h * k)), Image.Resampling.LANCZOS)
    big.filter(ImageFilter.UnsharpMask(radius=1.1 * k, percent=70, threshold=2)).save(f, quality=95)
    return h


def _portrait(f: dict, frames: list, dest: Path) -> None:
    """One person's face, for the page's question."""
    src = min(frames, key=lambda x: abs(x[0] - f["t"]))[1]
    with Image.open(src) as im:
        w, h = im.size
        x, y, bw, bh = f["box"]
        side, cx, cy = 1.9 * max(bw * w, bh * h), (x + bw / 2) * w, (y + bh / 2) * h
        im.convert("RGB").crop((int(max(0, cx - side / 2)), int(max(0, cy - side / 2)), int(min(w, cx + side / 2)), int(min(h, cy + side / 2)))).save(dest, quality=88)


def sheet(stills: list[dict], d: Path, dest: Path) -> None:
    """All stills of one person with their ids, for Claude to choose the expression that fits the words."""
    cols, w, h = 4, 460, 340
    im = Image.new("RGB", (cols * w, max(1, -(-len(stills) // cols)) * h), (30, 30, 30))
    for k, s in enumerate(stills):
        with Image.open(d / s["file"]) as p:
            fx, fy, fw, fh = s["face"]
            side = min(p.height, fh * p.height * 2.6)
            cx, cy = (fx + fw / 2) * p.width, (fy + fh / 2) * p.height + side * 0.06
            box = [max(0, cx - side * 0.75), max(0, cy - side / 2), min(p.width, cx + side * 0.75), min(p.height, cy + side / 2)]
            part = p.convert("RGB").crop(tuple(map(int, box)))
        part.thumbnail((w - 8, h - 40))
        x, y = k % cols * w, k // cols * h
        im.paste(part, (x + 4, y + 36))
        looks = "looks right" if s["turn"] >= cc.TURNED else "looks left" if s["turn"] <= -cc.TURNED else "straight"
        ImageDraw.Draw(im).text((x + 6, y + 30), f"{s['id']}  {looks}", font=cc.font("Inter", 24, "SemiBold"), fill=(255, 255, 255), anchor="ls")
    im.save(dest, quality=88)


def facing(slide: dict, stills: dict) -> dict:
    """The two stills on a slide with both, changed when they don't look at each other: first the guest's, then the host's, then both."""
    ids = dict(slide.get("stills") or {})
    host, guest = stills.get("host") or [], stills.get("guest") or []
    by = {s["id"]: s for s in host + guest}
    if ids.get("host") not in {s["id"] for s in host}:
        ids["host"] = host[0]["id"] if host else None
    if ids.get("guest") not in {s["id"] for s in guest}:
        ids["guest"] = guest[0]["id"] if guest else None
    if slide.get("show") != "both" or not host or not guest:
        return ids

    def gap(g, h) -> float:
        """How far they turn to each other; at least a little each."""
        a, b = g["turn"], h["turn"]
        return min(a, -b) if a >= b else min(-a, b)
    now, enough = (by[ids["guest"]], by[ids["host"]]), 0.12
    if gap(*now) >= enough:
        return ids
    for pairs in ([(g, now[1]) for g in guest], [(now[0], h) for h in host], [(g, h) for g in guest for h in host]):
        best = max(pairs, key=lambda x: gap(*x))
        if gap(*best) >= enough or len(pairs) == len(guest) * len(host):
            return {"guest": best[0]["id"], "host": best[1]["id"]}
    return ids
