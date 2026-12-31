"""Pictures of the host and the guest for the Carousel Engine: which faces are in a video, who is who, and the best stills of each, cut out.

It knows people the way Clip covers does (clip_covers_stills.py: the faces are remembered on this computer only). What is its own:
- a YouTube video isn't a file here, so small stills are taken all through it first and only the chosen ones full size;
- slide 1 shows both, and Shashank, 2026-12-30: "they should at least look like they're facing each other". So besides the best stills there are always
  some of each looking to either side, when the video has them;
- nobody is caught moving. Shashank, 2026-12-30: "make sure it's not hazy. Like the head is moving or the hand is moving." So around each chosen
  moment it looks for the instant at which the person holds still (_still_moment), and a face that is soft all the same is left out (_clear)."""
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
CALM, MOVING = 0.02, 0.06     # share of the person that changes in a tenth of a second. Measured on an episode: clear up to .07, hands smeared from .12
FULL = 1900          # px on the long side: 1080p


def _times(length: float, n: int) -> list[float]:
    """n moments through a video, without its opening and its end."""
    a, b = min(4.0, length * 0.03), max(length * 0.97 - 2, length * 0.5)
    return [round(a + (b - a) * k / max(1, n - 1), 1) for k in range(n)]


def from_window(w, d: Path, size: str, told) -> list[tuple[float, Path]]:
    """(time, small still) through a YouTube video that is open. Those from a try that was cut short are used again."""
    d.mkdir(parents=True, exist_ok=True)
    times, out = _times(float(w.info.get("seconds") or 60), MANY[size]), []
    for k, t in enumerate(times):
        stopping.check()
        told(k, len(times))
        f = d / f"f{k:05d}.jpg"
        if (f.exists() and f.stat().st_size > 2000) or w.still(t, f, SMALL):
            out.append((t, f))
        elif w.lost:                                     # the video doesn't load any more: go on with what there is
            break
    return out


def find(frames: list, grab, d: Path, *, height: int, burst, host_there: bool = True) -> dict:
    """{"host": [still...], "guest": [...], "known": the guest's name if this computer remembers the face}. grab(t, file) takes one full size.
    burst(t, folder) gives small pictures of the
    seconds around t. Raises cs.AskWho the first time, when nobody has said yet who the host is."""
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
    for who, some, other in (("host", mine, theirs), ("guest", theirs, mine)):
        talk = cs._in_the_talk(some, theirs if who == "host" else [])
        out[who] = _cut(_choose(talk, height), grab, d, who, burst, lambda im, box, some=some, other=other: _is(eyes, im, box, some, other)) if talk else []
    return out


def _is(eyes, im: Image.Image, box, some: list[dict], other: list[dict]) -> bool:
    """Whether the face at box is this person (some: their faces), and not the other one. The finished still is asked, not the moment it was looked for at: between
    the two the video can cut to the other person, sitting in the same place in the picture. Sharry Mann's clip 9 had four of them under Himeesh that way."""
    face = min(eyes.faces(im.copy()), key=lambda f: abs(f["box"][0] + f["box"][2] / 2 - box[0] - box[2] / 2) + abs(f["box"][1] + f["box"][3] / 2 - box[1] - box[3] / 2), default=None)
    if face is None:
        return False
    mine, theirs = (max((float(face["sig"] @ x["sig"]) for x in v), default=0.0) for v in (some, other))
    return mine >= cs.SAME and mine > theirs


def _choose(faces: list[dict], height: int) -> list[dict]:
    picks = cs._best(faces, height, WANT)
    for side in (1, -1):
        have = sum(f["turn"] * side >= cc.TURNED for f in picks)
        more = [f for f in faces if f["turn"] * side >= cc.TURNED and all(abs(f["t"] - p["t"]) >= 1.5 for p in picks)]
        if have < TURNS and more:
            picks = picks + cs._best(more, height, TURNS - have)
    return picks


