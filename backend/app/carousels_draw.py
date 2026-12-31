"""Draws the Carousel Engine's slides. The design Shashank approved on 2026-12-30 ("The design is good ... It's wonderful"): the show's One quote
thumbnail in black and yellow, grown into one long strip. The yellow frame opens on the first slide and closes on the last one, one slide is all
yellow and holds the line to remember, the main text is in English, and what really happened or was said stands under it, told
and not quoted ("We don't put the dialogues there. We don't need it", 2026-12-31).

His rule about the pictures: "that should change based on what is being talked about". So the drawing on the slides isn't part of the design. Claude
picks a thing for each topic (THINGS: a head, coins, a battery, a path ...) and says on every slide how far along it is, so the thing itself tells
the story from the first slide to the last; when no thing fits, it draws one from lines and shapes ("drawing").

A slide, as carousels.py keeps it:
    {"lines": [{"text", "yellow"}], "lead": "", "key": bool, "quote": {"who", "words", "english"} | None, "story": str, "show": "both|host|guest|none",
     "stills": {"host": id, "guest": id}, "pieces": [{"thing", "amount", "change", "label"}]}

After them comes one more that is always the same (Shashank, 2026-12-30: "the last slide of the carousel should be just our logo with our Instagram
and YouTube username attached to it ... Instagram and YouTube logos, and under it the title"). It is drawn here and isn't one of Claude's slides."""
from __future__ import annotations

import math
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import clip_covers as cc

W, H = 1080, 1350
YELLOW, WHITE, BLACK = (240, 192, 47), (250, 249, 246), (10, 10, 11)
DARK, LIGHT, GREY = (150, 112, 14), (255, 222, 110), (196, 190, 176)
FRAME, LEFT = 12, 70
BASE, TOP = 760, 868               # where things stand, and where the main text begins
HEAD = 270                         # px from forehead to chin
OURS = (("instagram", "@himeeshmadaan"), ("youtube", "@himeeshmadaan"))      # both confirmed by Shashank, 2026-12-30
RATIO = 1.18                       # a thing is this much taller than it is wide

THINGS = {
    "head": "a person's head from the side, filled with coins up to amount. For how people think about money, saving, value. change out: coins fall out at the back; in: they drop in.",
    "mind": "the same head, filled with a scribble (amount 1: a tangle, 0: clear and empty). For worry, overthinking, stress, clarity.",
    "coins": "a stack of coins, amount high. For money that grows or runs out.",
    "battery": "a battery charged to amount. For energy, burnout, rest, motivation.",
    "plant": "a plant: 0 a seed in the soil, 0.5 a young plant, 1 a tree with fruit. For habits, growth, patience, learning, children.",
    "clock": "a clock with amount of the hour gone. For time, delay, urgency, patience.",
    "calendar": "a month's page with amount of its days ticked off. For streaks, discipline, habits, deadlines.",
    "steps": "a staircase with a person standing amount of the way up. For progress, careers, goals, going one step at a time.",
    "scale": "a balance: 0 the left side is heavy, 0.5 level, 1 the right side is heavy. For choices, priorities, fairness. left and right name what lies on it.",
    "door": "a door open by amount. For chances, fear of starting, new beginnings, being let in.",
    "heart": "a heart filled to amount. For love, relationships, self-worth, kindness, health. change out: it is cracked.",
    "chain": "a chain: 1 whole and tight, 0 broken apart. For addiction, bad habits, old beliefs, being held back.",
    "glass": "a glass filled to amount. For patience, capacity, enough, giving to others.",
    "wall": "a brick wall, amount high. For distance between people, protection, obstacles, building something brick by brick.",
    "phone": "a phone with notifications piling up by amount. For distraction, social media, attention.",
    "flame": "a flame as big as amount. For anger, passion, motivation, burnout.",
    "two people": "two people, amount close to each other (0 far apart, 1 side by side). For relationships, trust, loneliness, family.",
    "thought": "a thought cloud that rises from the head of the person on the slide (from a drawn head where nobody is), with what they dream, wish, think or imagine in it: text of at most 7 letters (\"₹\", \"?\", \"50 CR\"), or shapes as for a drawing, on a sheet 100 wide and 60 high. amount 0: an empty outline with it, 1: the cloud is filled and bright. who (host or guest) when both are there. For dreams, wishes, fears, plans, what somebody has in mind. What is in it changes from slide to slide.",
    "drawing": "your own simple drawing, when nothing above says it at once: shapes, a list of up to 24 of {\"kind\": \"line|shape|circle|text\", \"points\": [[x, y], ...], \"round\": true for a smooth curve, \"r\": radius of a circle, \"text\": \"...\", \"size\": 14, \"fill\": \"none|main|soft\", \"width\": 3}, on a sheet 100 wide and 118 high, y pointing down, standing on y = 118.",
}


def _curve(p: list, n: int = 12) -> list:
    """A smooth line through these points."""
    q, out = [p[0], *p, p[-1]], []
    for k in range(1, len(q) - 2):
        p0, p1, p2, p3 = q[k - 1:k + 3]
        for j in range(n):
            t = j / n
            out.append(tuple(0.5 * (2 * p1[m] + (p2[m] - p0[m]) * t + (2 * p0[m] - 5 * p1[m] + 4 * p2[m] - p3[m]) * t * t
                                    + (3 * p1[m] - p0[m] - 3 * p2[m] + p3[m]) * t ** 3) for m in (0, 1)))
    return [*out, tuple(p[-1])]


