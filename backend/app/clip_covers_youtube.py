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
# The word colours the prompt allows: (the small lines, the payoff word, the block behind the payoff, a light panel
# behind all the words). White + deep red is the default, on the dark studio.
COLOURS = {
    "white-red": {"label": "White and deep red", "small": WHITE, "big": WHITE, "block": DEEP_RED, "panel": None},
    "black-red": {"label": "Black and deep red", "small": BLACK, "big": DEEP_RED, "block": None, "panel": WHITE},
    "black-white": {"label": "Black and white", "small": WHITE, "big": BLACK, "block": WHITE, "panel": None},
}
DEFAULT_COLOURS = "white-red"
# The stories two supporting pictures can tell (section 7 of the prompt), and whether an arrow joins them.
STORIES = {"failure to success": True, "old to new": True, "middle class to wealth": True, "rejection to success": True,
           "movie to real life": True, "two sides": False}

FACE_H, FACE_TOP = 300, 150               # both faces, always the same size
SPOTS = {"guest": 175, "host": 1110}      # face centres
KEEP_CLEAR = {"guest": 304, "host": 976}  # heads and hands stay outside the words' column
CX_LIMIT = {"guest": 124, "host": 1158}   # how far out a person may move for that, so the frame never cuts the face
ARM = 190      # an arm reaching further than this into the words' column shows between the words: 234 and up for a stretched
               # one, 150 at most for shoulders and hands at the chin (24 stills of Sharry's clip 8)
WORDS = {"cx": 640, "y0": 40, "y1": 418, "maxw": 640}
PAYOFF = 235                  # the biggest a short payoff word gets ("HIT"), so its block keeps clear of the shoulders
CARDS = {"y": 446, "w": 246, "h": 172, "gap": 34, "arrow_gap": 62, "one": (326, 178)}
LIGHT = 1.2                               # how much of the studio's own light is left behind them
LAYER_VERSION = 1                         # bump when the cut-out below changes, so it is made again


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


def layers(src: Path) -> dict:
    """One photo taken apart, cached by its content: "pre" (the person's own pixels, times "a"), "a" (how much of each
    pixel is them) and "room" (the studio without them, small; None for a ready-made cut-out)."""
    import cv2  # noqa: PLC0415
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
            room = _room(rgb, a)
            pre = _take_out_wall(rgb, a, cv2.resize(room, im.size, interpolation=cv2.INTER_CUBIC))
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


def _place(st: dict, key: str, who: str) -> dict | None:
    """Where one person goes, in 1280 x 720 units. It depends on their own photo only, so changing one person never moves
    the other. The face size is fixed; a person whose hair or hand would reach under the words moves out a little, and a
    head the photo cuts off at the top goes up until the cut is at the edge of the thumbnail."""
    import numpy as np  # noqa: PLC0415
    rec = st["photos"].get(key or "")
    if not rec:
        return None
    try:
        lay = layers(cc.root() / rec["file"])
    except OSError:
        return None
    x, y, w, h = rec.get("face") or (0.4, 0.15, 0.22, 0.3)
    flip = cc._faces_away(st, key, toward="right" if who == "guest" else "left")
    if flip:
        lay = {"pre": ImageOps.mirror(lay["pre"]), "a": ImageOps.mirror(lay["a"]),
               "room": lay["room"][:, ::-1] if lay["room"] is not None else None}
        x = 1 - x - w
    iw, ih = lay["a"].size
    r = FACE_H / max(1.0, h * ih)                       # thumbnail units per photo pixel
    a = np.asarray(lay["a"].reduce(4), np.uint8) > 128
    fcx, fy = (x + w / 2) * iw, y * ih

    def reach(from_y: float, to_y: float, share: float) -> float | None:
        """How far the person comes towards the middle between two heights, measured from the centre of their face."""
        rows = a[max(0, int((fy + (from_y - FACE_TOP) / r) / 4)):max(0, int((fy + (to_y - FACE_TOP) / r) / 4)) + 1]
        rows = rows[rows.any(axis=1)] if rows.size else rows
        if not rows.size:
            return None
        rows = rows[:, ::-1] if who == "guest" else rows
        edge = np.percentile(np.argmax(rows, axis=1), 100 - share) * 4       # from the side nearest the middle
        return (iw - edge - fcx if who == "guest" else fcx - edge) * r
    # the head stays clear of the words; a hand at the chin nearly; the slope of a shoulder may run under them
    head = reach(WORDS["y0"], FACE_TOP + 0.62 * FACE_H, 97)
    low = reach(FACE_TOP + 0.62 * FACE_H, WORDS["y1"], 50)
    most = max([v for v in (head, low - 25 if low is not None else None) if v is not None] or [0.0])
    cx = (max(CX_LIMIT[who], min(SPOTS[who], KEEP_CLEAR[who] - most)) if who == "guest"
          else min(CX_LIMIT[who], max(SPOTS[who], KEEP_CLEAR[who] + most)))
    far = reach(WORDS["y0"], WORDS["y1"] + 25, 98) or 0.0
    arm = cx + far - KEEP_CLEAR[who] if who == "guest" else KEEP_CLEAR[who] - (cx - far)
    top = FACE_TOP
    if a[:2].any() and fy * r < FACE_TOP:               # the photo cuts the head off
        top = max(60, fy * r)
    return {"who": who, "lay": lay, "r": r, "x0": cx - fcx * r, "y0": top - fy * r, "cx": cx, "top": top,
            "edge": cx + (head or 0) if who == "guest" else cx - (head or 0), "arm": bool(arm > ARM)}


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