def _moved(a: Path, b: Path, box) -> float | None:
    """How much of a person changes between two pictures taken a moment apart: head, hands and all. None: it isn't the same shot."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    with Image.open(a) as x, Image.open(b) as y:
        w = 640
        one, two = (np.asarray(im.convert("L").resize((w, round(w * x.height / x.width))), np.uint8) for im in (x, y))
    h = one.shape[0]
    fx, fy, fw, fh = box
    x0, x1, y0 = int(max(0, (fx - 1.6 * fw) * w)), int(min(w, (fx + 2.6 * fw) * w)), int(max(0, (fy - 0.4 * fh) * h))
    diff = cv2.absdiff(cv2.GaussianBlur(one, (3, 3), 0), cv2.GaussianBlur(two, (3, 3), 0))
    if float((diff > 25).mean()) > 0.35:                 # the picture cut to another camera
        return None
    return float((diff[y0:, x0:x1] > 14).mean())


def burst_of(video: Path):
    """The same for a video that is a file here: small pictures of the seconds around t."""
    def burst(t: float, d: Path, length: float = 3.2) -> list[tuple[float, Path]]:
        a = max(0.0, t - length / 2)
        stopping.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{length}", "-i", str(video), "-an", "-vf", f"fps=10,scale=-2:'min({SMALL},ih)'", "-q:v", "3",
                      str(d / "near-%03d.jpg")], capture_output=True)
        return [(a + 0.1 * k, f) for k, f in enumerate(sorted(d.glob("near-*.jpg")))]
    return burst


def _face(im: Image.Image, box) -> float | None:
    """How open this person's eyes look here (only to be compared with other pictures of the same few seconds). None: the face isn't
    where it was, so it is somebody else or another camera, or a second person is in the picture (a split screen)."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    a = np.asarray(im.convert("RGB"))[:, :, ::-1].copy()
    tall, wide = a.shape[:2]
    rows = cv2.FaceDetectorYN.create(str(cc.FACE_MODEL), "", (wide, tall), 0.75, 0.3, 50).detect(a)[1]
    rows = [] if rows is None else list(rows)            # a list: each row stays the same object, so it can be told from the others
    x, y, w, h = box
    mine = min(rows, key=lambda r: abs((r[0] + r[2] / 2) / wide - x - w / 2), default=None)
    if mine is None or abs((mine[0] + mine[2] / 2) / wide - x - w / 2) > 0.7 * w or not 0.6 < mine[3] / tall / max(h, 1e-6) < 1.7:
        return None
    if any(r is not mine and r[3] >= 0.45 * mine[3] for r in rows):
        return None
    apart, grey = max(4.0, float(np.hypot(mine[6] - mine[4], mine[7] - mine[5]))), cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
    seen = []
    for ex, ey in ((mine[4], mine[5]), (mine[6], mine[7])):
        part = grey[int(max(0, ey - 0.16 * apart)):int(ey + 0.16 * apart) + 1, int(max(0, ex - 0.26 * apart)):int(ex + 0.26 * apart) + 1]
        if part.size:
            seen.append(float(np.percentile(part, 95) - np.percentile(part, 5)))      # the white and the dark of an open eye
    return max(seen, default=0.0)


def _still_moment(f: dict, burst, d: Path) -> float | None:
    """The instant near f["t"] at which this person holds still, in the same shot, with open eyes. None when they are moving all the time."""
    try:
        near, moved = burst(f["t"], d), []
        for k in range(1, len(near)):
            gap = near[k][0] - near[k - 1][0]
            m = _moved(near[k - 1][1], near[k][1], f["box"]) if 0 < gap <= 0.3 else None
            moved.append(None if m is None else m * 0.1 / max(gap, 0.1))
        at = min(range(len(near)), key=lambda k: abs(near[k][0] - f["t"]), default=0)
        first, last = at, at                             # up to the next cut on both sides: after it, it can be the other person
        while first > 0 and moved[first - 1] is not None:
            first -= 1
        while last < len(near) - 1 and moved[last] is not None:
            last += 1
        still = []
        for k in range(first + 1, last):                # calm before it and after it
            a, b = moved[k - 1], moved[k]
            if a is not None and b is not None and max(a, b) <= MOVING:
                with Image.open(near[k][1]) as im:
                    eyes = _face(im, f["box"])
                if eyes is not None:
                    still.append((eyes, max(CALM, a, b), near[k][0]))
        widest = max((e for e, _, _ in still), default=0.0)      # people hold still while they blink or look down, too
        return min(((m, abs(t - f["t"]), t) for e, m, t in still if e >= 0.85 * widest), default=(0, 0, None))[2]
    finally:
        for old in d.glob("near-*.jpg"):
            old.unlink()


