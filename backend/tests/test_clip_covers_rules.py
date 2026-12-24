"""The thumbnail rules of 2026-12-24, after the podcast team head's voice note, a day of research and four samples Shashank approved
("great, before we make it live..."):

- the HM logo is their own file, "this is our branding, it should remain like this only";
- the yellow frame ran across people's ears: it stands at the very edge now;
- "it should be a rule of thumb that the guest and Himeesh SHOULD be looking in the same direction, if the frames allow, it should look
  like they are looking at each other";
- a sample came out with a face far too big, because no face was found in its photo and the place was guessed ("wth is this
  claude?"): never a guess, and every finished thumbnail is looked at;
- "there should be two images here right? at the bottom that do visual storytelling".

Same tiny workspace, stand-in transcriber and canned Claude as test_clip_covers.py; nothing goes online."""
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from test_clip_covers import FakeClaude, _clip, _people, _photo, _plan, cc, prepared, ready  # noqa: F401 - cc and ready are fixtures
from test_clip_covers_templates import _drawn, _full, _near, tp  # noqa: F401 - tp is a fixture
from test_clip_covers_youtube import _changed, _pic, _with_pictures

YELLOW = (240, 192, 47)


# ------------------------------------------------------------------ the logo

def _runs(row) -> list[float]:
    """Where a row of the logo changes between ink and nothing."""
    on = np.asarray(row, int) > 127
    return [i + 1 for i in range(len(on) - 1) if on[i] != on[i + 1]]


def test_the_logo_is_the_file_shashank_sent(cc):
    """Measured in his file (1280 x 720), where the mark is 563.4 x 325.7 px at (300, 163.3): the edges of its strokes at three heights.
    The M's V ends a little above the feet of the stems, as in the file."""
    k = 4
    a = np.asarray(cc.hm_mark(325.7 * k).getchannel("A"))
    assert a.shape == (pytest.approx(325.7 * k, abs=2), pytest.approx(563.4 * k, abs=2))
    for y, edges in ((200.5, (368.9, 514.3, 613.0, 769.1)), (320.5, (583.1, 601.9, 661.1, 721.0, 780.1, 802.1)),
                     (460.5, (368.9, 514.3, 583.1, 659.1, 723.0, 802.1))):
        got = _runs(np.pad(a[round((y - 163.3) * k)], 1))[1:-1]
        assert [g / k + 300 for g in got] == pytest.approx(edges, abs=0.6), y
    feet = a[round((487.5 - 163.3) * k), round((669 - 300) * k):round((713 - 300) * k)]
    assert not feet.any() and a[round((484 - 163.3) * k), round((691 - 300) * k)] > 200


def test_the_logo_is_always_black_on_white(cc, tp, ready):
    plate = cc.hm_plate(200)
    a = np.asarray(plate.convert("RGB"), int)
    assert plate.height == 200 and (a[:20] == 255).all() and (a[-20:] == 255).all() and (a[:, :20] == 255).all() and (a[:, -20:] == 255).all()
    assert (a.max(-1) < 20).mean() > 0.12 and (abs(a - a.mean(-1, keepdims=True)) < 2).all()           # nothing but black and white
    c = cc.get(ready)
    o = _with_pictures(cc, c["options"][0])
    for more, box in (({}, (30, 640, 110, 694)), ({"template": "quote", "hook": "Never again.", "accent": "again."}, (60, 330, 160, 620)),
                      ({"template": "full"}, (480, 0, 800, 50))):
        im = _drawn(cc, c, o, **more)
        assert _near(im, (255, 255, 255), box, 6) > 700 and _near(im, (0, 0, 0), box, 12) > 150, more


# ------------------------------------------------------------------ the frame and the name

def test_the_frame_stands_at_the_very_edge(cc):
    """It used to run a little inside the picture, across the ear of whoever stands there."""
    from app import clip_covers_youtube as yt
    for s in (1.0, 3.0):
        im = Image.new("RGB", (round(1280 * s), round(720 * s)), (90, 60, 50))
        yt._frame(im, s)
        a = np.asarray(im)
        e = round(yt.FRAME * s)
        inside = a[e:-e, e:-e]
        assert 6 <= yt.FRAME <= 10 and (inside == (90, 60, 50)).all()
        a = a.copy()
        a[e:-e, e:-e] = YELLOW
        assert (a == YELLOW).all()


