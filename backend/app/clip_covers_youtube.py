"""YouTube thumbnails for clips, drawn by the designer's master prompt (clip_covers_master_prompt.md; Shashank sent it
on 2026-12-22: "here is the master prompt for YT clips thumbnails").

What it asks for, and how it is done here:
- "Designed by an experienced Photoshop artist, NOT AI-generated": the real photos of the guest and Himeesh, never
  redrawn, standing in the show's own studio. The room behind each of them comes from their own photo, blurred and
  darkened, so there is no cut-out edge and no flat black.
- LEFT the guest, RIGHT Himeesh, CENTRE the headline, BOTTOM up to two supporting pictures that tell the story, joined by
  an arrow when the first turns into the second.
- Bold condensed capitals in white + deep red, black + deep red or black + white. No glows and no shadows on letters.
- "You are not supposed to create a new design every time": the thumbnail is a design file. Every part has a fixed
  place and depends only on its own setting, so new words change only the words, and a new picture only that picture.

clip_covers.py owns the clips, the plan and the state; clip_covers_story.py finds the pictures at the bottom;
clip_covers_edits.py carries out the editor's changes. This file only draws.
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import clip_covers as cc

W, H = 1280, 720
DEEP_RED = (178, 18, 30)
WHITE, BLACK = (250, 249, 246), (14, 14, 15)
RED_INK = (214, 26, 40)       # the brush stroke and the arrow: the same red, a little lighter, so thin lines show
# The word colours the prompt allows: the small lines, the payoff word, the box, the words in the box, the brush stroke, the arrow;
# "wall" is a light wall behind them both instead of the dark studio. White + deep red is the default.
COLOURS = {
    "white-red": {"label": "White and deep red", "small": WHITE, "big": WHITE, "box": DEEP_RED, "boxed": WHITE, "stroke": RED_INK,
                  "arrow": RED_INK, "wall": None},
    "black-red": {"label": "Black and deep red, on a light wall", "small": BLACK, "big": DEEP_RED, "box": DEEP_RED, "boxed": WHITE,
                  "stroke": RED_INK, "arrow": RED_INK, "wall": (238, 234, 231)},
    "black-white": {"label": "Black and white", "small": WHITE, "big": WHITE, "box": WHITE, "boxed": BLACK, "stroke": WHITE,
                    "arrow": BLACK, "wall": None},
}
DEFAULT_COLOURS = "white-red"
# Which words stand in the red box: the payoff word, or the first line with the payoff huge under it. The examples use both.
BOXES = {"main": "the main word", "first": "the first line"}
# The stories two supporting pictures can tell (section 7 of the prompt), and whether an arrow joins them.
STORIES = {"failure to success": True, "old to new": True, "middle class to wealth": True, "rejection to success": True,
           "movie to real life": True, "beginning to result": True, "two sides": False}

FACE_H, FACE_TOP = 330, 124               # both faces, always the same size: close, with the hair just inside the frame
SPOTS = {"guest": 208, "host": 1118}      # face centres
KEEP_CLEAR = {"guest": 338, "host": 982}  # heads and hands stay outside the words' column
CX_LIMIT = {"guest": 176, "host": 1132}   # how far out a person may move for that, so the frame never cuts the face
FACE_W = 0.80                             # half a face with its ear, as a share of FACE_H / 2: what the words must stay off
ARM = 190      # an arm reaching further than this into the words' column shows between the words: 234 and up for a stretched
               # one, 150 at most for shoulders and hands at the chin (24 stills of Sharry's clip 8)
WORDS = {"cx": 660, "y0": 30, "y1": 366, "maxw": 640}
CAPS = {"line": 66, "payoff": 168}        # the tallest the capitals of a small line and of the payoff word get
SQUEEZE = 0.72                            # how narrow a long payoff word may be drawn, so it stays tall ("MANIFESTATION")
UNDER = 38                                # room for the brush stroke under the words
# The two prints: middle, size and tilt in degrees (they lean away from each other). One on its own is wider.
PRINTS = {"left": (503, 551, 232, 262, 7.5), "right": (798, 551, 256, 280, -6.5), "one": (655, 552, 322, 262, -3.5)}
EDGE = 7                                  # their white edge
HEAVIER = 0.012                           # the letters are drawn this much of their size wider on both sides
GAP = 1.15                                # and this share of that further apart, so they never touch
LOGO = (1083, 662, 64)                     # the HM logo's circle: its middle, level with the guest's name, and how wide it is
FRAME = 8                                 # the yellow frame, at the very edge
LIGHT = 1.2                               # how much of the studio's own light is left behind them
LAYER_VERSION = 2                         # bump when the cut-out below changes, so it is made again


def _smooth(x, a: float, b: float):
    import numpy as np  # noqa: PLC0415
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------ the person and the room behind them

def _room(rgb, a):
    """The studio with the person taken out: what is around them, spread smoothly into where they are. Small (a sixth
    of the photo): it is only ever shown blurred."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    size = (max(8, rgb.shape[1] // 6), max(8, rgb.shape[0] // 6))
    sm = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    am = cv2.resize(a, size, interpolation=cv2.INTER_AREA)
    keep = 1 - np.clip(cv2.dilate(am, np.ones((9, 9))) * 1.6, 0, 1)
    room, total = np.zeros_like(sm), np.zeros(sm.shape[:2], np.float32)
    for sigma, weight in ((6, 1.0), (18, 0.05), (50, 0.002), (120, 1e-4)):
        total += weight * cv2.GaussianBlur(keep, (0, 0), sigma)
        room += weight * cv2.GaussianBlur(sm * keep[..., None], (0, 0), sigma)
    if float(total.max()) < 1e-6:      # the person fills the photo: nothing of the room to go by
        return np.full_like(sm, 26)
    return cv2.GaussianBlur(room / np.maximum(total, 1e-6)[..., None], (0, 0), 7)