class _Pen:
    """Draws on a sheet of 100 by 118 units, w pixels wide, with room around it for what falls out."""

    def __init__(self, w: int, ink: bool = False):
        self.w, self.s, self.k = w, 2, w * 2 / 100
        self.pad = round(self.w * self.s * 0.4)
        self.im = Image.new("RGBA", (w * 2 + 2 * self.pad, round(w * 2 * RATIO) + 2 * self.pad), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.main, self.soft = (BLACK, (60, 48, 12)) if ink else (YELLOW, DARK)
        self.inside = YELLOW if ink else (24, 22, 17)
        self.bright, self.edge = ((46, 42, 32), YELLOW) if ink else (LIGHT, DARK)
        self.on = YELLOW if ink else BLACK

    def at(self, p) -> tuple[float, float]:
        return self.pad + p[0] * self.k, self.pad + p[1] * self.k

    def line(self, pts, width: float = 2.6, col=None, smooth: bool = False):
        pts = [self.at(p) for p in (_curve(pts) if smooth and len(pts) > 2 else pts)]
        col, wd = col or self.main, max(1, round(width * self.k))
        self.d.line(pts, fill=col, width=wd, joint="curve")
        for x, y in (pts[0], pts[-1]):
            self.d.ellipse((x - wd / 2, y - wd / 2, x + wd / 2, y + wd / 2), fill=col)

    def shape(self, pts, fill=None, line=True, width: float = 2.6, smooth: bool = False):
        pts = _curve([*pts, pts[0]]) if smooth else [*pts, pts[0]]
        if fill:
            self.d.polygon([self.at(p) for p in pts], fill=fill)
        if line:
            self.line(pts, width)

    def box(self, x0, y0, x1, y1, r: float = 3, fill=None, line=True, width: float = 2.6):
        self.d.rounded_rectangle((*self.at((x0, y0)), *self.at((x1, y1))), r * self.k, fill=fill, outline=self.main if line else None, width=round(width * self.k))

    def circle(self, x, y, r, fill=None, line=True, width: float = 2.6, col=None):
        a, b = self.at((x, y))
        r *= self.k
        self.d.ellipse((a - r, b - r, a + r, b + r), fill=fill, outline=(col or self.main) if line else None, width=max(1, round(width * self.k)))

    def text(self, t, x, y, size, col=None, most: float | None = None):
        z = max(6, round(size * self.k))
        f = cc.font("Oswald", z, "Bold")
        while most and z > 8 and f.getlength(t) > most * self.k:
            z -= 1
            f = cc.font("Oswald", z, "Bold")
        self.d.text(self.at((x, y)), t, font=f, fill=col or self.main, anchor="mm")

    def coin(self, x, y, r, turn: float = 0.0, into: Image.Image | None = None):
        R = r * self.k
        c = Image.new("RGBA", (round(2 * R + 6),) * 2, (0, 0, 0, 0))
        d = ImageDraw.Draw(c)
        d.ellipse((3, 3, 3 + 2 * R, 3 + 2 * R), fill=self.main, outline=self.edge, width=max(1, round(R * 0.08)))
        d.ellipse((3 + R * 0.2, 3 + R * 0.2, 3 + R * 1.8, 3 + R * 1.8), fill=self.bright, outline=self.edge, width=max(1, round(R * 0.05)))
        d.text((3 + R, 3 + R), "₹", font=cc.font("Inter", max(6, round(R * 1.15)), "ExtraBold"), fill=self.edge, anchor="mm")
        c = c.rotate(turn, Image.BICUBIC)
        a, b = self.at((x, y))
        a, b = round(a - c.width / 2), round(b - c.height / 2)
        im = into or self.im
        if a > -c.width and b > -c.height:
            im.alpha_composite(c, (max(0, a), max(0, b)), (max(0, -a), max(0, -b)))

    def inside_of(self, pts, draw) -> None:
        """What draw puts on a sheet of its own shows only inside these points."""
        m, sheet, was = Image.new("L", self.im.size, 0), Image.new("RGBA", self.im.size, (0, 0, 0, 0)), (self.im, self.d)
        ImageDraw.Draw(m).polygon([self.at(p) for p in pts], fill=255)
        self.im, self.d = sheet, ImageDraw.Draw(sheet)
        draw()
        self.im, self.d = was
        clear = Image.new("L", m.size, 0)
        sheet.putalpha(Image.composite(sheet.getchannel("A"), clear, m))
        self.im.alpha_composite(sheet)
        self.d = ImageDraw.Draw(self.im)

    def done(self) -> tuple[Image.Image, int]:
        s = self.s
        return self.im.resize((self.im.width // s, self.im.height // s), Image.LANCZOS), self.pad // s


# ------------------------------------------------------------------ the things

PROFILE = [(28, 118), (27, 99), (17, 83), (8, 65), (6, 44), (14, 22), (32, 8), (54, 4), (74, 11), (86, 27), (88, 41), (87, 47), (96, 62), (97, 66), (89, 69),
           (91, 76), (88, 80), (90, 86), (87, 94), (76, 98), (68, 100), (66, 108), (68, 118)]


def _head_line(p: _Pen, out: bool) -> None:
    pts = _curve(PROFILE, 14)
    gap = [n for n, (x, y) in enumerate(pts) if 44 < y < 66 and x < 20] if out else []
    for part in ([pts[:gap[0]], pts[gap[-1]:]] if gap else [pts]):
        p.line(part)
    p.line([pts[0], pts[-1]])


def _head(p: _Pen, a: float, change: str, _) -> None:
    pts, r = _curve(PROFILE, 14), random.Random(4)
    p.shape(pts, p.inside, line=False)

    def pile():
        y, row = 115.0, 0
        while y > 118 - 108 * a:
            for j in range(-1, 10):
                p.coin(j * 12.4 + (row % 2) * 6.2 + r.uniform(-1.2, 1.2), y + r.uniform(-1.4, 1.4), 6.6, r.uniform(-35, 35))
            y, row = y - 9.6, row + 1
    if a > 0.02:
        p.inside_of(pts, pile)
    _head_line(p, change == "out")
    for x, y, t in ({"out": [(3, 54, -15), (-8, 63, 20), (-15, 77, 50), (-20, 94, 80), (-10, 108, 10)][:3 if a < 0.2 else 5],
                     "in": [(50, -8, -20), (63, -22, 25), (44, -31, 5)]}.get(change, [])):
        p.coin(x, y, 6.6, t)


def _mind(p: _Pen, a: float, change: str, _) -> None:
    pts, r = _curve(PROFILE, 14), random.Random(7)
    p.shape(pts, p.inside, line=False)
    if a > 0.05:
        n = round(8 + 60 * a)
        walk = [(47 + 30 * math.sin(k * 2.4 + r.uniform(-0.6, 0.6)) * r.uniform(0.35, 1), 46 + 30 * math.cos(k * 1.9 + r.uniform(-0.6, 0.6)) * r.uniform(0.35, 1)) for k in range(n)]
        p.inside_of(pts, lambda: p.line(walk, 1.5, smooth=True))
    else:
        p.line([(27, 48), (40, 60), (66, 32)], 3.4)
    _head_line(p, False)


def _coins(p: _Pen, a: float, change: str, _) -> None:
    n, h, e = round(8 * a), 11.5, 15
    for k in range(max(1, n)):
        dx, y = [0, 1.4, -1.4, 1, -1][k % 5] if n else 0, 118 - k * h - h - e
        x0, x1 = 6 + dx, 94 + dx
        if not n:
            p.d.ellipse((*p.at((x0, y + h)), *p.at((x1, y + h + e))), outline=p.soft, width=round(0.9 * p.k))
            break
        p.d.ellipse((*p.at((x0, y + h)), *p.at((x1, y + h + e))), fill=p.main)
        p.d.rectangle((*p.at((x0, y + e / 2)), *p.at((x1, y + h + e / 2))), fill=p.main)
        for j in range(1, 24):
            x, yy = 50 + dx - 44 * math.cos(math.pi * j / 24), y + e / 2 + e / 2 * math.sin(math.pi * j / 24)
            p.d.line((*p.at((x, yy + 1.4)), *p.at((x, yy + h - 1.4))), fill=p.edge, width=max(1, round(0.5 * p.k)))
        p.d.arc((*p.at((x0, y + h)), *p.at((x1, y + h + e))), 0, 180, fill=p.edge, width=round(0.9 * p.k))
        p.d.ellipse((*p.at((x0, y)), *p.at((x1, y + e))), fill=p.bright, outline=p.edge, width=round(0.9 * p.k))
        p.d.ellipse((*p.at((x0 + 11, y + 2.4)), *p.at((x1 - 11, y + e - 2.4))), outline=p.edge, width=max(1, round(0.5 * p.k)))
    for x, y, t in {"out": [(103, 96, 20), (112, 108, 60)], "in": [(50, 118 - n * h - 30, -15), (66, 118 - n * h - 45, 20)]}.get(change, []):
        p.coin(x, y, 8, t)


def _battery(p: _Pen, a: float, *_) -> None:
    p.box(38, 8, 62, 18, 2.5, p.main)
    p.box(20, 17, 80, 118, 8, p.inside, width=3.4)
    n = round(5 * a)
    for k in range(n):
        p.box(27, 97 - k * 18, 73, 111 - k * 18, 2.5, p.main, line=False)
    if not n:
        p.box(27, 105, 73, 111, 2, p.soft, line=False)


def _plant(p: _Pen, a: float, *_) -> None:
    p.box(4, 108, 96, 118, 4, p.soft, line=False)
    if a < 0.08:
        p.circle(50, 102, 6, p.main, line=False)
        return
    top = 104 - 84 * a
    p.line([(50, 110), (49, (110 + top) / 2), (51, top)], 2 + 3.4 * a, smooth=True)
    if a >= 0.75:
        for x, y, r in ((50, 28, 24), (28, 42, 18), (72, 42, 18), (38, 22, 16), (63, 20, 16)):
            p.circle(x, y, r, p.main, line=False)
        for x, y in ((34, 38), (50, 24), (66, 36), (50, 44), (30, 24), (69, 21)):
            p.circle(x, y, 4, p.on, line=False)
        return
    for k in range(1 + round(a * 5)):
        y, side, s = top + 4 + k * 15, 1 if k % 2 else -1, 13 + 12 * a
        if y > 104:
            break
        p.shape([(50, y + 6), (50 + side * s * 0.6, y - 7), (50 + side * s * 1.5, y - 5), (50 + side * s * 0.9, y + 5)], p.main, line=False, smooth=True)


def _clock(p: _Pen, a: float, *_) -> None:
    c, r = (50, 68), 46
    p.circle(*c, r, p.inside, width=3.4)
    x0, y0, x1, y1 = *p.at((c[0] - 38, c[1] - 38)), *p.at((c[0] + 38, c[1] + 38))
    if a > 0.01:
        p.d.pieslice((x0, y0, x1, y1), -90, -90 + 360 * min(1, a), fill=p.main if a >= 0.99 else p.soft)
    for k in range(12):
        t = math.radians(30 * k)
        p.line([(c[0] + 38 * math.sin(t), c[1] - 38 * math.cos(t)), (c[0] + 42 * math.sin(t), c[1] - 42 * math.cos(t))], 1.8)
    t = 2 * math.pi * a
    hand = p.on if a >= 0.99 else p.main
    p.line([c, (c[0] + 33 * math.sin(t), c[1] - 33 * math.cos(t))], 3, hand)
    p.line([c, (c[0], c[1] - 20)], 3.4, hand)


def _calendar(p: _Pen, a: float, *_) -> None:
    p.box(6, 20, 94, 118, 6, p.inside, width=3)
    p.box(6, 20, 94, 40, 5, p.main, line=False)
    for x in (28, 72):
        p.line([(x, 12), (x, 27)], 4)
    n = round(20 * a)
    for k in range(20):
        x, y = 20 + (k % 5) * 15, 51 + (k // 5) * 17.5
        p.box(x - 5.5, y - 5.5, x + 5.5, y + 5.5, 1.5, p.main if k < n else p.soft, line=False)
        if k < n:
            p.line([(x - 3, y), (x - 0.7, y + 2.6), (x + 3.4, y - 2.8)], 1.5, p.on)


def _person(p: _Pen, x: float, foot: float, s: float = 1.0, col=None) -> None:
    col = col or p.main
    p.circle(x, foot - 34 * s, 6 * s, col, line=False)
    p.box(x - 7 * s, foot - 26 * s, x + 7 * s, foot - 8 * s, 5 * s, col, line=False)
    for d in (-3.2, 3.2):
        p.line([(x + d * s, foot - 10 * s), (x + d * s, foot - 1.5 * s)], 4.4 * s, col)


def _steps(p: _Pen, a: float, *_) -> None:
    n, at = 5, min(4, round(4 * a))
    for k in range(n):
        p.box(4 + k * 18.6, 106 - k * 14, 4 + (k + 1) * 18.6, 118, 1, p.main if k <= at else p.soft, line=False)
    _person(p, 13.3 + at * 18.6, 106 - at * 14, 1.15)


def _scale(p: _Pen, a: float, _, more: dict) -> None:
    tilt = (a - 0.5) * 34
    p.line([(50, 22), (50, 112)], 4)
    p.line([(32, 116), (68, 116)], 5)
    p.line([(12, 34 - tilt), (88, 34 + tilt)], 3.6)
    p.circle(50, 30, 5, p.main, line=False)
    for x, y, t in ((12, 34 - tilt, more.get("left")), (88, 34 + tilt, more.get("right"))):
        p.line([(x, y), (x - 13, y + 32)], 1.4)
        p.line([(x, y), (x + 13, y + 32)], 1.4)
        p.d.chord((*p.at((x - 18, y + 18)), *p.at((x + 18, y + 46))), 0, 180, fill=p.main)
        if t:
            p.text(str(t).upper()[:12], x, y + 55, 11, most=40)


def _door(p: _Pen, a: float, *_) -> None:
    p.box(20, 6, 80, 118, 1, p.main if a > 0.05 else p.inside, width=3.4)
    if a > 0.05:
        p.d.polygon([p.at(q) for q in ((26, 118), (74, 118), (92, 126), (8, 126))], fill=(*p.main, 90))
    x = 77 - 54 * (1 - 0.8 * a)
    lean = 9 * a
    p.shape([(77, 9), (x, 9 + lean), (x, 118 + lean * 0.4), (77, 117)], p.inside, width=2.6)
    p.circle(x + 7 * (1 - 0.6 * a), 66 + lean, 2.8, p.main, line=False)


def _heart(p: _Pen, a: float, change: str, _) -> None:
    pts = [(50 + 2.75 * 16 * math.sin(t) ** 3, 60 - 2.75 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))) for t in (2 * math.pi * k / 120 for k in range(121))]
    p.shape(pts, p.inside, line=False)
    p.inside_of(pts, lambda: p.d.rectangle((*p.at((0, 108 - 86 * a)), *p.at((100, 118))), fill=p.main))
    p.line(pts, 3.2)
    if change == "out":
        p.line([(50, 32), (42, 48), (56, 60), (44, 76), (52, 104)], 3.4, p.on if a > 0.5 else p.main)


def _chain(p: _Pen, a: float, *_) -> None:
    gap = 15 * (1 - a)
    for k, y in enumerate((14, 39, 64, 89)):
        dy, dx = (-gap / 2 if k < 2 else gap / 2), (0 if a > 0.7 else (-5, -2, 5, 2)[k] * (1 - a))
        if k % 2:
            p.box(46 + dx, y + dy - 6, 54 + dx, y + dy + 26, 4, p.main, line=False)
        else:
            p.box(33 + dx, y + dy - 6, 67 + dx, y + dy + 26, 15, width=5)
    if a < 0.4:
        for q in ([(28, 58), (18, 52)], [(27, 66), (15, 67)], [(72, 58), (82, 52)], [(73, 66), (85, 67)]):
            p.line(q, 2.6)


def _glass(p: _Pen, a: float, change: str, _) -> None:
    pts = [(16, 14), (84, 14), (74, 118), (26, 118)]
    p.shape(pts, p.inside, line=False)
    p.inside_of(pts, lambda: p.d.rectangle((*p.at((0, 116 - 92 * a)), *p.at((100, 118))), fill=p.main))
    p.line([(16, 14), (26, 117), (74, 117), (84, 14)], 3.4)
    for x, y in {"in": [(50, 2), (50, -14)], "out": [(92, 34), (99, 52), (102, 72)]}.get(change, []):
        p.shape([(x, y - 7), (x + 4, y + 1), (x, y + 5), (x - 4, y + 1)], p.main, line=False, smooth=True)


def _wall(p: _Pen, a: float, *_) -> None:
    for row in range(round(8 * a) or 1):
        y, x, odd = 118 - row * 14, 2.0, row % 2
        while x < 98:
            w = 15 if odd and x < 3 else 31
            w = 98 - x if 98 - x - w < 8 else w              # the last brick reaches the edge: no sliver after it
            p.box(x, y - 12.4, x + w - 1.6, y, 1.2, p.main if a > 0.02 else p.soft, line=False)
            x += w


def _phone(p: _Pen, a: float, *_) -> None:
    p.box(20, 4, 80, 118, 9, p.inside, width=3.6)
    p.line([(43, 11), (57, 11)], 2)
    for k in range(round(5 * a)):
        y = 20 + k * 18
        p.box(26, y, 74, y + 14, 3, p.main, line=False)
        p.circle(33, y + 7, 3.4, p.on, line=False)
        p.line([(41, y + 5), (67, y + 5)], 1.8, p.on)
        p.line([(41, y + 9.4), (57, y + 9.4)], 1.8, p.on)
    if a > 0.15:
        p.circle(82, 8, 12, p.main, line=False)
        p.text(str(max(1, round(99 * a))), 82, 8, 12, p.on)


def _flame(p: _Pen, a: float, *_) -> None:
    s = 0.3 + 0.7 * a
    big = [(50, 6), (62, 30), (80, 52), (86, 80), (72, 108), (50, 117), (28, 108), (14, 82), (22, 58), (34, 62), (38, 34)]
    p.shape([(50 + (x - 50) * s, 118 + (y - 118) * s) for x, y in big], p.main, line=False, smooth=True)
    p.shape([(50 + (x - 50) * s * 0.5, 116 + (y - 118) * s * 0.52) for x, y in big], p.on, line=False, smooth=True)


def _two(p: _Pen, a: float, *_) -> None:
    d = 15 + 27 * (1 - a)
    _person(p, 50 - d, 116, 1.9)
    _person(p, 50 + d, 116, 1.9, p.main if a > 0.5 else p.soft)
    if a > 0.85:
        p.shape([(50 + 0.62 * x, 18 + 0.62 * y) for x, y in ((0, 14), (-13, 1), (-9, -9), (0, -4), (9, -9), (13, 1))], p.main, line=False, smooth=True)


CLOUD = [(20, 38, 19, 17), (37, 21, 20, 19), (62, 19, 22, 18), (81, 36, 18, 18), (67, 46, 22, 16), (41, 47, 23, 16), (50, 33, 32, 22)]      # on a sheet 100 wide and 64 high


def _cloud(p: _Pen, x: float, y: float, w: float, a: float, more: dict, line: float = 2.6) -> None:
    """A cloud this wide, with what somebody has in mind in it."""
    k, full = w / 100, a >= 0.6
    for grow, col in ((line / 2, p.main), (-line / 2, p.main if full else p.inside)):
        for cx, cy, rx, ry in CLOUD:
            p.d.ellipse((*p.at((x + cx * k - rx * k - grow, y + cy * k - ry * k - grow)), *p.at((x + cx * k + rx * k + grow, y + cy * k + ry * k + grow))), fill=col)
    was = p.main, p.soft
    if full:
        p.main, p.soft = p.on, p.inside if p.on == BLACK else DARK
    if more.get("shapes"):
        def half(s: dict) -> tuple[float, float]:
            size = float(s.get("size") or 14)
            return (float(s.get("r") or 5),) * 2 if s.get("kind") == "circle" else (size * 0.27 * len(str(s.get("text") or "")), size * 0.5) if s.get("kind") == "text" else (0, 0)
        box = [(float(q[0]) + i * half(s)[0], float(q[1]) + i * half(s)[1]) for s in more["shapes"] for q in s.get("points") or [] for i in (-1, 1)] or [(0, 0), (100, 60)]
        (l, t), (r, b) = (min(q[0] for q in box), min(q[1] for q in box)), (max(q[0] for q in box), max(q[1] for q in box))
        z = k * min(66 / max(r - l, 1), 1 / max(math.hypot((r - l) / 80, (b - t) / 44), 0.01), 1.2)              # as big as the cloud has room for: its corners are round
        _drawing(p, a, "", {"clear": True, "shapes": [{**s, "points": [[x + 50 * k + (float(q[0]) - (l + r) / 2) * z, y + 33 * k + (float(q[1]) - (t + b) / 2) * z] for q in s.get("points") or []], "r": float(s.get("r") or 5) * z, "size": float(s.get("size") or 14) * z,
                                        "width": max(1.2, float(s.get("width") or 3) * z)} for s in more["shapes"]]})
    elif more.get("text"):
        t = str(more["text"])[:7]
        p.text(t, x + 50 * k, y + 33 * k, (44 if len(t) < 2 else 30) * k, most=66 * k)
    p.main, p.soft = was


def _thought(p: _Pen, a: float, _, more: dict) -> None:
    """Where nobody is on the slide: a head from the side, small, and the cloud above it."""
    pts = [(2 + x * 0.46, 64 + y * 0.46) for x, y in _curve(PROFILE, 14)]
    p.shape(pts, p.main, line=False)
    for x, y, r in ((46, 67, 2.4), (51, 61.5, 3.6)):
        p.circle(x, y, r, p.main, line=False)
    _cloud(p, 8, 1, 90, a, more)


def _drawing(p: _Pen, a: float, _, more: dict) -> None:
    if not more.get("clear"):                            # first what is inside every closed outline: a microphone behind it would show through
        for x in (more.get("shapes") or [])[:24]:
            pts = [(float(q[0]), float(q[1])) for q in x.get("points") or []][:60]
            if x.get("kind") == "circle" and pts:
                p.circle(*pts[0], float(x.get("r") or 5), p.inside, line=False)
            elif len(pts) > 2 and (x.get("kind") == "shape" or x.get("kind") == "line" and math.dist(pts[0], pts[-1]) < 1):
                p.shape(pts, p.inside, line=False, smooth=bool(x.get("round")))
    for x in (more.get("shapes") or [])[:24]:
        pts = [(float(q[0]), float(q[1])) for q in x.get("points") or []][:60]
        fill = {"main": p.main, "soft": p.soft}.get(x.get("fill"))
        wd, on = float(x.get("width") or 3), bool(x.get("round"))
        if x.get("kind") == "circle" and pts:
            p.circle(*pts[0], float(x.get("r") or 5), fill, line=not fill, width=wd)
        elif x.get("kind") == "text" and pts:
            p.text(str(x.get("text") or "")[:14], *pts[0], float(x.get("size") or 14), most=96)
        elif x.get("kind") == "shape" and len(pts) > 2:
            p.shape(pts, fill, line=not fill, width=wd, smooth=on)
        elif len(pts) > 1:
            p.line(pts, wd, smooth=on)


DRAW = {"head": _head, "mind": _mind, "coins": _coins, "battery": _battery, "plant": _plant, "clock": _clock, "calendar": _calendar, "steps": _steps, "scale": _scale,
        "door": _door, "heart": _heart, "chain": _chain, "glass": _glass, "wall": _wall, "phone": _phone, "flame": _flame, "two people": _two, "thought": _thought, "drawing": _drawing}


def drawable(piece: dict) -> str | None:
    """What is wrong with this piece, in words for Claude, or None."""
    if piece.get("thing") not in DRAW:
        return f"\"{piece.get('thing')}\" isn't one of the things: {', '.join(DRAW)}."
    if piece["thing"] == "drawing" and not piece.get("shapes"):
        return "a \"drawing\" needs its shapes."
    if piece["thing"] == "thought" and not piece.get("shapes") and not 0 < len(str(piece.get("text") or "").strip()) <= 7:
        return "a \"thought\" needs shapes, or a text of at most 7 letters, to stand in the cloud."
    try:
        DRAW[piece["thing"]](_Pen(60), float(piece.get("amount") or 0), str(piece.get("change") or ""), piece)
    except Exception:  # noqa: BLE001 - a point that isn't one, a word where a number belongs
        return f"the \"{piece['thing']}\" can't be drawn: check its numbers."
    return None


# ------------------------------------------------------------------ the strip

class _Strip:
    def __init__(self, slides: list[dict], names: dict, brand: str):
        self.slides, self.n, self.names, self.brand = slides, len(slides), names, brand
        self.heads: dict[int, dict] = {}                      # slide: {who: (x, y, tall)}, so that a thought can rise from a head
        self.im = Image.new("RGB", (W * (self.n + 1), H), BLACK)
        self._glow(self.n)
        for i, s in enumerate(slides):
            if s.get("key"):
                ImageDraw.Draw(self.im).rectangle((i * W, 0, (i + 1) * W - 1, H), fill=YELLOW)
            else:
                self._glow(i)
        self.d = ImageDraw.Draw(self.im)

    def _glow(self, i: int) -> None:
        g = Image.new("L", (W // 8, H // 8), 0)
        ImageDraw.Draw(g).ellipse((16, -2, 124, 106), fill=150)
        g = g.filter(ImageFilter.GaussianBlur(27)).resize((W, H), Image.BICUBIC)
        self.im.paste(Image.new("RGB", (W, H), (74, 60, 34)), (i * W, 0), g)

    # -------------------------------------------------- people

    def person(self, i: int, still: dict, cx: float, cy: float, tall: float, cut: int) -> None:
        """Somebody cut out of a still, their face this tall with its middle here, faded into the black before the main text."""
        import numpy as np  # noqa: PLC0415
        im = Image.open(still["cut"]).convert("RGBA")
        fx, fy, fw, fh = still["face"]
        k = min(tall / (fh * im.height), 2.2)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        x, y = round(cx - (fx + fw / 2) * im.width), round(cy - (fy + fh / 2) * im.height)
        a = np.asarray(im.getchannel("A")).astype(float)
        h, w = a.shape
        if y > 0 and a[: max(1, h // 200), round(fx * w): round((fx + fw) * w)].max() > 128:      # the camera cut the hair off: faded, not a straight edge
            a *= np.clip(np.arange(h) / 60, 0, 1)[:, None]
        cut = min(cut, y + h)
        a *= np.clip((cut - (np.arange(h) + y)) / 130, 0, 1)[:, None] ** 1.2
        if x + w < W:
            a *= np.clip((w - np.arange(w)) / 90, 0, 1)[None]
        if x > 0:
            a *= np.clip(np.arange(w) / 90, 0, 1)[None]
        im.putalpha(Image.fromarray(a.astype("uint8")))
        x0, y0 = max(0, -x), max(0, -y)
        im = im.crop((x0, y0, min(w, W - x), min(h, H - y)))
        self.im.paste(im, (i * W + x + x0, y + y0), im)

    def people(self, i: int, s: dict, stills: dict, one: bool) -> str:
        """Puts them in, and says which side is left free."""
        got = {who: stills.get((s.get("stills") or {}).get(who)) for who in ("host", "guest")}
        show = [w for w in ("guest", "host") if got[w] and s.get("show") in (w, "both")]
        if s.get("key") or not show:
            return "all"
        if len(show) == 2:                                    # the one who looks to the right goes left, so they look at each other
            left, right = ("guest", "host") if got["guest"]["turn"] >= got["host"]["turn"] else ("host", "guest")
            self.person(i, got[left], 255, 335, HEAD * 0.96, 640)
            self.person(i, got[right], 800, 335, HEAD * 0.96, 760)
            self.heads[i] = {left: (255, 335, HEAD * 0.96), right: (800, 335, HEAD * 0.96)}
            return "between"
        p = got[show[0]]
        if not one:
            self.person(i, p, 540, 345, HEAD, 740)
            self.heads[i] = {show[0]: (540, 345, HEAD)}
            return "front"
        side = "left" if p["turn"] >= 0 else "right"           # looking at the thing beside them
        self.person(i, p, 330 if side == "left" else 745, 350, HEAD * 1.04, 720)
        self.heads[i] = {show[0]: (330 if side == "left" else 745, 350, HEAD * 1.04)}
        return "right" if side == "left" else "left"

    # -------------------------------------------------- things

    def pieces(self, i: int, s: dict, free: str) -> None:
        ps = (s.get("pieces") or [])[:3]
        if not ps:
            return
        if len(ps) == 1 and ps[0]["thing"] == "thought" and (self.heads.get(i) or s.get("key")):
            return self.thought(i, ps[0], free)
        base, n = (590 if s.get("key") else BASE), len(ps)
        if n == 1:
            w = {"between": 270, "right": 350, "left": 350, "front": 270}.get(free, 400 if s.get("key") else 480)
            mids = [{"right": 830, "left": 255}.get(free, 535)]
        else:
            w = (330 if n == 2 else 255) if free == "all" else (240 if n == 2 else 200)
            mids = ([290, 790] if n == 2 else [195, 540, 885])
        w = min(w, round((base - 95) / RATIO))
        for x, piece in zip(mids, ps):
            pen = _Pen(w, ink=bool(s.get("key")))
            DRAW[piece["thing"]](pen, max(0.0, min(1.0, float(piece.get("amount") or 0))), str(piece.get("change") or ""), piece)
            im, pad = pen.done()
            at, top = round(x - w / 2) - pad, base - round(w * RATIO) - pad
            x0, x1 = max(0, -at), min(im.width, W - at)        # nothing reaches into the next slide
            im = im.crop((x0, 0, x1, im.height))
            self.im.paste(im, (i * W + at + x0, top), im)
            if piece.get("label"):
                self.caps(cc._caps_text(cc.curly(str(piece["label"]))), i * W + x, base + 32, 30 if n < 3 else 26, BLACK if s.get("key") else YELLOW,
                          450 if n == 2 else 320 if n == 3 else 420, "SemiBold", centre=True)

    def thought(self, i: int, piece: dict, free: str) -> None:
        """What somebody has in mind, in a cloud that rises from their own head."""
        if not self.heads.get(i):                              # the slide with nobody on it: a head as large as theirs would be
            pen = _Pen(290, ink=True)
            pen.shape(_curve(PROFILE, 14), pen.main, line=False)
            im, pad = pen.done()
            self.im.paste(im, (i * W + 90 - pad, 290 - pad), im)
            self.heads[i], free = {"guest": (225, 400, 340)}, "right"
        heads, key = self.heads[i], bool(self.slides[i].get("key"))
        who = piece.get("who") if piece.get("who") in heads else "guest" if "guest" in heads else next(iter(heads))
        x, y, tall = heads[who]
        way = 1 if free == "right" or free == "between" and x < W / 2 else -1             # to which side of the head it goes
        w = {"between": 330, "front": 330}.get(free, 540 if key else 500)
        left = {"between": (W - w) / 2 + 14 * way, "front": W - w - 40}.get(free, (475 if key else 535) if way > 0 else W - 535 - w)
        top = 108 if free == "between" else 120
        pen = _Pen(w, ink=key)
        _cloud(pen, 0, 0, 100, max(0.0, min(1.0, float(piece.get("amount") or 0))), piece, 2.6 if w > 400 else 3.2)
        near, low = (0.2, 0.62) if free == "between" else (0.13, 0.55)
        start, end = (x + way * tall * 0.47, y + (0.08 if free == "between" else -0.12) * tall), (left + w * (near if way > 0 else 1 - near), top + w * low)
        for t, r in ((0.05, 7), (0.45, 11), (0.95, 16)) if free == "between" else ((0.12, 9), (0.5, 15), (0.95, 22)):
            pen.circle((start[0] + (end[0] - start[0]) * t - left) * 100 / w, (start[1] + (end[1] - start[1]) * t - top + 14 * t) * 100 / w, r * 100 / w, pen.main if r < 16 or float(piece.get("amount") or 0) >= 0.6 else pen.inside, width=2.2)
        im, pad = pen.done()
        at, up = round(left) - pad, round(top) - pad
        x0, y0, x1 = max(0, -at), max(0, -up), min(im.width, W - at)
        im = im.crop((x0, y0, x1, im.height))
        self.im.paste(im, (i * W + at + x0, up + y0), im)
        if piece.get("label"):
            self.caps(cc._caps_text(cc.curly(str(piece["label"]))), i * W + left + w / 2, top + w * 0.64 + 34, 30 if w > 400 else 26, BLACK if key else YELLOW, w * 0.8, "SemiBold", centre=True)

    # -------------------------------------------------- words

    @staticmethod
    def _set(t: str, cap: float, most: float, weight: str):
        z = 10
        while cc._cap(cc.font("Oswald", z + 1, weight)) <= cap:
            z += 1
        while z > 12 and cc.font("Oswald", z, weight).getlength(t) > most:
            z -= 1
        return cc.font("Oswald", z, weight)

    def caps(self, t, x, y, cap, col, most, weight="Bold", centre=False, box=None) -> int:
        f = self._set(t, cap, most, weight)
        c, wd = cc._cap(f), f.getlength(t)
        x = x - wd / 2 if centre else x
        if box:
            self.d.rectangle((x - c * 0.34, y - c * 0.28, x + wd + c * 0.34, y + c * 1.28), fill=box)
        self.d.text((x, y + c), t, font=f, fill=col, anchor="ls", stroke_width=1 if weight == "Bold" else 0, stroke_fill=col)
        return c

    def small(self, t, x, y, size, col, weight="Medium") -> None:
        self.d.text((x, y), t, font=cc.font("Inter", size, weight), fill=col, anchor="ls")

    @staticmethod
    def wrap(t: str, size: int, weight: str, most: float) -> list[str]:
        f, out = cc.font("Inter", size, weight), [""]
        t = re.sub(r"\b(Dr|Mr|Mrs|Ms|Prof|Rs)\.? (?=\S)", lambda m: m[0][:-1] + "\0", t)      # "Dr." never ends a line
        for w in t.split():
            if out[-1] and f.getlength(f"{out[-1]} {w}") > most:
                out.append(w)
            else:
                out[-1] = f"{out[-1]} {w}".strip()
        if len(out) == 2:                                    # break where the sentence does, else into even lines
            w = t.split()
            fits = [k for k in range(1, len(w)) if max(f.getlength(" ".join(w[:k])), f.getlength(" ".join(w[k:]))) <= most]
            k = min(fits, key=lambda k: (w[k - 1][-1] not in ".?!", abs(f.getlength(" ".join(w[:k])) - f.getlength(" ".join(w[k:])))), default=0)
            out = [" ".join(w[:k]), " ".join(w[k:])] if k else out
        return [x.replace("\0", " ") for x in out]

    def even(self, t: str, size: int, weight: str, wide: float, most: int = 2) -> list[str]:
        """Wrapped, without one word alone at the end, where that needs no extra line (with fewer than `most` lines it stays as it falls)."""
        best = self.wrap(t, size, weight, wide)
        for k in range(1, 15):
            if len(best) < most or " " in best[-1]:
                return best
            other = self.wrap(t, size, weight, wide * (1 - k / 25))
            if len(other) > len(best):
                break
            best = other
        return best

    def words(self, i: int, s: dict) -> None:
        key, first, last = bool(s.get("key")), i == 0, i == self.n - 1
        lines = [(cc._caps_text(cc.curly(str(x["text"]))), BLACK if key else YELLOW if x.get("yellow") else WHITE) for x in s["lines"] if str(x.get("text") or "").strip()][:4]
        q = s.get("quote") if (s.get("quote") or {}).get("words") else None
        gives = self.even(cc.curly(str(s["story"])), 40, "SemiBold", W - 2 * LEFT - 30) if s.get("story") else []
        if "story" in s:                                  # carousels made before 2026-12-31 have none and keep their quotes
            q = None
        said = self.wrap("“" + cc.curly(q["words"]).strip("“”\"") + "”", 38, "SemiBold", W - 2 * LEFT - 30) if q else []
        means = self.wrap("“" + cc.curly(q["english"]).strip("“”\"") + "”", 32, "Medium", W - 2 * LEFT - 90) if q and q.get("english") else []
        tag = first or last
        below = (len(said) * 50 + len(means) * 44 + 56 if q else 0) + (len(gives) * 54 + 36 if gives else 0) + (62 if tag else 0) + (54 if last else 0)
        top, floor = (690 if key and s.get("pieces") else 330 if key or not (s.get("pieces") or s.get("show") in ("host", "guest", "both")) else TOP), H - 52
        number, left = str(s.get("lead") or "").strip(), LEFT
        if number.isdigit():                                  # an item of a list: its number in a box beside the words, to count along
            x, box, left = i * W + LEFT, (BLACK, YELLOW) if key else (YELLOW, BLACK), LEFT + 128
            self.d.rounded_rectangle((x, top, x + 100, top + 116), 16, fill=box[0])
            self.d.text((x + 50, top + 58), number, font=cc.font("Inter", 74, "Bold"), fill=box[1], anchor="mm")
        elif s.get("lead"):
            self.small(cc.curly(s["lead"]), i * W + LEFT, top + 38, 44, BLACK if key else WHITE, "SemiBold")
            top += 78
        room, cap = floor - top - below - 34, 132 if key else 104
        while cap > 40 and sum(min(cap, cc._cap(self._set(t, cap, W - LEFT - left, "Bold"))) + 0.33 * cap for t, _ in lines) > room:
            cap -= 2
        y = top
        for t, col in lines:
            y += self.caps(t, i * W + left, y, cap, col, W - LEFT - left) + 0.33 * cap
        y = max(y, top + 134) if number.isdigit() else y
        y += 14
        if q:
            ink, grey, x = (BLACK, (60, 48, 12), i * W + LEFT) if key else (WHITE, GREY, i * W + LEFT)
            tall = len(said) * 50 + len(means) * 44 + 40
            self.d.rectangle((x, y, x + 7, y + tall), fill=ink if key else YELLOW)
            for k, t in enumerate(said):
                self.small(t, x + 28, y + 36 + k * 50, 38, ink, "SemiBold")
            for k, t in enumerate(means):
                self.small(t, x + 28, y + 36 + len(said) * 50 + k * 44 - 3, 32, grey)
            self.small(self.names.get(q.get("who")) or "", x + 28, y + tall - 6, 27, grey)
            y += tall + 20
        if gives:                                             # what happened or was said, where the quote used to stand
            self.d.rectangle((i * W + LEFT, y + 4, i * W + LEFT + 7, y + len(gives) * 54), fill=BLACK if key else YELLOW)
            for k, t in enumerate(gives):
                self.small(t, i * W + LEFT + 28, y + 41 + k * 54, 40, BLACK if key else WHITE, "SemiBold")
            y += len(gives) * 54 + 36
        if tag:
            guest = self.names.get("guest") or ""
            c = 31
            t = f"{self.names.get('host', '')}  FT. {guest}".upper() if guest else self.names.get("host", "").upper()
            self.caps(t, i * W + LEFT + 11, y + 14, c, BLACK, W - 2 * LEFT - 90, "SemiBold", box=YELLOW if not key else WHITE)
            if last and self.brand:
                self.small(self.brand, i * W + LEFT, y + 108, 32, (190, 186, 176))

    # -------------------------------------------------- the frame

    def frame(self) -> None:
        for i, s in enumerate(self.slides):
            key = bool(s.get("key"))
            col = BLACK if key else YELLOW
            self.d.rectangle((i * W, 0, (i + 1) * W, FRAME), fill=col)
            self.d.rectangle((i * W, H - FRAME, (i + 1) * W, H), fill=col)
            logo = cc.hm_plate(74)
            self.im.paste(logo, (i * W + (W - logo.width) // 2, FRAME), logo)
            self.d.text(((i + 1) * W - 60, H - 46), str(i + 1), font=cc.font("Oswald", 34, "SemiBold"), fill=BLACK if key else (190, 186, 176), anchor="rs")
        self.d.rectangle((0, 0, FRAME, H), fill=YELLOW)
        x, end = self.n * W, (self.n + 1) * W
        for box in ((x, 0, end, FRAME), (x, H - FRAME, end, H), (end - FRAME, 0, end, H)):
            self.d.rectangle(box, fill=YELLOW)

    def ending(self) -> None:
        """Only the logo, and under it where to find the show: each app's sign with the username below it."""
        x = self.n * W
        logo = cc.hm_circle(470)
        self.im.paste(logo, (x + (W - logo.width) // 2, 250), logo)
        for (app, name), mid in zip(OURS, (W * 0.27, W * 0.73)):
            sign = _sign(app, 132)
            self.im.paste(sign, (round(x + mid - sign.width / 2), 890), sign)
            self.d.text((x + mid, 1098), name, font=cc.font("Inter", 46, "SemiBold"), fill=WHITE, anchor="ms")


def _sign(app: str, h: int) -> Image.Image:
    """The sign people know the app by, this tall, in the show's yellow."""
    k, wide = 4, h if app == "instagram" else round(h * 1.42)
    im = Image.new("RGBA", (wide * k, h * k), (0, 0, 0, 0))
    d, w, t = ImageDraw.Draw(im), wide * k, h * k
    if app == "instagram":
        line = round(t * 0.085)
        d.rounded_rectangle((0, 0, w - 1, t - 1), round(t * 0.28), outline=YELLOW, width=line)
        d.ellipse((t * 0.26, t * 0.26, t * 0.74, t * 0.74), outline=YELLOW, width=line)
        d.ellipse((t * 0.71, t * 0.17, t * 0.83, t * 0.29), fill=YELLOW)
    else:
        d.rounded_rectangle((0, 0, w - 1, t - 1), round(t * 0.25), fill=YELLOW)
        d.polygon([(w * 0.4, t * 0.28), (w * 0.4, t * 0.72), (w * 0.67, t * 0.5)], fill=BLACK)
    return im.resize((wide, h), Image.LANCZOS)


def draw(slides: list[dict], stills: dict, names: dict, out: Path, brand: str = "") -> list[Path]:
    """Every slide as a PNG of 1080 by 1350, the one with the logo after them, and overview.jpg with all of them. stills: {id: {"cut": file, "face": [x, y, w, h], "turn"}}."""
    strip = _Strip(slides, names, brand)
    for i, s in enumerate(slides):
        free = strip.people(i, s, stills, len(s.get("pieces") or []) == 1)
        strip.pieces(i, s, free)
        strip.words(i, s)
    strip.frame()
    strip.ending()
    return files(strip, out)


def files(strip: _Strip, out: Path) -> list[Path]:
    """The finished strip cut into its slides, and all of them small in overview.jpg."""
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for i in range(strip.n + 1):
        made.append(out / f"slide_{i + 1}.png")
        strip.im.crop((i * W, 0, (i + 1) * W, H)).save(made[-1])
    cols = min(4, len(made))
    sheet = Image.new("RGB", (cols * 560, math.ceil(len(made) / cols) * 700), (60, 60, 60))
    for i, f in enumerate(made):
        with Image.open(f) as im:
            sheet.paste(im.resize((540, 675), Image.LANCZOS), (i % cols * 560 + 10, i // cols * 700 + 12))
    sheet.save(out / "overview.jpg", quality=90)
    return made