def test_the_full_picture_names_the_guest(cc, tp, ready):
    """In the test with a viewer who knew nothing, the thumbnail with the guest's name on it was understood best."""
    c = cc.get(ready)
    o = _full(cc, c["options"][0])
    with_name, without = _drawn(cc, c, o), cc.render({**c, "guest": cc.UNKNOWN + "clip 7"}, o, 1.0, fmt="youtube")
    tab = (400, 0, 880, 46)
    assert _near(with_name, YELLOW, tab) > 6000 and not _near(without, YELLOW, tab)                     # no name: only the logo
    for im in (with_name, without):                                                                     # in the middle either way
        a = np.asarray(im.crop((0, 2, 1280, 8)).convert("RGB"), int)
        on = np.where(((abs(a - YELLOW) < 12).all(-1) | (a.min(-1) > 250)).all(0))[0]
        assert abs((on.min() + on.max()) / 2 - 640) <= 2
    long = cc.render({**c, "guest": "Sidharth Rajesh Venkataraghavan"}, o, 1.0, fmt="youtube")
    a = np.asarray(long.crop((0, 2, 1280, 8)).convert("RGB"), int)
    on = np.where((abs(a - YELLOW) < 12).all(-1).all(0))[0]
    assert on.max() - on.min() < 420                                                                    # a long name never reaches a face


# ------------------------------------------------------------------ letters

def test_the_two_halves_of_a_closing_quote_mark_never_touch(cc, tp, ready):
    """Drawn a little heavier, Oswald's closing mark grew into one blot."""
    import cv2
    c = cc.get(ready)
    base = {**c["options"][0], "guest_photo": "", "host_photo": ""}

    def pieces(im, box, colour) -> int:
        a = np.asarray(im.crop(box).convert("RGB"), int)
        ink = ((a - np.asarray(colour)) ** 2).sum(-1) < 60 ** 2
        n, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
        return sum(stats[i, cv2.CC_STAT_AREA] > 60 for i in range(1, n))
    quote = cc.render(c, {**base, "template": "quote", "hook": "”", "accent": "”"}, 3.0, fmt="youtube")
    assert pieces(quote, (180, 300, 1800, 1150), YELLOW) == 2                                            # above the bar beside the name
    prints = cc.render(c, {**base, "template": "prints", "hook": "Go ”", "accent": "Go", "box": "main", "left": None, "right": None}, 3.0, fmt="youtube")
    without = cc.render(c, {**base, "template": "prints", "hook": "Go .", "accent": "Go", "box": "main", "left": None, "right": None}, 3.0, fmt="youtube")
    words = (1000, 60, 2900, 1000)
    assert pieces(prints, words, (250, 249, 246)) == pieces(without, words, (250, 249, 246)) + 1


# ------------------------------------------------------------------ the thing in the picture

def _with_thing(cc, name: str, at: tuple, size=(1600, 900)) -> dict:
    """A dark picture with one bright thing in it: at is the thing's box, as shares of the picture."""
    f = cc.root() / "work" / "t" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, (30, 26, 24))
    x, y, w, h = (at[0] * size[0], at[1] * size[1], at[2] * size[0], at[3] * size[1])
    ImageDraw.Draw(im).rectangle((x, y, x + w, y + h), fill=(235, 180, 60))
    im.save(f)
    return {"file": cc._rel(f), "credit": {}, "source": "own"}