def _take_out_wall(rgb, a, room):
    """The person's own pixels. In the soft edge (hair) every pixel is part person, part wall: the wall's part is taken
    out, so single strands stay and no grey or coloured edge comes along ("clean edges and accurate cutouts"). A few
    pixels past the edge are kept too: light flyaway hairs the cut-out model misses show there against the wall."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    near = cv2.dilate((a > 0.05).astype(np.float32), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    near = cv2.GaussianBlur(near, (0, 0), 3)[..., None]
    share = a[..., None]
    mine = np.clip(rgb - (1 - share) * room, 0, 255) * near
    # a bright book or poster right behind the hair is not in the blurred room, so a trace of it would stay. Hair is
    # never that colourful or bright where it is thin: hold thin places close to grey, and dim.
    solid = 255 * _smooth(share, 0.6, 0.9)
    return np.minimum(mine, np.minimum(mine.min(-1, keepdims=True) + 10 + 110 * share, 60 + 500 * share) + solid)


def _haze(rgb, a):
    """Where the edge around a person is only something bright right behind them (0 to 1): a shelf, a lamp. A breath of it stays around a
    head, in the matte and in what is kept for flyaway hairs: nobody sees that in the studio's own dark, but it is a thin line of light on a
    full picture. An edge is taken for the wall when it is as bright as the wall itself a little further out. Only where the matte sees next
    to nothing of the person: inside curly hair it would cut pieces out."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    lum, thin = rgb.max(-1), 1 - _smooth(a, 0.05, 0.30)
    around = cv2.dilate((a > 0.05).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))) > 0
    beside = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(61, a.shape[0] // 12) | 1,) * 2)
    out = np.zeros_like(a, np.float32)
    for lo in range(84, 256, 24):
        here = (lum >= lo) & (lum < lo + 24) & (thin > 0) & around
        if here.any():
            alike = (~around & (lum >= lo - 14) & (lum < lo + 38)).astype(np.uint8)
            out[here & (cv2.dilate(alike, beside) > 0)] = 1
    return np.clip(cv2.GaussianBlur(out, (0, 0), 3) * 1.15, 0, 1) * thin


def _own(rgb, a) -> tuple:
    """(how much of each pixel is the person, the studio without them, the person's own pixels)."""
    import cv2  # noqa: PLC0415
    keep = 1 - _haze(rgb, a)
    a = a * keep
    room = _room(rgb, a)
    return a, room, _take_out_wall(rgb, a, cv2.resize(room, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_CUBIC)) * keep[..., None]


def layers(src: Path) -> dict:
    """One photo taken apart, cached by its content: "pre" (the person's own pixels, times "a"), "a" (how much of each
    pixel is them) and "room" (the studio without them, small; None for a ready-made cut-out)."""
    import numpy as np  # noqa: PLC0415
    d = cc.root() / "work" / "cutouts" / f"{cc._fingerprint(src)}-yt{LAYER_VERSION}"
    if not (d / "a.png").exists():
        im = ImageOps.exif_transpose(Image.open(src))
        room = None
        if im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 20:
            im = im.convert("RGBA")
            a = np.asarray(im.getchannel("A"), np.float32) / 255
            pre = np.asarray(im.convert("RGB"), np.float32) * a[..., None]
        else:
            im = im.convert("RGB")
            rgb = np.asarray(im, np.float32)
            a = np.asarray(_matte(im), np.float32) / 255
            a, room, pre = _own(rgb, a)
        tmp = d.with_name(f"{d.name}.{uuid.uuid4().hex[:6]}.part")
        tmp.mkdir(parents=True)
        Image.fromarray(np.clip(pre + 0.5, 0, 255).astype("uint8"), "RGB").save(tmp / "pre.png", compress_level=1)
        Image.fromarray((a * 255 + 0.5).astype("uint8"), "L").save(tmp / "a.png", compress_level=1)
        if room is not None:
            Image.fromarray(np.clip(room, 0, 255).astype("uint8"), "RGB").save(tmp / "room.png")
        try:
            tmp.rename(d)
        except OSError:                    # another request made it first
            shutil.rmtree(tmp, ignore_errors=True)
    room = d / "room.png"
    return {"pre": Image.open(d / "pre.png"), "a": Image.open(d / "a.png"),
            "room": np.asarray(Image.open(room), np.float32) if room.exists() else None}


def _matte(im: Image.Image) -> Image.Image:
    """The person in the photo: the portrait model, else the general cut-out model, else a soft oval round the face."""
    face = cc.face_box(im)
    m = cc._matte(im)
    if m is not None:
        m = cc._clean_matte(cc._keep_person(m, face), face)
    elif cc.seg_model():
        m = cc._segment(im, cc.seg_model())
        m = cc._tighten(cc._keep_person(m, face)) if m is not None else None
    if m is not None:
        return cc._key_wall(im, m, face)
    x, y, w, h = face or (0.4, 0.15, 0.22, 0.3)
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse(((x - w * 1.6) * im.width, (y - h * 0.9) * im.height, (x + w * 2.6) * im.width, im.height * 1.4), fill=255)
    return m.filter(ImageFilter.GaussianBlur(w * im.width * 0.5))


def _person(st: dict, key: str, toward: str) -> tuple[dict, tuple] | None:
    """One person's photo taken apart, turned so that they look to that side, and where their face is in it. None when no face
    was found in it: a guess once put a face over the headline, twice as large as it should be."""
    rec = st["photos"].get(key or "")
    if not rec or not rec.get("face"):
        return None
    try:
        lay = layers(cc.root() / rec["file"])
    except OSError:
        return None
    x, y, w, h = rec["face"]
    if cc._faces_away(st, key, toward=toward):
        lay = {"pre": ImageOps.mirror(lay["pre"]), "a": ImageOps.mirror(lay["a"]),
               "room": lay["room"][:, ::-1] if lay["room"] is not None else None}
        x = 1 - x - w
    return lay, (x, y, w, h)


def _place(st: dict, key: str, who: str) -> dict | None:
    """Where one person goes, in 1280 x 720 units. It depends on their own photo only, so changing one person never moves
    the other. The face size is fixed; a person whose hair or hand would reach under the words moves out a little, and a
    head the photo cuts off at the top goes up until the cut is at the edge of the thumbnail."""
    import numpy as np  # noqa: PLC0415
    got = _person(st, key, "right" if who == "guest" else "left")
    if not got:
        return None
    lay, (x, y, w, h) = got
    iw, ih = lay["a"].size
    r = FACE_H / max(1.0, h * ih)                       # thumbnail units per photo pixel
    a = np.asarray(lay["a"].reduce(4), np.uint8) > 128
    fcx, fy = (x + w / 2) * iw, y * ih

    def reach(from_y: float, to_y: float, share: float, of=None) -> float | None:
        """How far the person (or the given part of them) comes towards the middle between two heights, measured from the centre
        of their face."""
        rows = (a if of is None else of)[max(0, int((fy + (from_y - FACE_TOP) / r) / 4)):max(0, int((fy + (to_y - FACE_TOP) / r) / 4)) + 1]
        rows = rows[rows.any(axis=1)] if rows.size else rows
        if not rows.size:
            return None
        rows = rows[:, ::-1] if who == "guest" else rows
        edge = np.percentile(np.argmax(rows, axis=1), 100 - share) * 4       # from the side nearest the middle
        return (iw - edge - fcx if who == "guest" else fcx - edge) * r
    # the face stays clear of the words and a hand at the chin nearly; hair and the slope of a shoulder may run under them
    head = FACE_W * FACE_H / 2
    low = reach(FACE_TOP + 0.62 * FACE_H, WORDS["y1"], 50)
    most = max(head, low - 45 if low is not None else 0.0)
    cx = (max(CX_LIMIT[who], min(SPOTS[who], KEEP_CLEAR[who] - most)) if who == "guest"
          else min(CX_LIMIT[who], max(SPOTS[who], KEEP_CLEAR[who] + most)))
    light = np.asarray(lay["pre"].reduce(4).convert("L"), np.uint8) > 112      # dark hair behind the words is fine, a hand isn't
    far = reach(WORDS["y0"], WORDS["y1"] + 25, 98, a & light[: a.shape[0], : a.shape[1]]) or 0.0
    arm = cx + far - KEEP_CLEAR[who] if who == "guest" else KEEP_CLEAR[who] - (cx - far)
    top = FACE_TOP
    if a[:2].any() and fy * r < FACE_TOP:               # the photo cuts the head off
        top = max(60, fy * r)
    return {"who": who, "lay": lay, "r": r, "x0": cx - fcx * r, "y0": top - fy * r, "cx": cx, "top": top,
            "edge": cx + head if who == "guest" else cx - head, "arm": bool(arm > ARM)}


def _light_wall(colour: tuple, w: int, h: int):
    """A light plaster wall: brightest behind the words, a little shade at the sides, and just enough unevenness to look real."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    xs, ys = np.linspace(0, W, w, dtype=np.float32)[None, :], np.linspace(0, H, h, dtype=np.float32)[:, None]
    shade = 1.02 - 0.10 * ((xs - WORDS["cx"]) / 640) ** 2 - 0.05 * (ys / H)
    rough = np.random.default_rng(3).normal(0, 1, (90, 160)).astype(np.float32)
    rough = cv2.resize(cv2.GaussianBlur(rough, (0, 0), 2.2), (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(np.float32(colour) * (shade + 0.02 * rough)[..., None], 0, 255).astype(np.float32)


def _wall(people: list[dict], w: int, h: int, s: float):
    """The studio behind the two of them: each side is the room from that person's own photo, out of focus and dark,
    darkest in the middle where the words go."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    lw, lh = W // 4, H // 4
    got = {}
    for p in people:
        room = p["lay"]["room"]
        if room is None:
            continue
        k = p["lay"]["a"].width / room.shape[1] * p["r"] / 4
        m = np.float32([[k, 0, p["x0"] / 4], [0, k, p["y0"] / 4]])
        got[p["who"]] = cv2.warpAffine(np.ascontiguousarray(room), m, (lw, lh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    plain = np.full((lh, lw, 3), (30, 30, 33), np.float32)
    left = got.get("guest")
    right = got.get("host")
    left = left if left is not None else right[:, ::-1] if right is not None else plain
    right = right if right is not None else left[:, ::-1]
    xs = np.linspace(0, W, lw, dtype=np.float32)[None, :]
    ys = np.linspace(0, H, lh, dtype=np.float32)[:, None]
    mix = _smooth(xs, 430, 850)[..., None]
    wall = cv2.GaussianBlur(left * (1 - mix) + right * mix, (0, 0), 4)
    light = LIGHT * (1 - 0.55 * np.exp(-((xs - WORDS["cx"]) / 330) ** 2)) * (1 - 0.35 * _smooth(ys, 380, 720))
    wall = wall * light[..., None]
    grey = wall.mean(-1, keepdims=True)
    wall = grey + (wall - grey) * 0.85
    middle = wall[WORDS["y0"] // 4:WORDS["y1"] // 4, 300 // 4:980 // 4].mean(-1)
    wall *= min(1.0, 52 / max(1.0, float(np.percentile(middle, 95))))      # a bright room never makes the words weak
    return cv2.resize(wall, (w, h), interpolation=cv2.INTER_CUBIC)


def _add_person(canvas, p: dict, s: float) -> None:
    """The person's own pixels onto the studio, faded out where their photo ends."""
    import numpy as np  # noqa: PLC0415
    h, w = canvas.shape[:2]
    iw, ih = p["lay"]["a"].size
    pw, ph = max(1, round(iw * p["r"] * s)), max(1, round(ih * p["r"] * s))
    x0, y0 = round(p["x0"] * s), round(p["y0"] * s)
    cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(w, x0 + pw), min(h, y0 + ph)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    crop = (cx0 - x0, cy0 - y0, cx1 - x0, cy1 - y0)
    a = np.asarray(p["lay"]["a"].resize((pw, ph), Image.LANCZOS).crop(crop), np.float32) / 255
    pre = np.asarray(p["lay"]["pre"].resize((pw, ph), Image.LANCZOS).crop(crop), np.float32)
    fade = np.ones(a.shape, np.float32)
    if y0 + ph < h:
        fade *= 1 - _smooth(np.arange(cy0, cy1, dtype=np.float32)[:, None], y0 + ph - 150 * s, y0 + ph - 6 * s)
    xs = np.arange(cx0, cx1, dtype=np.float32)[None, :]
    if x0 > 0:
        fade *= _smooth(xs, x0, x0 + 60 * s)
    if x0 + pw < w:
        fade *= 1 - _smooth(xs, x0 + pw - 60 * s, x0 + pw)
    part = canvas[cy0:cy1, cx0:cx1]
    part *= 1 - (a * fade)[..., None]
    part += pre * fade[..., None]


# ------------------------------------------------------------------ the words

def box_for(hook: str, accent: str, n: int) -> str:
    """Which words get the box on a new cover: covers take turns, so three of them don't look the same. The first line only when
    the payoff comes last, as in the examples."""
    top, _, bottom = cc.three_lines(hook, accent)
    return "first" if n % 2 and top and not bottom and top.upper() not in ("A", "AN") else "main"


def apart(text: str) -> str:
    """Drawn heavier, the two halves of an Oswald quote mark grow into one blot: as two single ones they keep their distance."""
    return text.replace("“", "‘‘").replace("”", "’’")


def _headline(canvas: Image.Image, hook: str, accent: str, colours: str, s: float, boxed: str = "main") -> tuple[dict, tuple]:
    """The words in up to three lines, the payoff word huge, by the text checklist (leading, alignment, contrast, hierarchy,
    tracking). No shadow, outline or glow. They keep their place when the pictures below change or are taken off.
    Returns the checklist and the box the words take."""
    import numpy as np  # noqa: PLC0415
    top, big, bottom = (apart(cc._caps_text(t)) for t in cc.three_lines(hook, accent))
    if top in ("A", "AN"):                             # never a lone "A" on a line of its own
        top, big = "", f"{top} {big}"
    look = COLOURS.get(colours) or COLOURS[DEFAULT_COLOURS]
    bar = boxed == "first" and bool(top)               # the box is behind the first line, else behind the payoff word
    block = not bar
    d = ImageDraw.Draw(canvas)
    cx, maxw = WORDS["cx"] * s, WORDS["maxw"] * s
    y0, y1 = WORDS["y0"] * s, WORDS["y1"] * s

    def fit(text: str, cap: float, width: float, narrow: float = 1.0) -> tuple:
        """(font, how much heavier it is drawn, its capitals' height, its width, how narrow) for a line this tall at most."""
        z = round(cap * s / 0.81)
        while True:
            f = cc.font("Oswald", z, "Bold")
            q = 1.0
            for _ in range(3):                         # narrower letters are drawn heavier, so their stems stay as strong
                k = max(1, round(z * (HEAVIER + 0.05 * (1 - q))))
                wide = d.textlength(text, font=f) + 2 * k + GAP * 2 * k * (len(text) - 1)
                q = max(narrow, min(1.0, width / wide))
            if wide * q <= width + 1 or z <= 12:
                return f, k, cc._cap(f), wide * q, q
            z = min(z - 1, int(z * width / (wide * q)))
    scale = 1.0
    for _ in range(12):
        B = fit(big, CAPS["payoff"] * scale, maxw * (0.93 if block else 1), SQUEEZE) if big else None
        small = min(CAPS["line"] * scale, (B[2] / s / 1.75) if B else 999)
        T, U = (fit(x, small, maxw * (0.93 if x is top and bar else 0.96)) if x else None for x in (top, bottom))
        pad_b, pad_t = round(B[2] * 0.13) if block and B else 0, round(T[2] * 0.24) if bar and T else 0
        caps = [x[2] for x in (T, U) if x]
        gap = round(0.24 * min(caps)) if caps else 0
        total = (B[2] + 2 * pad_b if B else 0) + sum(c + gap for c in caps) + 2 * pad_t
        if total <= y1 - y0:
            break
        scale *= max(0.8, (y1 - y0) / total) * 0.995
    y = y0 + max(0.0, (y1 - y0 - total) / 2)
    side_b, side_t = round(B[2] * 0.15) if block and B else 0, round(T[2] * 0.42) if bar and T else 0
    half = max((x[3] / 2 + e for x, e in ((T, side_t), (B, side_b), (U, 0)) if x), default=0)
    box = (cx - half, y, cx + half, y + total)
    centres, reads = [], []

    def line(text: str, x: tuple, y: float, colour) -> None:
        """One line of capitals, drawn a little heavier than the font: wider, not rounder, so its corners stay crisp."""
        import cv2  # noqa: PLC0415
        f, k, cap, _, q = x
        m = f.getbbox(text, anchor="ls")
        ink = Image.new("L", (m[2] - m[0] + round(2 * k * (1 + GAP * len(text))) + 4, m[3] - m[1] + 2), 0)
        pen = ImageDraw.Draw(ink)
        for i, ch in enumerate(text):                  # each letter a little further on, so the heavier ones never touch
            at = f.getlength(text[: i + 1]) - f.getlength(ch) + i * GAP * 2 * k
            pen.text((1 + k - m[0] + at, 1 - m[1]), ch, font=f, fill=255, anchor="ls")
        ink = Image.fromarray(cv2.dilate(np.asarray(ink), np.ones((1, 2 * k + 1), np.uint8)))
        ink = ink.crop((ink.getbbox()[0], 0, ink.getbbox()[2], ink.height)) if ink.getbbox() else ink      # centred by its ink
        if q < 1:
            ink = ink.resize((max(1, round(ink.width * q)), ink.height), Image.LANCZOS)
        left = round(cx - ink.width / 2)
        behind = np.asarray(canvas.crop((left, round(y), left + ink.width, round(y + cap))).convert("RGB"), np.float32).reshape(-1, 3)
        ground = np.percentile(behind, 92 if cc._lum(colour) > 0.3 else 8, axis=0)      # the part of it that is hardest to read on
        reads.append(cc._ratio(cc._lum(colour), cc._lum(tuple(float(v) for v in ground))))
        canvas.paste(colour, (left, round(y + cap) + m[1] - 1), ink)
        centres.append(left + ink.width / 2)
    if T:
        if bar:
            d.rectangle((cx - T[3] / 2 - side_t, y, cx + T[3] / 2 + side_t, y + T[2] + 2 * pad_t), fill=look["box"])
        line(top, T, y + pad_t, look["boxed"] if bar else look["small"])
        y += T[2] + 2 * pad_t + gap
    if B:
        if block:
            d.rectangle((cx - B[3] / 2 - side_b, y, cx + B[3] / 2 + side_b, y + B[2] + 2 * pad_b), fill=look["box"])
        line(big, B, y + pad_b, look["boxed"] if block else look["big"])
        y += B[2] + 2 * pad_b
    if U:
        line(bottom, U, y + gap, look["small"])
    big_on = reads[1 if T else 0] if B else 99.0
    small_on = min([r for i, r in enumerate(reads) if not B or i != (1 if T else 0)], default=99.0)
    worst = min(big_on, small_on)
    off = max(centres) - min(centres) if len(centres) > 1 else 0
    rep = {
        "hierarchy": {"ok": not caps or not B or B[2] >= 1.5 * max(caps) - 1,
                      "note": f"payoff {round(B[2]) if B else 0} px tall, other lines {', '.join(str(round(z)) for z in caps) or 'none'} px"},
        "tracking": {"ok": True, "note": "Oswald, drawn a little heavier, letters evenly close"},
        "leading": {"ok": not caps or 0.12 * min(caps) <= gap <= 0.45 * min(caps), "note": f"{gap} px between the lines"},
        "alignment": {"ok": off <= max(2, canvas.width * 0.01),
                      "note": "all lines centred" if off <= max(2, canvas.width * 0.01) else f"lines {off:.0f} px apart"},
        "contrast": {"ok": worst >= cc.MIN_CONTRAST, "note": f"payoff {big_on:.1f} to 1"
                     + (f", other lines {small_on:.1f} to 1" if caps else "")
                     + (": put the box behind the main word" if bar and big_on < cc.MIN_CONTRAST else "")},
        "_caps": (min(caps) if caps else 0, B[2] if B else 0),
    }
    return rep, tuple(v / s for v in box)


def _ink(canvas: Image.Image, shapes: list, box: tuple, colour, s: float, edge: float = 0) -> None:
    """Hand-drawn shapes (polygons, in 1280 x 720 units) in one colour, with a thin white edge around them if asked."""
    k = 4
    x0, y0, x1, y1 = (round(v * s) for v in box)
    m = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k), 0)
    d = ImageDraw.Draw(m)
    for pts in shapes:
        d.polygon([((x * s - x0) * k, (y * s - y0) * k) for x, y in pts], fill=255)
    m = m.resize((x1 - x0, y1 - y0), Image.LANCZOS)
    if edge:
        r = max(1, round(edge * s))
        canvas.paste(WHITE, (x0, y0), m.filter(ImageFilter.MaxFilter(2 * r + 1)).filter(ImageFilter.GaussianBlur(max(0.6, 0.5 * s))))
    canvas.paste(colour, (x0, y0), m)


def _brush(points: list, widths: list) -> list:
    """The outline of a brush line through these points, as wide at each as given."""
    import math  # noqa: PLC0415
    left, right = [], []
    for i, ((x, y), w) in enumerate(zip(points, widths)):
        (ax, ay), (bx, by) = points[max(0, i - 1)], points[min(len(points) - 1, i + 1)]
        n = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / n, (bx - ax) / n
        left.append((x + nx * w / 2, y + ny * w / 2))
        right.append((x - nx * w / 2, y - ny * w / 2))
    return left + right[::-1]


def _curve(a: tuple, b: tuple, c: tuple, n: int = 60) -> list:
    """Points on the curve from a to c, pulled towards b."""
    return [((1 - u) ** 2 * a[0] + 2 * u * (1 - u) * b[0] + u * u * c[0], (1 - u) ** 2 * a[1] + 2 * u * (1 - u) * b[1] + u * u * c[1])
            for u in (i / n for i in range(n + 1))]


def _stroke(canvas: Image.Image, box: tuple, colour, s: float) -> None:
    """One brush stroke under the words, thick where the brush lands and running out to a point."""
    x, w = WORDS["cx"], max(270.0, min(480.0, (box[2] - box[0]) * 0.72))
    y = box[3] + 21
    pts = _curve((x - w / 2, y + 13), (x - w * 0.02, y - 13), (x + w / 2, y + 3))
    n = len(pts) - 1
    widths = [12.5 * min(1.0, (i / n) / 0.12) ** 0.5 * (1 - 0.92 * max(0.0, (i / n - 0.30) / 0.70) ** 1.5) for i in range(n + 1)]
    _ink(canvas, [_brush(pts, widths)], (x - w / 2 - 12, y - 16, x + w / 2 + 12, y + 28), colour, s)


# ------------------------------------------------------------------ the supporting pictures

def card_boxes(count: int, arrow: bool = False) -> list[tuple]:
    """Where the prints go, in 1280 x 720 units: the box around each, tilted as it is."""
    import math  # noqa: PLC0415
    out = []
    for name in (("one",) if count == 1 else ("left", "right")):
        x, y, w, h, turn = PRINTS[name]
        a = math.radians(abs(turn))
        bw, bh = w * math.cos(a) + h * math.sin(a), h * math.cos(a) + w * math.sin(a)
        out.append((x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2))
    return out


def print_size(name: str = "right") -> tuple[int, int]:
    """How large the picture inside a print is, in 1280 x 720 units."""
    _, _, w, h, _ = PRINTS[name]
    return w - 2 * EDGE, h - 2 * EDGE


def card_crop(file: Path, w: int, h: int) -> Image.Image:
    """A supporting picture cropped to its place, otherwise as it is. When someone's face is in it, the crop goes round them."""
    im = ImageOps.exif_transpose(Image.open(file)).convert("RGB")
    fx, fy = 0.5, 0.35 if im.height > im.width else 0.5
    face = cc._face_landmarks(im)
    if face and face[3] > 0.07:
        r = max(w / im.width, h / im.height)
        # as large as 1.9 times enlarged on a 4K thumbnail, whatever size this one is drawn at, so a draft and its 4K are the same
        close = min(1.7, 0.27 * h / (face[3] * im.height * r), 1.9 / 3 / max(print_size()[0] / im.width, print_size()[1] / im.height))
        if close > 1.05:                               # someone small in their photo: closer, as long as it stays sharp
            cw, ch = w / r / close, h / r / close
            x = min(max(0.0, (face[0] + face[2] / 2) * im.width - cw / 2), im.width - cw)
            y = min(max(0.0, (face[1] - 0.75 * face[3]) * im.height), im.height - ch)
            return im.crop((round(x), round(y), round(x + cw), round(y + ch))).resize((w, h), Image.LANCZOS)
        more_w, more_h = im.width * r - w, im.height * r - h
        if more_w > 1:
            fx = min(1.0, max(0.0, ((face[0] + face[2] / 2) * im.width * r - w / 2) / more_w))
        if more_h > 1:
            fy = min(1.0, max(0.0, ((face[1] - 0.8 * face[3]) * im.height * r) / more_h))
    return cc._fit(im, w, h, (fx, fy))


def _card(canvas: Image.Image, file: Path, name: str, s: float, before: bool = False) -> bool:
    """One supporting picture as a tilted photo print: a white edge and a soft natural shadow, the picture itself as it is (never
    redrawn). before: the "before" of a change is shown in black and white, so the eye reads old, then new."""
    x, y, w, h, turn = PRINTS[name]
    pw, ph, b = round(w * s), round(h * s), max(2, round(EDGE * s))
    try:
        im = card_crop(file, pw - 2 * b, ph - 2 * b)
    except OSError:
        return False
    if before:
        im = ImageOps.grayscale(im).convert("RGB")
    m = round(40 * s)
    sheet = Image.new("RGBA", (pw + 2 * m, ph + 2 * m), (*WHITE, 0))
    ImageDraw.Draw(sheet).rectangle((m, m, m + pw - 1, m + ph - 1), fill=(*WHITE, 255))
    sheet.paste(im, (m + b, m + b))
    sheet = sheet.rotate(turn, Image.BICUBIC, expand=True)
    at = (round(x * s - sheet.width / 2), round(y * s - sheet.height / 2))
    a = sheet.getchannel("A")
    shade = a.point(lambda v: v * 150 // 255).filter(ImageFilter.GaussianBlur(11 * s))
    canvas.paste((0, 0, 0), (at[0] + round(4 * s), at[1] + round(9 * s)), shade)
    canvas.paste(sheet.convert("RGB"), at, a)
    return True


def _arrow(canvas: Image.Image, colour, s: float) -> None:
    """A hand-drawn arrow from the first print to the second: thin where it starts, thick at its head, with a thin white edge so it
    shows on any picture."""
    import math  # noqa: PLC0415
    tip = (681, 446)
    pts = _curve((556, 521), (579, 436), tip)
    n = len(pts) - 1
    cut = pts[: n - 7]                                 # the head starts a little before the tip
    line = _brush(cut, [3 + 9.5 * (i / n) ** 0.9 for i in range(len(cut))])
    (qx, qy) = pts[n - 12]
    a = math.atan2(tip[1] - qy, tip[0] - qx)
    head = [tip] + [(tip[0] - r * math.cos(a + t), tip[1] - r * math.sin(a + t)) for r, t in ((42, -0.56), (28, 0.0), (42, 0.56))]
    _ink(canvas, [line, head], (535, 400, 705, 540), colour, s, edge=2.4)


# ------------------------------------------------------------------ the thumbnail

def pictures(c: dict, o: dict) -> list[dict]:
    """The pictures on this thumbnail: the two prints, left then right (a cover made before there were any shows its scene); the one
    behind them both; or none, beside a quote."""
    from . import clip_covers_templates as templates
    template = templates.of(o)
    if template != "prints":
        return [o["full"]] if template == "full" and o.get("full") else []
    if "left" in o or "right" in o:
        return [p for p in (o.get("left"), o.get("right")) if p]
    return [p for p in cc._pictures_used(c, o, "instagram") if "name" not in p][:1]


def told(o: dict, sides: tuple) -> dict:
    """Whether the thumbnail has every picture its story needs. Shashank, 2026-12-24, about one with a single print: "there should be two
    images here right? at the bottom that do visual storytelling"."""
    gone = [side for side in sides if not o.get(side) and ((o.get("wanted") or {}).get(side) or any(o.get(x) for x in sides))]
    what = "the picture behind them is missing" if sides == ("full",) else \
        "both pictures are missing" if len(gone) > 1 else f"only one picture: two of them tell the story, and the {gone[0]} one is missing" if gone else ""
    return {"ok": not gone, "note": what + ". Put in your own with Use my own, or press Next picture" if gone else "every picture its story needs is there"}


def sign(canvas: Image.Image, guest: str, cx: float, right: float, s: float) -> None:
    """The HM logo in a circle at the bottom on Himeesh's side, and "FT: <GUEST>" under the guest, whose middle is at cx, left of right.
    Shashank, 2026-12-29: the logo is small and "at the same level of where the guest name is". It stands as near the corner as it can
    without the video's length on it: on a phone (375 wide, measured that day) YouTube's label starts at 1122 for 10:00 to 59:59, and at
    1145 for a shorter clip."""
    x, y, wide = LOGO
    logo = cc.hm_circle(wide * s)
    canvas.paste(logo, (round((x - wide / 2) * s), round((y - wide / 2) * s)), logo)
    if not guest:
        return
    d, side, left = ImageDraw.Draw(canvas), 12, FRAME + 14

    def wide_at(lines: list[str], z: float) -> float:
        return max(d.textlength(x, font=cc.font("Oswald", round(z * s), "SemiBold")) for x in lines) / s + 2 * side
    words, z = f"FT: {guest.upper()}".split(), 32
    lines = [" ".join(words)]
    while z > 21 and wide_at(lines, z) > right - left:
        z -= 1
    if wide_at(lines, z) > right - left and len(words) > 2:            # a long name goes on two lines before it gets too small to read
        lines = min(([" ".join(words[:k]), " ".join(words[k:])] for k in range(2, len(words))), key=lambda two: wide_at(two, 21))
    while z > 10 and wide_at(lines, z) > right - left:
        z -= 1
    f = cc.font("Oswald", round(z * s), "SemiBold")
    half, cap = wide_at(lines, z) / 2, cc._cap(f)
    cx = max(left + half, min(cx, right - half))
    step, mid = 1.5 * cap, y * s
    tall = cap * 0.95 + step * (len(lines) - 1) / 2
    d.rectangle((round((cx - half) * s), round(mid - tall), round((cx + half) * s), round(mid + tall)), fill=cc.STYLES["Blueprint"]["band"])
    for k, line in enumerate(lines):
        d.text((round(cx * s), round(mid + cap / 2 + step * (k - (len(lines) - 1) / 2))), line, font=f, fill=(0, 0, 0), anchor="ms")


def _frame(canvas: Image.Image, s: float) -> None:
    """The yellow frame, at the very edge: further in it ran across the ear of whoever stands there."""
    ImageDraw.Draw(canvas).rectangle((0, 0, canvas.width - 1, canvas.height - 1), outline=cc.STYLES["Blueprint"]["band"],
                                     width=max(2, round(FRAME * s)))


def render(c: dict, o: dict, s: float, st: dict):
    """(the thumbnail at scale s, the checklist), in the template this cover is in."""
    from . import clip_covers_templates as templates
    im, rep = templates.DRAW.get(templates.of(o), draw_prints)(c, o, s, st)
    rep["faces"] = looked_at(im, *rep.pop("_people"), s)
    return im, rep


def looked_at(im: Image.Image, people: list[tuple], st: dict, keys: dict, s: float) -> dict:
    """The finished thumbnail, looked at as a viewer would: every face is there, in its place and as large as the other one, nothing
    lies over it, and the two look at each other. people: (who, where they were put, how tall the face should be, the side they
    look to); keys: whose photo should be on it. A face the finder can't see in the photo itself (a profile) is no alarm."""
    said, who = [], []

    def no(w: str, what: str) -> None:
        said.append(what.format("the guest" if w == "guest" else cc.host()))
        who.append(w)
    here = {w for w, *_ in people}
    for w, key in keys.items():
        if key and key in st["photos"] and w not in here:
            no(w, "no face was found in the photo of {}")
    for w, p, tall, toward in people:
        got = _seen(im, p, tall, s)
        if got is None:
            if cc._find_face(p["lay"]["pre"]):
                no(w, "the face of {} isn't where it should be, or something lies over it")
            continue
        (dx, dy), size, turn = got
        if abs(dx) > 0.2 or abs(dy) > 0.2 or not 0.75 < size < 1.33:
            no(w, "the face of {} isn't in its place or not the right size")
        elif not _over(turn if toward == "right" else -turn, st["photos"].get(keys.get(w)) or {}):
            no(w, "{} doesn't look at the other one" if len(people) > 1 else "{} doesn't look at the words")
    return {"ok": not said, "note": "; ".join(said) or "every face is in its place, and they look at each other", "who": list(dict.fromkeys(who))}


def _over(turn: float, v: dict) -> bool:
    """Whether someone looks to the side they should. turn: how far the head is turned that way. With the head straight it is up to the eyes,
    which only Claude can tell (the tags of the photo)."""
    if abs(turn) >= 0.12:
        return turn > 0
    return v.get("facing") in ("picture-left", "picture-right") and v.get("gaze") not in ("camera", "up", "down")


def _seen(im: Image.Image, p: dict, tall: float, s: float) -> tuple | None:
    """What the face finder sees where this person's face should be: (how far off, how large, which way it turns), in faces."""
    for more in (0.55, 1.0):                           # once close, once with more around it
        x0, y0 = p["cx"] - (0.5 + more) * tall, p["top"] - more * tall
        x1, y1 = p["cx"] + (0.5 + more) * tall, p["top"] + (1 + more) * tall
        part = im.crop(tuple(round(v * s) for v in (x0, y0, x1, y1)))
        got = cc._find_face(part)
        if got:
            break
    else:
        return None
    f, (gw, _) = got
    k = (x1 - x0) / gw                                 # thumbnail units per pixel the finder looked at
    ex, ey, mx, my = (f[4] + f[6]) / 2, (f[5] + f[7]) / 2, (f[10] + f[12]) / 2, (f[11] + f[13]) / 2
    d = max(1.0, float(((mx - ex) ** 2 + (my - ey) ** 2) ** 0.5))      # as clip_covers._face_landmarks measures a photo
    return ((float(x0 + (ex + mx) / 2 * k - p["cx"]) / tall, float(y0 + (ey - d) * k - p["top"]) / tall), 2.8 * d * k / tall, cc.head_turn(f))


def draw_prints(c: dict, o: dict, s: float, st: dict):
    """The template used from the start: both of them, the headline, and two tilted prints at the bottom."""
    import numpy as np  # noqa: PLC0415
    w, h = round(W * s), round(H * s)
    mood = (c.get("plan") or {}).get("mood", "curious")
    # always both on YouTube: a reel cover with the guest alone borrows Himeesh's best photo for the mood
    host_key = o.get("host_photo") or (cc.ordered_photos(cc.host(), mood, st, "host", c) or [""])[0]
    people = [p for p in (_place(st, host_key, "host"), _place(st, o.get("guest_photo") or "", "guest")) if p]
    look = COLOURS.get(o.get("colours")) or COLOURS[DEFAULT_COLOURS]
    arr = _light_wall(look["wall"], w, h) if look["wall"] else _wall(people, w, h, s)
    for p in people:                                   # Himeesh first, so the guest is in front if they ever meet
        _add_person(arr, p, s)
    ys = np.arange(h, dtype=np.float32)[:, None, None] / s
    arr *= 1 - 0.82 * _smooth(ys, 510, 720)            # the bottom settles into the dark, for the name and the logo
    arr += np.random.default_rng(7).random((h, w, 1), np.float32)      # a hair of grain, so dark blends never band
    canvas = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")
    del arr

    rep, box = _headline(canvas, o.get("hook") or "", o.get("accent") or "", o.get("colours") or DEFAULT_COLOURS, s, o.get("box") or "main")
    _stroke(canvas, box, look["stroke"], s)
    pics = [p for p in pictures(c, o) if (cc.root() / p["file"]).is_file()]
    arrow = bool(o.get("arrow")) and len(pics) == 2
    drawn = [_card(canvas, cc.root() / p["file"], where, s, before=arrow and where == "left")
             for p, where in zip(pics, ("one",) if len(pics) == 1 else ("left", "right"))]
    if arrow and all(drawn):
        _arrow(canvas, look["arrow"], s)

    sign(canvas, cc.shown_guest(c), SPOTS["guest"], PRINTS["left"][0] - 142, s)
    _frame(canvas, s)

    def name(p: dict) -> str:
        return "the guest" if p["who"] == "guest" else cc.host()
    hit = [p for p in people if (p["edge"] - box[0] if p["who"] == "guest" else box[2] - p["edge"]) > 8]
    arms = [p for p in people if p["arm"] and p not in hit]
    said = ([f"the words touch {' and '.join(map(name, hit))}"] if hit else []) + \
           ([f"an arm of {' and '.join(map(name, arms))} shows behind the words: choose another photo"] if arms else [])
    rep["spacing"] = {"ok": not said, "note": "; ".join(said) or "the words are clear of both faces", "who": [p["who"] for p in hit + arms]}
    rep["pictures"] = told(o, ("left", "right"))
    rep["_people"] = ([(p["who"], p, FACE_H, "right" if p["who"] == "guest" else "left") for p in people], st,
                      {"host": host_key, "guest": o.get("guest_photo") or ""})
    return canvas, cc._mobile(rep, "youtube", w, FACE_H * s if people else 0)