def _crisp(im: Image.Image, face) -> float:
    """How sharp the face is, whatever its size in the picture."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    x, y, w, h = face
    part = im.convert("L").crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height)))
    return float(cv2.Laplacian(np.asarray(part.resize((200, max(20, round(200 * part.height / max(1, part.width)))), Image.Resampling.LANCZOS)), cv2.CV_64F).var())


def _clear(stills: list[dict], d: Path) -> list[dict]:
    """Without those whose face is much softer than this person's others."""
    if len(stills) < 3:
        return stills
    mid = sorted(s["crisp"] for s in stills)[len(stills) // 2]
    keep = [s for s in stills if s["crisp"] >= 0.55 * mid]
    for s in stills:
        if s not in keep:
            (d / s["file"]).unlink(missing_ok=True)
            (d / s["cut"]).unlink(missing_ok=True)
    return keep


def _cut(picks: list[dict], grab, d: Path, who: str, burst, right) -> list[dict]:
    """right(picture, face): it is really them. Full-size stills of moments at which the person holds still, with the person cut out, their face and which way it looks."""
    out = []
    for f in picks:
        stopping.check()
        sid = who[0] + uuid.uuid4().hex[:7]
        src = d / f"{sid}.jpg"
        at = _still_moment(f, burst, d)
        if at is None or not grab(at, src):
            continue
        was = sharp(src)
        with Image.open(src) as im:
            face, seen, size = cc.face_box(im), cc._find_face(im), list(im.size)
            whole = im.convert("RGB")
        man = cc.cutout_file(src) if face and right(whole, face) else None
        if man is None:
            src.unlink(missing_ok=True)
            continue
        man.save(d / f"{sid}.png")
        out.append({"id": sid, "t": round(at, 1), "crisp": round(_crisp(whole, face), 1), "file": src.name, "cut": f"{sid}.png", "size": size, "was": was, "face": [round(float(v), 4) for v in face],
                    "turn": round(cc.head_turn(seen[0]), 2) if seen else 0.0})
    return _clear(out, d)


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


LOOKS = """Look at {names} in this folder: pictures of one person each, taken from a podcast, each with its id above it. They go on carousel slides, so everyone in them has to look awake and good.
Look at every single face closely, the eyes first, then answer which ones are weak:
- the eyes are closed or nearly closed, also from laughing
- the head is lowered, so that one sees the eyelids and not the eyes
- a hand, a cup or the microphone covers part of the face
- a hand sign that could look rude at a glance, such as one finger held up with the back of the hand to the camera
- the mouth is caught in an odd shape, or the face is soft or smeared
Answer with one JSON block and nothing after it. Leave out the good ones:
```json
{{"weak": {{"g1a2b3c": "eyes closed"}}}}
```"""


def usable(stills: dict) -> dict:
    """What the engine chooses from by itself: without the weak ones, unless that leaves fewer than two of somebody. The page still offers them all."""
    out = {}
    for who, v in stills.items():
        good = [s for s in v or [] if not s.get("weak")]
        out[who] = good if len(good) > 1 else v
    return out


def sheet(stills: list[dict], d: Path, dest: Path, cols: int = 4, w: int = 460, h: int = 340) -> None:
    """All stills of one person with their ids, for Claude to choose the expression that fits the words."""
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