def _headline(canvas: Image.Image, hook: str, accent: str, colours: str, s: float) -> tuple[dict, tuple]:
    """The words in up to three lines, the payoff word huge, by the text checklist (leading, alignment, contrast,
    hierarchy, tracking). No shadow, outline or glow. They keep their place when the pictures below change or are taken off.
    Returns the checklist and the box the words take."""
    import numpy as np  # noqa: PLC0415
    top, big, bottom = (cc._caps_text(t) for t in cc.three_lines(hook, accent))
    if top in ("A", "AN"):                             # never a lone "A" on a line of its own
        top, big = "", f"{top} {big}"
    look = COLOURS.get(colours) or COLOURS[DEFAULT_COLOURS]
    tf = cc.TYPEFACES["oswald"]
    fam, wt = tf["file"], tf["weight"]
    d = ImageDraw.Draw(canvas)
    margin = 24 if look["panel"] else 0
    cx, maxw = WORDS["cx"] * s, (WORDS["maxw"] - 2 * margin) * s
    y0, y1 = (WORDS["y0"] + margin) * s, (WORDS["y1"] - margin) * s
    block = look["block"] is not None
    # 0.89: with the red block's own margin (up to 34 units a side) it still ends inside the words' column
    size_b = cc._fit_size(d, big, wt, round(maxw * (0.89 if block else 1)), round(PAYOFF * s), round(60 * s), 0, fam) if big else 0
    track = 0.02

    def small(text: str, most: float) -> int:
        if not text:
            return 0
        z = min(round(most * s), round(size_b / 1.7))
        return cc._fit_size(d, text, wt, round(maxw * 0.96), z, round(30 * s), z * track, fam)
    for _ in range(8):             # a short payoff ("3?") could grow taller than the words' place: smaller until it fits
        size_t, size_u = small(top, 104), small(bottom, 120)
        f_b, f_t, f_u = (cc.font(fam, z, wt) if z else None for z in (size_b, size_t, size_u))
        cap_b, cap_t, cap_u = (cc._cap(f) if f else 0 for f in (f_b, f_t, f_u))
        pad = round(cap_b * 0.13) if block else 0
        caps = [c for c in (cap_t, cap_u) if c]
        gap = round(0.30 * min(caps)) if caps else 0
        total = cap_b + 2 * pad + sum(c + gap for c in caps)
        if total <= y1 - y0 or not big:
            break
        size_b = max(1, int(size_b * (y1 - y0) / total) - 1)
    y = y0 + max(0.0, (y1 - y0 - total) / 2)
    y_top = y
    widths = [d.textlength(big, font=f_b) if big else 0]
    for text, f, z in ((top, f_t, size_t), (bottom, f_u, size_u)):
        widths.append(d.textlength(text, font=f) + z * track * (len(text) - 1) if text else 0)
    side = round(cap_b * 0.14)
    half = max(widths[0] / 2 + (side if block else 0), widths[1] / 2, widths[2] / 2)
    box = (cx - half, y_top, cx + half, y_top + total)
    if look["panel"]:
        box = (box[0] - margin * s, box[1] - margin * s, box[2] + margin * s, box[3] + margin * s)
        d.rectangle(box, fill=look["panel"])
    behind = np.asarray(canvas.crop(tuple(round(v) for v in box)).convert("RGB"), np.float32).reshape(-1, 3)
    ground = tuple(float(v) for v in np.percentile(behind, 95 if sum(look["small"]) > 380 else 5, axis=0))
    centres = []

    def line(text, f, z, col, tr):
        cc._spaced(d, cx, y, text, f, col, z * tr)
        m = f.getbbox(text)
        centres.append(cx + ((m[0] + m[2]) / 2 - d.textlength(text, font=f) / 2) * (1 if tr == 0 else 0))
    if top:
        y += cap_t
        line(top, f_t, size_t, look["small"], track)
        y += gap
    if big:
        if block:
            d.rectangle((cx - widths[0] / 2 - side, y, cx + widths[0] / 2 + side, y + cap_b + 2 * pad), fill=look["block"])
        y += pad + cap_b
        line(big, f_b, size_b, look["big"], 0)
        y += pad
    if bottom:
        y += gap + cap_u
        line(bottom, f_u, size_u, look["small"], track)
    big_on = cc._ratio(cc._lum(look["big"]), cc._lum(look["block"] or look["panel"] or ground))
    small_on = cc._ratio(cc._lum(look["small"]), cc._lum(ground)) if caps else 99.0
    worst = min(big_on, small_on)
    off = max(centres) - min(centres) if len(centres) > 1 else 0
    others = [z for z in (size_t, size_u) if z]
    rep = {
        "hierarchy": {"ok": not others or size_b >= 1.5 * max(others) - 1,
                      "note": f"payoff {size_b} px, other lines {', '.join(str(z) for z in others) or 'none'} px"},
        "tracking": {"ok": True, "note": f"{tf['label']}: small lines {track:.0%} of their size, payoff 0%"},
        "leading": {"ok": not caps or 0.15 * min(caps) <= gap <= 0.45 * min(caps), "note": f"{gap} px between the lines"},
        "alignment": {"ok": off <= max(2, canvas.width * 0.01),
                      "note": "all lines centred" if off <= max(2, canvas.width * 0.01) else f"lines {off:.0f} px apart"},
        "contrast": {"ok": worst >= cc.MIN_CONTRAST, "note": f"payoff {big_on:.1f} to 1"
                     + (f", other lines {small_on:.1f} to 1" if caps else "")},
        "_caps": (min(caps) if caps else 0, cap_b),
    }
    return rep, tuple(v / s for v in box)