@pytest.mark.parametrize("at", [(0.04, 0.55, 0.30, 0.40), (0.40, 0.05, 0.20, 0.30), (0.62, 0.30, 0.36, 0.66), (0.10, 0.10, 0.80, 0.80), (0.46, 0.44, 0.08, 0.10)])
def test_the_thing_in_a_full_picture_stands_in_the_gap_between_them(cc, tp, ready, at):
    """The team head's first point: a thumbnail has to show what it is about. Himeesh's head hid most of what the picture showed."""
    c = cc.get(ready)
    o = {**c["options"][0], "template": "full", "guest_photo": "", "host_photo": ""}
    pic = _with_thing(cc, f"thing-{at[0]}.png", at)
    a = np.asarray(tp._backdrop(cc.root() / pic["file"], 1280, 720, 1.0, at)).clip(0, 255)
    ys, xs = np.where((a[..., 0] > 120) & (a[..., 0] > 1.8 * a[..., 2]))
    x0, y0, x1, y1 = tp.GAP
    seen = ((xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)).mean()
    assert seen > 0.9 and abs((xs.min() + xs.max()) / 2 - 640) < 40, (seen, xs.min(), xs.max(), ys.min(), ys.max())
    assert xs.max() - xs.min() > 200 or ys.max() - ys.min() > 200                                       # and it is large
    im, rep = cc.render_checked(c, {**o, "full": {**pic, "at": list(at)}}, 1.0, fmt="youtube")          # the cover's own picture says where
    assert _near(im, (235, 180, 60), (int(x0), int(y0), int(x1), int(y1)), 60) > 15000 and json.dumps(rep)


def test_a_full_picture_that_says_nothing_about_its_thing_is_shown_whole(cc, tp, ready):
    pic = _with_thing(cc, "thing-plain.png", (0.40, 0.2, 0.2, 0.3))
    a = np.asarray(tp._backdrop(cc.root() / pic["file"], 1280, 720, 1.0)).clip(0, 255)
    xs = np.where(a[180, :, 0] > 120)[0]
    assert xs.min() == pytest.approx(512, abs=6) and xs.max() == pytest.approx(768, abs=6)


# ------------------------------------------------------------------ faces: never a guess, looking at each other, and looked at when finished

SKIN, NOSE = (180, 140, 120), (20, 40, 230)


def _head(path, turn=0.35, at=(220, 150, 380, 350), skin=SKIN):
    """A pretend photo with a head and a nose that shows which way it turns (+ is to the right of the picture)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (600, 800), (40, 40, 50))
    d = ImageDraw.Draw(im)
    d.ellipse(at, fill=skin)
    d.rectangle((at[0] - 70, at[3] + 10, at[2] + 70, 800), fill=(30, 60, 90))
    w = at[2] - at[0]
    x, y = (at[0] + at[2]) / 2 + turn * 0.4 * w, at[1] + 0.58 * (at[3] - at[1])
    d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=NOSE)
    im.save(path)
    return path


@pytest.fixture()
def finder(cc, monkeypatch):
    """Finds those pretend heads the way YuNet finds real faces: (its row of numbers, the size of the picture it looked at)."""
    def find(img):
        im = img.convert("RGB")
        im.thumbnail((960, 960))
        a = np.asarray(im, int)
        skin = (abs(a - SKIN).max(-1) < 34)
        if skin.sum() < 400:
            return None
        ys, xs = np.where(skin)
        x0, x1, y0, y1 = np.percentile(xs, 1), np.percentile(xs, 99), np.percentile(ys, 1), np.percentile(ys, 99)
        w, h, cx = x1 - x0, y1 - y0, (x0 + x1) / 2
        nose = np.where((a[..., 2] > 150) & (a[..., 0] < 90))
        nx = float(nose[1].mean()) if len(nose[1]) else cx
        ey, my = y0 + 0.4 * h, y0 + 0.75 * h
        return np.asarray([x0, y0, w, h, cx - 0.2 * w, ey, cx + 0.2 * w, ey, nx, y0 + 0.58 * h, cx - 0.15 * w, my, cx + 0.15 * w, my, 0.95]), im.size
    monkeypatch.setattr(cc, "_find_face", find)
    return find


def _rec(cc, f, person, **more) -> dict:
    r = {"person": person, "file": cc._rel(f), "facing": "straight", "gaze": "off camera left", "expression": "serious", "usable": True, **more}
    cc.measure(r)
    return {**r, **{k: v for k, v in more.items() if k in ("face", "turn")}}


@pytest.fixture()
def two(cc, ready, finder):
    """(clip, cover, state) with a guest who looks to the right and a Himeesh who looks to the left, and some that don't."""
    d = cc.photos_dir()
    st = cc.load()
    st["photos"] = {"g": _rec(cc, _head(d / "Dean Graziosi" / "g.jpg", 0.35), "Dean Graziosi"),
                    "h": _rec(cc, _head(d / "Himeesh" / "h.jpg", -0.35), "Himeesh"),
                    "front": _rec(cc, _head(d / "Dean Graziosi" / "front.jpg", 0.02), "Dean Graziosi"),
                    "guess": _rec(cc, _head(d / "Himeesh" / "guess.jpg", -0.35, (60, 330, 300, 640)), "Himeesh", face=(0.4, 0.15, 0.22, 0.3))}
    c = cc.get(ready)
    return c, {**c["options"][0], "guest_photo": "g", "host_photo": "h", "hook": "World War 3?", "accent": "3?"}, st