# ------------------------------------------------------------------ the supporting pictures

def card_boxes(count: int, arrow: bool) -> list[tuple]:
    """Where the supporting pictures go, in 1280 x 720 units."""
    y = CARDS["y"]
    if count == 1:
        w, h = CARDS["one"]
        return [(W / 2 - w / 2, y, W / 2 + w / 2, y + h)]
    w, h, g = CARDS["w"], CARDS["h"], CARDS["arrow_gap" if arrow else "gap"]
    x = W / 2 - w - g / 2
    return [(x, y, x + w, y + h), (x + w + g, y, x + 2 * w + g, y + h)]


def card_crop(file: Path, w: int, h: int) -> Image.Image:
    """A supporting picture cropped to its place, otherwise as it is."""
    im = ImageOps.exif_transpose(Image.open(file)).convert("RGB")
    return cc._fit(im, w, h, (0.5, 0.35 if im.height > im.width else 0.5))


def _card(canvas: Image.Image, file: Path, box: tuple, s: float) -> bool:
    """One supporting picture, as it is (never redrawn or recoloured), cropped to its place with a thin white edge and a
    soft natural shadow on the people behind it."""
    x0, y0, x1, y1 = (round(v * s) for v in box)
    b = round(5 * s)
    try:
        im = card_crop(file, x1 - x0 - 2 * b, y1 - y0 - 2 * b)
    except OSError:
        return False
    m = round(30 * s)
    shade = Image.new("L", (x1 - x0 + 2 * m, y1 - y0 + 2 * m), 0)
    ImageDraw.Draw(shade).rectangle((m, m + round(6 * s), m + x1 - x0, m + y1 - y0 + round(6 * s)), fill=165)
    canvas.paste((0, 0, 0), (x0 - m, y0 - m), shade.filter(ImageFilter.GaussianBlur(9 * s)))
    ImageDraw.Draw(canvas).rectangle((x0, y0, x1 - 1, y1 - 1), fill=WHITE)
    canvas.paste(im, (x0 + b, y0 + b))
    return True