def test_a_photo_says_which_way_the_head_turns(cc, two):
    st = two[2]["photos"]
    assert st["g"]["turn"] == pytest.approx(0.35, abs=0.05) and st["h"]["turn"] == pytest.approx(-0.35, abs=0.05) and abs(st["front"]["turn"]) < 0.06
    # what is measured counts more than what Claude saw, and a photo from before this still goes by that
    assert not cc._faces_away({"photos": {"a": {"turn": 0.4, "facing": "picture-left"}}}, "a", toward="right")
    assert cc._faces_away({"photos": {"a": {"turn": -0.4, "facing": "straight"}}}, "a", toward="right")
    assert cc._faces_away({"photos": {"a": {"turn": 0.03, "facing": "picture-left"}}}, "a", toward="right")
    assert cc._faces_away({"photos": {"a": {"facing": "picture-left"}}}, "a", toward="right")


def test_photos_of_someone_looking_at_the_other_come_first(cc):
    """Shashank, about a sample where the guest looked up and away: "they should be looking in the same direction"."""
    base = {"person": "H", "talking": False, "facing": "picture-left", "gaze": "off camera left", "face": [0, 0, 1, 1], "face_px": 500, "head_cut": False}
    st = {"photos": {"camera": {**base, "expression": "serious", "file": "a", "gaze": "camera", "turn": -0.05},
                     "up": {**base, "expression": "serious", "file": "b", "gaze": "up", "turn": -0.3},
                     "other": {**base, "expression": "neutral", "file": "c", "turn": -0.3, "face_px": 200},
                     "best": {**base, "expression": "serious", "file": "d", "turn": 0.3},
                     "smile": {**base, "expression": "smiling", "file": "e", "turn": -0.4}}}
    order = cc.ordered_photos("H", "serious", st, "host")
    assert order[:2] == ["best", "other"] and order[-1] == "smile"                 # the wrong emotion is still the last choice
    assert [cc.looks_over(v) for v in st["photos"].values()] == [False, False, True, True, True]


def test_a_photo_without_a_face_is_never_used(cc, tp, two):
    from app import clip_covers_youtube as yt
    c, o, st = two
    st["photos"]["none"] = {"person": "Himeesh", "file": st["photos"]["h"]["file"], "face": None, "usable": True, "expression": "serious", "facing": "picture-left"}
    assert "none" not in cc.ordered_photos("Himeesh", "serious", st, "host") and cc.ordered_photos("Himeesh", "serious", {"photos": {"none": st["photos"]["none"]}}) == []
    assert yt._person(st, "none", "left") is None
    for template in tp.TEMPLATES:
        x = {**o, "template": template, "host_photo": "none", **({"guest_photo": "none"} if template == "quote" else {})}
        rep = cc.render_checked(c, x, 1.0, st, "youtube")[1]
        assert not rep["faces"]["ok"] and "no face" in rep["faces"]["note"].lower() and rep["faces"]["who"] == ["guest" if template == "quote" else "host"], template


@pytest.mark.parametrize("template", ["prints", "full", "quote"])
def test_every_finished_thumbnail_is_looked_at(cc, tp, two, template):
    c, o, st = two
    im, rep = cc.render_checked(c, {**o, "template": template}, 1.0, st, "youtube")
    assert rep["faces"]["ok"] and rep["faces"]["who"] == [], rep["faces"]
    json.dumps(rep)
    if template == "quote":
        rep = cc.render_checked(c, {**o, "template": template, "guest_photo": "front"}, 1.0, st, "youtube")[1]
        assert not rep["faces"]["ok"] and rep["faces"]["who"] == ["guest"]
        return
    # the sample with the huge face: its place in the photo was a guess
    rep = cc.render_checked(c, {**o, "template": template, "host_photo": "guess"}, 1.0, st, "youtube")[1]
    assert not rep["faces"]["ok"] and rep["faces"]["who"] == ["host"] and "Himeesh" in rep["faces"]["note"], rep["faces"]
    rep = cc.render_checked(c, {**o, "template": template, "guest_photo": "front"}, 1.0, st, "youtube")[1]
    assert not rep["faces"]["ok"] and rep["faces"]["who"] == ["guest"] and "look" in rep["faces"]["note"], rep["faces"]


def test_a_face_the_finder_cannot_see_is_no_alarm(cc, tp, ready):
    """A profile, or the pretend heads of the other tests: nobody can tell, so nothing is said against it."""
    c = cc.get(ready)
    rep = cc.render_checked(c, c["options"][0], 1.0, fmt="youtube")[1]
    assert rep["faces"]["ok"] and rep["faces"]["who"] == []


def test_something_over_a_face_is_seen(cc, two):
    from app import clip_covers_youtube as yt
    c, o, st = two
    im = cc.render(c, o, 1.0, st, "youtube")
    p = yt._place(st, "h", "host")
    ok = yt.looked_at(im, [("host", p, yt.FACE_H, "left")], st, {"host": "h"}, 1.0)
    ImageDraw.Draw(im).rectangle((960, 60, 1280, 470), fill=YELLOW)
    bad = yt.looked_at(im, [("host", p, yt.FACE_H, "left")], st, {"host": "h"}, 1.0)
    assert ok["ok"] and not bad["ok"] and bad["who"] == ["host"]


def test_a_photo_that_fails_the_look_gives_way_to_the_next_best(cc, tp, ready, finder, monkeypatch):
    d = cc.photos_dir()
    with cc._lock:
        st = cc.load()
        st["photos"] = {k: _rec(cc, _head(d / p / f"{k}.jpg", turn, skin=(180 + i, 140, 120)), p, talking=p != "Himeesh") for i, (k, p, turn) in enumerate((
            ("g1", "Dean Graziosi", 0.02), ("g2", "Dean Graziosi", 0.35), ("h1", "Himeesh", -0.35), ("h2", "Himeesh", -0.3)))}
        x = cc._clip(st, ready)
        x["options"] = [{**x["options"][0], "guest_photo": "g1", "host_photo": "h1"}]
        cc.save(st)
    cc.draw_option(ready, 1)
    assert cc.get(ready)["options"][0]["checks"]["youtube"]["faces"]["who"] == ["guest"]
    cc._fit_photos(ready)
    o = cc.get(ready)["options"][0]
    assert (o["guest_photo"], o["host_photo"]) == ("g2", "h1") and o["checks"]["youtube"]["faces"]["ok"]


def test_a_saved_file_has_to_look_like_its_preview(cc, ready, monkeypatch):
    """The sample was right as a draft and wrong in 4K, and nobody had looked at the 4K one."""
    real = cc.render
    out = cc.save_covers(ready, [1])
    assert out["options"][0].get("saved") or cc.is_saved(out, out["options"][0])
    monkeypatch.setattr(cc, "render", lambda c, o, scale=cc.DRAFT, st=None, fmt="instagram":
                        real(c, {**o, "guest_photo": "", "host_photo": ""} if fmt == "youtube" and scale > 2 else o, scale, st, fmt))
    with pytest.raises(cc.CoverProblem, match="preview"):
        cc.save_covers(ready, [2])