def _arrow(canvas: Image.Image, x0: float, x1: float, y: float, s: float) -> None:
    """A thin curved arrow from the first picture to the second, like the main channel's "MANIFEST" thumbnail."""
    import math  # noqa: PLC0415
    k, m = 4, 24
    bw, bh = round((x1 - x0 + 2 * m) * s), round(90 * s)
    mask = Image.new("L", (bw * k, bh * k), 0)
    d = ImageDraw.Draw(mask)
    u = s * k
    pts = [((m + (x1 - x0) * t / 40) * u, (60 - 21 * 4 * (t / 40) * (1 - t / 40)) * u) for t in range(41)]
    d.line(pts, fill=255, width=round(5 * u), joint="curve")
    (ax, ay), (qx, qy) = pts[-1], pts[-6]
    a = math.atan2(ay - qy, ax - qx)
    d.polygon([(ax + 4 * u * math.cos(a), ay + 4 * u * math.sin(a))]
              + [(ax - 17 * u * math.cos(a + t), ay - 17 * u * math.sin(a + t)) for t in (-0.55, 0.55)], fill=255)
    canvas.paste(WHITE, (round((x0 - m) * s), round((y - 60) * s)), mask.resize((bw, bh), Image.LANCZOS))


# ------------------------------------------------------------------ the thumbnail

def pictures(c: dict, o: dict) -> list[dict]:
    """The supporting pictures on this option, left then right. A cover made before there were any shows its scene."""
    if "left" in o or "right" in o:
        return [p for p in (o.get("left"), o.get("right")) if p]
    return [p for p in cc._pictures_used(c, o, "instagram") if "name" not in p][:1]


def render(c: dict, o: dict, s: float, st: dict):
    """(the thumbnail at scale s, the checklist)."""
    import numpy as np  # noqa: PLC0415
    w, h = round(W * s), round(H * s)
    mood = (c.get("plan") or {}).get("mood", "curious")
    # always both on YouTube: a reel cover with the guest alone borrows Himeesh's best photo for the mood
    host_key = o.get("host_photo") or (cc.ordered_photos(cc.host(), mood, st, "host", c) or [""])[0]
    people = [p for p in (_place(st, host_key, "host"), _place(st, o.get("guest_photo") or "", "guest")) if p]
    arr = _wall(people, w, h, s)
    for p in people:                                   # Himeesh first, so the guest is in front if they ever meet
        _add_person(arr, p, s)
    ys = np.arange(h, dtype=np.float32)[:, None, None] / s
    arr *= 1 - 0.82 * _smooth(ys, 510, 720)            # the bottom settles into the dark, for the name and the logo
    arr += np.random.default_rng(7).random((h, w, 1), np.float32)      # a hair of grain, so dark blends never band
    canvas = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")
    del arr

    rep, box = _headline(canvas, o.get("hook") or "", o.get("accent") or "", o.get("colours") or DEFAULT_COLOURS, s)
    pics = [p for p in pictures(c, o) if (cc.root() / p["file"]).is_file()]
    arrow = bool(o.get("arrow")) and len(pics) == 2
    spots = card_boxes(len(pics), arrow) if pics else []
    drawn = [_card(canvas, cc.root() / p["file"], b, s) for p, b in zip(pics, spots)]
    if arrow and all(drawn):
        _arrow(canvas, spots[0][2] + 8, spots[1][0] - 9, (spots[0][1] + spots[0][3]) / 2 + 8, s)

    pal = cc.STYLES["Blueprint"]
    d = ImageDraw.Draw(canvas)
    guest = cc.shown_guest(c)
    if guest:                                          # "Ft. <guest>", small, bottom left, on a thin yellow line
        f = cc.font("Oswald", round(30 * s), "SemiBold")
        d.text((round(46 * s), round(638 * s)), f"Ft. {guest}", font=f, fill=WHITE)
        d.line((round(46 * s), round(683 * s), round(46 * s) + d.textlength(f"Ft. {guest}", font=f), round(683 * s)),
               fill=pal["band"], width=max(1, round(3 * s)))
    logo = cc.hm_mark(round(28 * s), WHITE)
    canvas.paste(logo, (round(w / 2 - logo.width / 2), round(653 * s)), logo)
    m = round(9 * s)
    d.rectangle((m, m, w - m - 1, h - m - 1), outline=pal["band"], width=max(2, round(4 * s)))

    def name(p: dict) -> str:
        return "the guest" if p["who"] == "guest" else cc.host()
    hit = [p for p in people if (p["edge"] - box[0] if p["who"] == "guest" else box[2] - p["edge"]) > 8]
    arms = [p for p in people if p["arm"] and p not in hit]
    said = ([f"the words touch {' and '.join(map(name, hit))}"] if hit else []) + \
           ([f"an arm of {' and '.join(map(name, arms))} shows behind the words: choose another photo"] if arms else [])
    rep["spacing"] = {"ok": not said, "note": "; ".join(said) or "the words are clear of both faces", "who": [p["who"] for p in hit + arms]}
    return canvas, cc._mobile(rep, "youtube", w, FACE_H * s if people else 0)
