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
from test_clip_covers_youtube import Says, _changed, _online, _pic, _with_pictures, pictured  # noqa: F401 - pictured is a fixture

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
    for more, box in (({}, (1057, 636, 1109, 688)), ({"template": "quote", "hook": "Never again.", "accent": "again."}, (590, 0, 690, 60)),
                      ({"template": "full"}, (1057, 636, 1109, 688))):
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
    tag = (14, 630, 232, 694)                                                                           # under the guest, left of the words
    assert _near(with_name, YELLOW, tag) > 3000 and not _near(without, YELLOW, tag)                     # no name: only the logo
    for im in (with_name, without):
        assert _near(im, (255, 255, 255), (1057, 636, 1109, 688), 6) > 700
    long = cc.render({**c, "guest": "Sidharth Rajesh Venkataraghavan"}, {**o, "hook": "Unbelievable transformations everywhere", "accent": "everywhere"},
                     1.0, fmt="youtube")
    a = np.asarray(long.crop((0, 600, 260, 712)).convert("RGB"), int)
    on = np.where((abs(a - YELLOW) < 12).all(-1).any(0))[0]
    gap = np.setdiff1d(np.arange(on.min(), on.max()), on)
    assert _near(long, YELLOW, tag) > 3000 and (on.max() <= 233 or len(gap))                            # a long name never reaches the words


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
    quote = cc.render(c, {**base, "template": "quote", "hook": ".", "accent": "."}, 3.0, fmt="youtube")
    assert pieces(quote, (36, 300, 1800, 1150), YELLOW) == 5                                             # the dot, and the two halves of each mark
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
    d = ImageDraw.Draw(im)
    d.rectangle((x, y, x + w, y + h), fill=(235, 180, 60))
    for cx, cy in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):                                     # a blue mark in each of its corners
        r = min(w, h) / 6
        d.rectangle((min(max(cx - r, x), x + w - r), min(max(cy - r, y), y + h - r), max(min(cx + r, x + w), x + r), max(min(cy + r, y + h), y + r)), fill=(30, 60, 240))
    im.save(f)
    return {"file": cc._rel(f), "credit": {}, "source": "own"}


@pytest.mark.parametrize("at", [(0.04, 0.55, 0.30, 0.40), (0.40, 0.05, 0.20, 0.30), (0.62, 0.30, 0.36, 0.66), (0.10, 0.10, 0.80, 0.80), (0.46, 0.44, 0.08, 0.10)])
def test_the_thing_in_a_full_picture_stands_in_the_gap_between_them(cc, tp, ready, at):
    """The team head's first point: a thumbnail has to show what it is about. Himeesh's head hid most of what the picture showed."""
    c = cc.get(ready)
    o = {**c["options"][0], "template": "full", "guest_photo": "", "host_photo": ""}
    pic = _with_thing(cc, f"thing-{at[0]}.png", at)
    a = np.asarray(tp._backdrop(cc.root() / pic["file"], 1280, 720, 1.0, at)).clip(0, 255)
    x0, y0, x1, y1 = tp.GAP
    marks = (a[..., 2] > 170) & (a[..., 0] < 90)                                                        # sharp ones: where the picture goes on, it is a blur
    ys, xs = np.where(marks)
    assert xs.min() >= x0 - 2 and xs.max() <= x1 + 2 and ys.min() >= y0 - 2 and ys.max() <= y1 + 2, (xs.min(), xs.max(), ys.min(), ys.max())
    assert abs((xs.min() + xs.max()) / 2 - 640) < 6                                                     # in the middle, all four corners of it
    assert xs.max() - xs.min() > 200 or ys.max() - ys.min() > 200                                       # and it is large
    im, rep = cc.render_checked(c, {**o, "full": {**pic, "at": list(at)}}, 1.0, fmt="youtube")          # the cover's own picture says where
    assert _near(im, (235, 180, 60), (int(x0), int(y0), int(x1), int(y1)), 60) > 15000 and json.dumps(rep)


def test_a_full_picture_that_says_nothing_about_its_thing_is_shown_whole(cc, tp, ready):
    pic = _with_thing(cc, "thing-plain.png", (0.40, 0.2, 0.2, 0.3))
    a = np.asarray(tp._backdrop(cc.root() / pic["file"], 1280, 720, 1.0)).clip(0, 255)
    xs = np.where(a[250, :, 0] > 120)[0]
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


# ------------------------------------------------------------------ headlines: names in quote marks

@pytest.mark.parametrize("hook, n", [("“3 Peg” written in 5 minutes", 5), ("Pizza boy inspired “Aatte Di Chiri”", 4), ("A news story became “3 Peg”", 5),
                                     ('"3 Peg" written in 5 minutes', 5), ("World War 3?", 3), ("Five minutes, billion views", 4)])
def test_a_name_in_quote_marks_counts_as_one_word(cc, hook, n):
    assert len(cc.words(hook)) == n and cc.hook_problem(hook) is None


def test_names_keep_their_own_language_and_everything_else_is_english(cc):
    """The team head: a thumbnail about "Aatte Di Chiri" has to say so. Shashank said yes to names, and to one word more."""
    assert cc.MAX_WORDS == 6 and cc.hook_problem("The story behind “Kya Baat Ay”") is None
    assert "Hinglish" in cc.hook_problem("Zindagi badal gayi kya")
    assert "Devanagari" in cc.hook_problem("“तीन पैग” in 5 minutes")
    assert cc.hook_problem("One two three four five six seven ten").startswith("8 words")
    assert "letters" in cc.hook_problem("Extraordinary circumstances transformed everything")
    assert cc.curly('The "3 Peg" story') == "The “3 Peg” story" and cc.curly("5\"") == "5\""


def test_typed_quote_marks_become_real_ones(cc, ready):
    o = cc.set_words(ready, 1, '"3 Peg" written in 5 minutes', "5 minutes")["options"][0]
    assert (o["hook"], o["accent"]) == ("“3 Peg” written in 5 minutes", "5 minutes")
    assert all(cc._opt(cc.get(ready), 1)["checks"]["youtube"][k]["ok"] for k in ("hierarchy", "contrast", "alignment"))


def test_words_that_belong_together_stay_on_one_line(cc, tp):
    hook, accent = "A news story became “3 Peg”", "“3 Peg”"
    assert [x for x, _ in tp.quote_lines(hook, accent, ["A news story", "became", "“3 Peg”"])] == ["A NEWS STORY", "BECAME", "“3 PEG”"]
    assert tp.quote_lines(hook, accent, ["A news story", "became", "“3 Peg”"])[-1][1] is True
    plain = tp.quote_lines(hook, accent)
    for wrong in (["Another text"], ["A news story became", "“3", "Peg”"], [], None, ["A news story became “3 Peg”"]):          # not these words, or the main one torn or lost
        assert tp.quote_lines(hook, accent, wrong) == plain


# ------------------------------------------------------------------ the plan: what the clip is really about, and three different moments

def _asked(cc, **new) -> tuple:
    c = {**cc.get(cc.load()["clips"][0]["id"])}
    plan = _plan(cc)
    return {**plan, **new}, cc.load(), c


def test_a_plan_says_what_the_clip_is_about_and_shows_three_moments(cc, ready):
    plan, st, c = _asked(cc)
    assert cc.check_plan(plan, st, c) == []
    for bad in ({}, {"is": " "}, "a song"):
        assert any("subject" in x for x in cc.check_plan({**plan, "subject": bad}, st, c))
    twice = [dict(o) for o in plan["options"]]
    twice[1]["moment"] = dict(twice[0]["moment"])
    assert any("moment" in x and "2" in x for x in cc.check_plan({**plan, "options": twice}, st, c))
    late = [dict(o) for o in plan["options"]]
    late[2]["moment"] = {"time": "59:10", "until": "59:20", "what": "x"}
    assert any("Option 3" in x and "moment" in x for x in cc.check_plan({**plan, "options": late}, st, c))
    text = cc.PLAN_PROMPT
    for part in ("subject", "moments", "THREE DIFFERENT moments", "quote marks", "guest_face", "Someone who sees only this thumbnail"):
        assert part in text, part


def test_times_are_read_as_they_stand_in_the_transcript(cc):
    assert [cc.seconds(x) for x in ("1:42", "0:07", "01:02:03", "102", 102.5, "", None, "soon", "-3")] == [102, 7, 3723, 102, 102.5, None, None, None, None]


def test_a_cover_takes_its_faces_from_its_own_moment(cc, ready):
    """The team head: the expressions look random, and someone has to check them by hand."""
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, ready)
        still = {"clip": c["sha"], "guest": "Dean Graziosi"}
        base = {"usable": True, "face": [.3, .2, .3, .3], "face_px": 500, "head_cut": False, "gaze": "off camera left", "talking": True, "turn": 0.4, "facing": "picture-right"}
        st["photos"] = {k: {**base, "person": p, "expression": e, "file": f"{k}.jpg", "still": {**still, "t": t_}, **more} for k, p, e, t_, more in (
            ("early", "Dean Graziosi", "serious", 3.0, {}), ("smile", "Dean Graziosi", "smiling", 14.0, {}), ("there", "Dean Graziosi", "thoughtful", 16.0, {}),
            ("camera", "Dean Graziosi", "smiling", 15.0, {"turn": 0.0}), ("h1", "Himeesh", "serious", 2.0, {"turn": -0.4}), ("h2", "Himeesh", "surprised", 15.5, {"turn": -0.4}))}
        plan = {"mood": "curious", "options": [{}]}
        o = {"layout": "duo", "hook": "My life, my decision", "accent": "decision", "host_photo": "h1", "guest_photo": "early",
             "moment": {"start": 12.0, "end": 18.0, "what": "x"}, "guest_face": "smiling", "host_face": "surprised"}
        got = cc._option_from(o, 1, {"scene": [], "famous": [], "support": []}, plan, c, st)
    assert (got["guest_photo"], got["host_photo"]) == ("smile", "h2") and got["moment"]["start"] == 12.0
    # what the moment doesn't have comes from Claude's choice, and nobody looks at the camera while someone looks over
    got = cc._option_from({**o, "guest_face": "laughing", "moment": {"start": 40.0, "end": 50.0, "what": "x"}}, 1, {"scene": [], "famous": [], "support": []}, plan, c, st)
    assert (got["guest_photo"], got["host_photo"]) == ("early", "h1")


def test_claude_knows_when_each_still_was_taken_and_where_it_looks(cc, ready):
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, ready)
        k = next(k for k, v in st["photos"].items() if v["person"] == "Dean Graziosi")
        st["photos"][k].update(still={"clip": c["sha"], "guest": "Dean Graziosi", "t": 102.4}, turn=0.4, gaze="off camera left")
        cc.save(st)
    tags = cc.photo_tags(None, cc.get(ready))
    assert tags[k]["taken_at"] == "1:42" and tags[k]["looks"] == "at the other person"
    assert all(v["looks"] in ("at the other person", "at the camera, up, down or away") for v in tags.values())


def test_a_photo_that_looks_away_is_sent_back_when_there_are_better_ones(cc, ready):
    plan, st, c = _asked(cc)
    for k, v in st["photos"].items():
        v.update(turn=0.4, gaze="off camera left", face=[.3, .2, .3, .3])
    away = plan["options"][0]["guest_photo"]
    st["photos"].update({f"more{i}": {**st["photos"][away], "file": f"m{i}.jpg"} for i in range(3)})
    assert cc.check_plan(plan, st, c) == []
    st["photos"][away] = {**st["photos"][away], "gaze": "up"}
    assert any(away in x and "other person" in x for x in cc.check_plan(plan, st, c))
    for i in range(3):
        del st["photos"][f"more{i}"]
    st["photos"] = {k: {**v, "gaze": "camera"} for k, v in st["photos"].items()}
    assert not any("other person" in x for x in cc.check_plan(plan, st, c))                                          # "if the frames allow"


# ------------------------------------------------------------------ a stranger looks at the finished thumbnails

@pytest.fixture()
def vw(cc):
    from app import clip_covers_viewer
    return clip_covers_viewer


def _guess(n, about, sure, unclear="") -> dict:
    return {"file": f"thumbnail-{n}.jpg", "about": about, "sure": sure, "unclear": unclear}


def test_a_stranger_sees_only_the_thumbnails(cc, vw, pictured, monkeypatch):
    fake = FakeClaude(cc, [])
    seen = {}

    def ask(folder, text):
        if "ordinary viewer" in text:
            seen.update(files=sorted(p.name for p in folder.iterdir()), sizes={Image.open(p).size for p in folder.iterdir()}, text=text)
        return fake(folder, text)
    monkeypatch.setattr(cc, "_ask", ask)
    work = cc.root() / "work" / pictured
    assert vw.check(pictured, work) == ""
    assert seen["files"] == ["thumbnail-1.jpg", "thumbnail-2.jpg", "thumbnail-3.jpg"] and seen["sizes"] == {(640, 360)}
    c = cc.get(pictured)
    assert not any(o["hook"] in seen["text"] for o in c["options"]) and "Dean" not in seen["text"] and "Putin" not in seen["text"]
    says = {"about": "The threat of a nuclear war", "sure": 4, "unclear": "", "got": True, "feels": ""}
    assert [vw.said_of(o) for o in c["options"]] == [says] * 3 == [o["viewer"] for o in cc.status()["clips"][0]["options"]]
    cc.redraw_all()                                                            # after an update: the same thumbnails, only drawn again
    assert [bool(o["viewer"]) for o in cc.status()["clips"][0]["options"]] == [True] * 3
    cc.set_words(pictured, 1, "Other words", "words")                          # another thumbnail now: nobody has looked at it yet
    assert [bool(o["viewer"]) for o in cc.status()["clips"][0]["options"]] == [False, True, True]
    # the second one has read the clip, and is told what the stranger said
    judge = next(x for x in fake.asked if "A viewer who knows nothing" in x)
    assert "The threat of a nuclear war" in judge and c["options"][0]["hook"] in judge


def test_a_thumbnail_a_stranger_does_not_get_is_made_clearer_once(cc, vw, pictured, monkeypatch, tmp_path):
    _online(monkeypatch, tmp_path)
    fake = FakeClaude(cc, [])
    fake.guesses = [[_guess(1, "The threat of a nuclear war", 5), _guess(2, "A concert", 1, "what do the pictures have to do with it?"), _guess(3, "Politics", 2)],
                    [_guess(2, "Putin and the bomb", 5), _guess(3, "Politics", 1)]]
    fake.verdicts = [[{"n": 1, "got": True}, {"n": 2, "got": False, "hook": "Putin’s last button", "accent": "button",
                                             "left_picture": {"show": "a red button", "articles": ["Button"], "search": ["red button"], "who": "", "from": "x"}},
                      {"n": 3, "got": False, "hook": "A worse one", "accent": "worse"}]]
    monkeypatch.setattr(cc, "_ask", fake)
    before = {o["n"]: o for o in cc.get(pictured)["options"]}
    note = vw.check(pictured, cc.root() / "work" / pictured)
    now = {o["n"]: o for o in cc.get(pictured)["options"]}
    assert now[1]["hook"] == before[1]["hook"] and now[1]["youtube_draft"] == before[1]["youtube_draft"]
    assert (now[2]["hook"], now[2]["accent"], now[2]["viewer"]["sure"], now[2]["viewer"]["got"]) == ("Putin’s last button", "button", 5, True)
    assert now[2]["left"]["file"] != before[2]["left"]["file"] and now[2]["right"] == before[2]["right"]                    # only what was the trouble
    assert now[2]["wanted"]["left"]["show"] == "a red button" and (cc.root() / now[2]["youtube_draft"]).is_file()
    # the third got no clearer: the first version is back, and the editor is told
    assert now[3]["hook"] == before[3]["hook"] and vw.said_of(now[3])["sure"] == 2 and not vw.said_of(now[3])["got"]
    assert "thumbnail 3" in note and "thumbnail 2" not in note
    assert sum("ordinary viewer" in x for x in fake.asked) == 2 and sum("A viewer who knows nothing" in x for x in fake.asked) == 1


def test_a_clearer_headline_keeps_the_names_as_they_were_checked(cc, vw, pictured, monkeypatch, tmp_path):
    """The stranger's step turned the song “Aate Di Chiri” back into “Aate Di Chidi”, which is a film (2026-12-24)."""
    from app import clip_covers_names as names
    _online(monkeypatch, tmp_path)
    st = cc.load()
    cc._clip(st, pictured).setdefault("plan", {})["checked_names"] = ["3 Peg", "Aate Di Chiri"]
    cc.save(st)
    fake = FakeClaude(cc, [])
    fake.guesses = [[_guess(1, "A song", 5), _guess(2, "A concert", 1), _guess(3, "Politics", 5)], [_guess(2, "How a song began", 5)]]
    fake.verdicts = [[{"n": 1, "got": True}, {"n": 3, "got": True},
                      {"n": 2, "got": False, "hook": 'Pizza dough inspired "Aate Di Chidi"', "accent": '"Aate Di Chidi"', "lines": ["Pizza dough inspired", '"Aate Di Chidi"']}]]
    monkeypatch.setattr(cc, "_ask", fake)
    vw.check(pictured, cc.root() / "work" / pictured)
    o = cc.get(pictured)["options"][1]
    assert (o["hook"], o["accent"], o["lines"]) == ("Pizza dough inspired “Aate Di Chiri”", "“Aate Di Chiri”", ["Pizza dough inspired", "“Aate Di Chiri”"])
    assert names.as_checked("“Putin” and “3 peg”", ["3 Peg"]) == "“Putin” and “3 Peg”" and names.as_checked("“Putin”", []) == "“Putin”"
    judge = next(x for x in fake.asked if "A viewer who knows nothing" in x)
    assert "say out loud" in judge and '"lines"' in judge


def test_words_the_editor_typed_stay_whatever_a_stranger_says(cc, vw, pictured, monkeypatch):
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.set_words(pictured, 1, "My own words", "own")
    fake.guesses = [[_guess(1, "?", 1)]]
    fake.verdicts = [[{"n": 1, "got": False, "hook": "Something else", "accent": "else"}]]
    vw.check(pictured, cc.root() / "work" / pictured)
    assert cc.get(pictured)["options"][0]["hook"] == "My own words"
    assert "the editor's own words" in next(x for x in fake.asked if "A viewer who knows nothing" in x)


def test_without_an_answer_the_covers_stay_as_they_are(cc, vw, pictured, monkeypatch):
    def busy(folder, text):
        raise cc.CoverProblem("limit reached")
    monkeypatch.setattr(cc, "_ask", busy)
    before = cc.get(pictured)["options"]
    assert vw.check(pictured, cc.root() / "work" / pictured) == "" and cc.get(pictured)["options"] == before
    for odd in ("[]", "{}", '{"thumbnails": "none"}', '{"thumbnails": [{"file": 3}, "x", {"file": "thumbnail-9.jpg", "about": "x"}]}'):
        monkeypatch.setattr(cc, "_ask", lambda folder, text, odd=odd: odd)
        assert vw.check(pictured, cc.root() / "work" / pictured) == ""


def test_making_covers_ends_with_that_look(cc, monkeypatch, tmp_path):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cid = cc.load()["clips"][0]["id"]
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.scan_photos()
    cc.tag_photos(cc.root() / "work" / "t")
    fake.plans = [_plan(cc)]
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready" and all(o["viewer"]["sure"] == 4 and o["moment"] for o in c["options"]), c["message"]
    assert c["plan"]["subject"]["is"] == "the threat of a nuclear war"


# ------------------------------------------------------------------ always two pictures, and the ones no library has

def _flow(tmp_path, log, credits=0, status="done"):
    """flow-mcp's own small API, canned."""
    def call(method, body=None, timeout=0):
        log.append((method, body))
        if method == "generate":
            f = tmp_path / f"flow-{len(log)}.png"
            Image.new("RGB", (2688, 1512), (120, 80, 200)).save(f)
            return {"jobs": [{"id": "j1", "status": "running", "files": [str(f)]}]}
        return {"finished": True, "jobs": [{"id": "j1", "status": status, "credits": credits, "files": [str(tmp_path / "flow-1.png")]}]}
    return call


def test_flow_makes_pictures_that_cost_no_credits(cc, tmp_path, monkeypatch):
    """Shashank had Google Flow connected for b-roll; its pictures are free. The samples he liked were made with it."""
    from app import tools
    log = []
    assert tools.make_image("flow", "three glasses of whisky on a car boot", tmp_path / "a.png", "4:3", http=_flow(tmp_path, log)) is None and not log     # it is off
    monkeypatch.setattr(tools, "one", lambda tid, real=tools.one: {**real(tid), "on": True})
    got = tools.make_image("flow", "three glasses of whisky on a car boot.", tmp_path / "a.png", "4:3", http=_flow(tmp_path, log))
    assert got["cost"] == 0 and Image.open(tmp_path / "a.png").size == (2688, 1512)
    method, body = log[0]
    s = body["scenes"][0]
    assert method == "generate" and s["type"] == "image" and s["aspect_ratio"] == "16:9" and s["max_credits"] == 1 and body["max_credits"] == 1
    assert "three glasses of whisky on a car boot. The subject is exactly in the middle" in s["prompt"] and "nobody's face" in s["prompt"]
    log.clear()
    assert tools.make_image("flow", "x", tmp_path / "b.png", "9:16", http=_flow(tmp_path, log, status="failed")) is None and log[0][1]["scenes"][0]["aspect_ratio"] == "9:16"

    def closed(*a):
        raise OSError("Flow is closed")
    assert tools.make_image("flow", "x", tmp_path / "c.png", http=closed) is None


def test_a_picture_no_library_has_is_made_and_judged_with_the_real_ones(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story, tools
    _online(monkeypatch, tmp_path)
    monkeypatch.setattr(tools, "switched_on", lambda use: ["flow"] if use == "ai_image" else [])
    made = []

    def make(tid, prompt, dest, aspect="9:16", http=None):
        made.append(prompt)
        Image.new("RGB", (2688, 1512), (200, 60, 60)).save(dest)
        return {"file": dest, "cost": 0.0}
    monkeypatch.setattr(tools, "make_image", make)
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    base = {"articles": ["Whisky"], "search": ["whisky glass"], "who": "", "from": "x"}
    scene = "three glasses of whisky on the open boot of a car, people dancing behind it"
    places = [{"id": "1-left-aa", "show": "a glass of whisky", "scene": scene, **base}, {"id": "1-right-bb", "show": "a notebook", "scene": "", **base},
              {"id": "2-left-cc", "show": "a man", "scene": "Himeesh on a stage", **base}]
    got = story.look(places, cc.root() / "work" / "t", ("Dean Graziosi", "Himeesh"))
    assert made == [scene]                                                          # nobody real is ever made
    assert {x["source"] for x in got["1-left-aa"]} == {"commons", "ai"} and {x["source"] for x in got["1-right-bb"]} == {"commons"}
    check = next(x for x in fake.asked if "You check pictures" in x)
    assert f"Best of all: {scene}." in check and "the real photo goes first" in check
    # a bus's dashboard won over the very steering wheel that was wanted, and Flow's star passed for a watermark (2026-12-24)
    assert "goes before a real photo that only comes close" in check and "never seen on the thumbnail" in check
    assert story.wanted({"show": "a", "scene": " b "})["scene"] == "b" and story.wanted({"show": "a"})["scene"] == ""


def test_made_pictures_never_hold_up_the_covers_for_long(cc, monkeypatch, tmp_path):
    """Google Flow makes one picture at a time, with pauses: three took over six minutes."""
    from app import clip_covers_story as story
    clock = [0.0]
    monkeypatch.setattr(story.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(story, "_made", lambda p, d, tag: clock.__setitem__(0, clock[0] + 100) or [{"file": p["id"], "show": p["show"]}])
    places = [{"id": i, "show": "x", "scene": f"scene {i}"} for i in ("1-left-a", "1-right-b", "2-left-c", "3-left-d")]
    got = story._scenes(places, tmp_path)
    assert list(got) == ["1-left-a", "2-left-c"] and got["2-left-c"][0]["show"] == "scene 2-left-c"                   # one for each cover first, and no third


def test_one_picture_alone_is_not_a_story(cc, tp, ready):
    """Shashank, 2026-12-24: "there should be two images here right? at the bottom that do visual storytelling"."""
    c = cc.get(ready)
    o = {**_with_pictures(cc, c["options"][0]), "wanted": {"left": {"show": "a"}, "right": {"show": "b"}}}
    ok = cc.render_checked(c, o, 1.0, fmt="youtube")[1]["pictures"]
    one = cc.render_checked(c, {**o, "right": None}, 1.0, fmt="youtube")[1]["pictures"]
    none = cc.render_checked(c, {**o, "left": None, "right": None}, 1.0, fmt="youtube")[1]["pictures"]
    assert ok["ok"] and not one["ok"] and "two" in one["note"] and not none["ok"]
    assert cc.render_checked(c, {k: v for k, v in o.items() if k not in ("left", "right", "wanted")}, 1.0, fmt="youtube")[1]["pictures"]["ok"]      # a cover from before there were any
    assert not cc.render_checked(c, {**_full(cc, o), "full": None, "wanted": {"full": {"show": "a"}}}, 1.0, fmt="youtube")[1]["pictures"]["ok"]


def test_a_place_that_stays_empty_is_tried_once_more_with_something_plain(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path)
    fake = FakeClaude(cc, [])
    fake.reject_all = True
    fake.other = {"1-right-bb": {"articles": ["Notebook"], "search": ["notebook"], "show": "a notebook"}}
    monkeypatch.setattr(cc, "_ask", fake)
    place = {"id": "1-right-bb", "show": "the first draft of the song", "scene": "", "articles": ["Song"], "search": ["draft"], "who": "", "from": "x"}
    story.look([place], cc.root() / "work" / "t")
    checks = [x for x in fake.asked if "You check pictures" in x]
    assert len(checks) == 3 and "plainest" in checks[1] and "plainest" not in checks[0] and "Wanted: a notebook" in checks[2]


def test_when_nothing_can_be_made_the_search_for_real_photos_goes_on(cc, monkeypatch, tmp_path):
    """2026-12-24: both Google accounts had failed, and after two searches two of the three thumbnails came out without their pictures."""
    from app import clip_covers_story as story, tools
    _online(monkeypatch, tmp_path)
    monkeypatch.setattr(tools, "switched_on", lambda use: ["flow"] if use == "ai_image" else [])
    wished = []
    monkeypatch.setattr(tools, "make_image", lambda tid, prompt, dest, *a, **k: wished.append(prompt))                  # nothing comes back
    fake = FakeClaude(cc, [])
    fake.other = {"1-right-bb": {"articles": ["Notebook"], "search": ["notebook"], "show": "a notebook"}}

    def ask(folder, text):
        fake.reject_all = sum("You check pictures" in x for x in fake.asked) < 2                                        # the first two searches bring nothing good
        return fake(folder, text)
    monkeypatch.setattr(cc, "_ask", ask)
    place = {"id": "1-right-bb", "show": "the first draft of the song", "scene": "", "articles": ["Song"], "search": ["draft"], "who": "", "from": "x"}
    got = story.look([place], cc.root() / "work" / "t")
    assert wished == ["the first draft of the song"]                                    # the very picture is tried first, then the plainest thing
    assert [x["source"] for x in got["1-right-bb"]][:1] == ["commons"]


def _maker(monkeypatch, works=True):
    """An AI picture tool that is on; returns what it was asked for."""
    from app import tools
    wished = []

    def make(tid, prompt, dest, aspect="9:16", http=None):
        wished.append(prompt)
        if works:
            Image.new("RGB", (1344, 756), (200, 60, 60)).save(dest)
            return {"file": dest, "cost": 0.0}
    monkeypatch.setattr(tools, "switched_on", lambda use: ["flow"] if use == "ai_image" else [])
    monkeypatch.setattr(tools, "make_image", make)
    return wished


def _first_check_says_no(cc, monkeypatch, other):
    fake = FakeClaude(cc, [])
    fake.other = other

    def ask(folder, text):
        fake.reject_all = not any("You check pictures" in x for x in fake.asked)
        return fake(folder, text)
    monkeypatch.setattr(cc, "_ask", ask)
    return fake


def test_the_very_picture_is_made_before_another_one_is_taken(cc, monkeypatch, tmp_path):
    """A disco ball on a staircase stood for "a packed dance floor at an Indian wedding", which Flow makes well (2026-12-24)."""
    from app import clip_covers_story as story
    searches = _online(monkeypatch, tmp_path)
    wished = _maker(monkeypatch)
    _first_check_says_no(cc, monkeypatch, {"3-right-dd": {"articles": ["Disco ball"], "search": ["disco ball"], "show": "a disco ball"}})
    floor = "a packed dance floor at an Indian wedding"
    place = {"id": "3-right-dd", "show": floor, "scene": "", "articles": ["Dance"], "search": ["dance floor"], "who": "", "from": "x"}
    got = story.look([place], cc.root() / "work" / "t")
    assert wished == [floor] and [x["source"] for x in got["3-right-dd"]] == ["ai"] and "disco ball" not in searches


@pytest.mark.parametrize("ai", [True, False])
def test_somebody_nobody_has_a_photo_of_gives_way_to_a_thing(cc, monkeypatch, tmp_path, ai):
    """"Sharry Mann performing live on stage": no free photo of that, so a thumbnail had one picture instead of two (2026-12-24)."""
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path)
    wished = _maker(monkeypatch, works=ai)
    mic = "a microphone on an empty stage"
    place = {"id": "1-right-bb", "show": "Sharry Mann performing live on stage", "scene": "", "articles": [], "search": ["Sharry Mann stage"], "who": "Sharry Mann", "from": "x"}
    fake = _first_check_says_no(cc, monkeypatch, {"1-right-bb": {"articles": ["Microphone"], "search": ["stage microphone"], "show": mic}})
    got = story.look([place], cc.root() / "work" / "t", ("Sharry Mann", "Himeesh"))
    assert wished == [mic] and [x["source"] for x in got["1-right-bb"]][:1] == ["ai" if ai else "commons"]                  # never an AI picture of a real person
    assert "with nobody in it" in next(x for x in fake.asked if "You check pictures" in x)
    # another picture of the same person is still them, and has to be a real photo
    wished.clear()
    _first_check_says_no(cc, monkeypatch, {"1-right-bb": {"articles": ["Sharry Mann"], "search": ["Sharry Mann"], "show": "Sharry Mann with an award"}})
    story.look([place], cc.root() / "work" / "t2", ("Sharry Mann", "Himeesh"))
    assert not wished


def test_a_tale_about_somebody_else_is_not_the_guests_own(cc, vw):
    """"Same drunk father, opposite sons", next to Taapsee: a tale that is told in the clip (2026-12-24)."""
    assert "say whose story it is" in cc.PLAN_PROMPT and "a tale about somebody else" in vw.JUDGE


def test_a_headline_sounds_like_something_a_person_says(cc):
    assert "say out loud" in cc.PLAN_PROMPT and "Pizza dough became song" in cc.PLAN_PROMPT


def test_claude_says_where_the_thing_is_on_a_full_picture(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path, size=(1600, 900))
    fake = FakeClaude(cc, [])

    def ask(folder, text):
        got = json.loads(fake(folder, text))
        got["at"] = {f: [0.3, 0.2, 0.4, 0.5] if i == 0 else [0.9, 0.9, 0.4, 0.4] for i, f in enumerate(got["approved"])}
        return json.dumps(got)
    monkeypatch.setattr(cc, "_ask", ask)
    place = {"articles": [], "search": ["whisky glass"], "who": "", "from": "x", "show": "whisky", "scene": ""}
    got = story.look([{"id": "1-full-aa", "wide": True, **place}, {"id": "1-left-bb", **place, "search": ["bar"]}], cc.root() / "work" / "t")
    assert got["1-full-aa"][0]["at"] == [0.3, 0.2, 0.4, 0.5] and "at" not in got["1-full-aa"][1] and "at" not in got["1-left-bb"][0]      # nonsense is left out
    assert '"at"' in fake.asked[0] and "main thing" in fake.asked[0]
    for odd in (None, "x", [1, 2], [0, 0, 0, 0], [-1, 0, .5, .5], ["a", 1, 1, 1]):
        assert story._box(odd) is None


def test_how_something_began_and_what_came_of_it_is_a_story_with_an_arrow(cc):
    """The sample he liked best: an empty page, black and white, then three pegs on a car boot with people dancing behind them."""
    from app import clip_covers_story as story
    o = {"story": "Beginning to result", "left_picture": {"show": "an empty page", "articles": ["Paper"]}, "right_picture": {"show": "a party", "articles": ["Party"]}}
    assert story.problems(o, 1) == []
    story.tidy(o)
    assert cc._story_of(o, 1, {})["arrow"] is True and "beginning to result" in story.ASK


# ------------------------------------------------------------------ names, spelled as they are

@pytest.fixture()
def nm(cc):
    from app import clip_covers_names
    return clip_covers_names


def test_a_song_is_spelled_as_its_singer_spells_it(cc, nm):
    """The transcript has what it sounds like: "Aate Di Chidi" is a film, Sharry Mann's song is "Aate Di Chiri"."""
    asked = []

    def web(url):
        asked.append(url)
        return {"results": [{"trackName": x} for x in ("Yaar Anmule", "3 Peg (From \"3 Peg\")", "Aate Di Chiri", "Hostel")]} if "itunes" in url else \
            {"query": {"search": [{"title": x} for x in ("Aate Di Chidi", "Amrit Maan", "Sultan (2016 film)")]}}
    assert nm.spelled("Aate Di Chidi", "song", "Sharry Mann", web) == "Aate Di Chiri" and "Sharry+Mann" in asked[0]
    assert nm.spelled("Teen Peg Remix Version", "song", "Sharry Mann", web) == "Teen Peg Remix Version"         # nothing like it: as it was
    assert nm.spelled("Sultaan", "film", "", web) == "Sultan"

    def gone(url):
        raise OSError("no internet")
    assert nm.spelled("Aate Di Chidi", "song", "Sharry Mann", gone) == "Aate Di Chidi"
    plan = {"names": [{"name": "Aate Di Chidi", "what": "song", "by": "Sharry Mann"}, {"name": "Not used", "what": "film", "by": ""}, "odd"],
            "options": [{"hook": "Pizza boy inspired “Aate Di Chidi”", "accent": "“Aate Di Chidi”", "lines": ["Pizza boy", "inspired", "“Aate Di Chidi”"]},
                        {"hook": "My own “Aate Di Chidi”", "accent": "own", "lines": []}, {"hook": "World War 3?", "accent": "3?"}]}
    assert nm.put_right(plan, {2: {}}, web) == ["Aate Di Chiri"]
    assert plan["options"][0] == {"hook": "Pizza boy inspired “Aate Di Chiri”", "accent": "“Aate Di Chiri”", "lines": ["Pizza boy", "inspired", "“Aate Di Chiri”"]}
    assert plan["options"][1]["hook"] == "My own “Aate Di Chidi”"                                              # typed by the editor
    assert nm.reminder(["3 Peg"]) == " Check how this name is spelled: “3 Peg”." and nm.reminder([]) == ""


def test_an_unclear_picture_is_replaced_even_when_the_point_came_across(cc, vw, pictured, monkeypatch, tmp_path):
    """The bot's first trial: the stranger got it, but could not make out the newspaper."""
    _online(monkeypatch, tmp_path)
    fake = FakeClaude(cc, [])
    fake.guesses = [[_guess(1, "The threat of a nuclear war", 4, "the left picture is blurry"), _guess(2, "War", 4), _guess(3, "War", 4)], [_guess(1, "The threat of a nuclear war", 5)]]
    better = {"show": "a folded newspaper", "articles": ["Newspaper"], "search": ["newspaper"], "who": "", "from": "x"}
    fake.verdicts = [[{"n": 1, "got": True, "hook": "Other words", "accent": "words", "left_picture": better}, {"n": 2, "got": True, "left_picture": better}, {"n": 3, "got": True}]]
    monkeypatch.setattr(cc, "_ask", fake)
    before = cc.get(pictured)["options"]
    vw.check(pictured, cc.root() / "work" / pictured)
    now = cc.get(pictured)["options"]
    assert now[0]["hook"] == before[0]["hook"] and now[0]["left"]["file"] != before[0]["left"]["file"] and vw.said_of(now[0])["sure"] == 5
    assert now[1]["left"] == before[1]["left"]                                                                  # nothing was unclear there


def test_a_bright_picture_goes_dark_around_the_thing_and_has_no_edges(cc, tp):
    """Clip 5: puppets on a light wall stood in a blurry box, and a white windscreen swallowed the logo."""
    f = cc.root() / "work" / "t" / "bright.png"
    f.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (1600, 900), (225, 222, 215))
    ImageDraw.Draw(im).rectangle((160, 90, 1440, 810), fill=(170, 40, 40))
    ImageDraw.Draw(im).rectangle((260, 190, 1340, 710), fill=(40, 60, 170))
    im.save(f)
    a = np.asarray(tp._backdrop(f, 1280, 720, 1.0, (0.1, 0.1, 0.8, 0.8))).clip(0, 255)
    lum = a.max(-1)
    assert lum[250, 640] > 140                                                       # the thing itself keeps its light
    assert lum[250, :60].max() < 90 and lum[250, -60:].max() < 90 and lum[:30, 480:800].max() < 110      # dark at the sides and behind the logo
    row = lum[250].astype(int)
    outside = np.concatenate([np.abs(np.diff(row[:330])), np.abs(np.diff(row[950:]))])
    assert outside.max() < 14                                                         # nowhere an edge where the picture ends
    dark = Image.new("RGB", (1600, 900), (30, 26, 24))
    ImageDraw.Draw(dark).rectangle((640, 200, 960, 600), fill=(235, 180, 60))
    dark.save(f)
    b = np.asarray(tp._backdrop(f, 1280, 720, 1.0, (0.4, 0.22, 0.2, 0.45))).clip(0, 255)
    assert abs(float(b[300, 40].max()) - 31) < 5                                      # a dark picture stays as it is


def test_eyes_count_when_the_head_is_straight(cc):
    from app import clip_covers_youtube as yt
    side, camera = {"facing": "picture-left", "gaze": "off camera left"}, {"facing": "straight", "gaze": "camera"}
    assert yt._over(0.3, camera) and not yt._over(-0.2, side) and yt._over(0.05, side) and yt._over(-0.05, side)
    assert not yt._over(0.05, camera) and not yt._over(0.05, {**side, "gaze": "up"}) and not yt._over(0.0, {})


def test_pictures_are_looked_for_while_the_faces_are(cc, monkeypatch):
    """Both take a minute or more, and neither needs the other."""
    import threading
    from app import clip_covers_stills
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cid = cc.load()["clips"][0]["id"]
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.scan_photos()
    cc.tag_photos(cc.root() / "work" / "t")
    fake.plans = [_plan(cc)]
    started, both = threading.Event(), []
    real = cc._find_pictures
    monkeypatch.setattr(cc, "_find_pictures", lambda *a, **k: (started.set(), real(*a, **k))[1])
    monkeypatch.setattr(clip_covers_stills, "at_moments", lambda *a: both.append(started.wait(5)) or 0)
    cc.make(cid, background=False)
    assert both == [True] and cc.get(cid)["status"] == "ready", cc.get(cid)["message"]


def test_the_star_on_a_made_picture_is_never_seen(cc, tp, ready):
    """Google Flow leaves a small star in the lower right corner of its pictures. It is not painted out: it stays behind Himeesh."""
    f = cc.root() / "work" / "t" / "made.png"
    f.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (2688, 1512), (30, 26, 24))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 380, 2688, 640), fill=(200, 180, 160))                            # a row from edge to edge
    d.rectangle((2400, 1230, 2470, 1300), fill=(20, 240, 20))                         # where the star is
    im.save(f)
    c, x = cc.get(ready), cc.get(ready)["options"][0]
    pic = {"file": cc._rel(f), "credit": {}, "at": [0, 0.25, 1, 0.18]}
    a = tp._backdrop(f, 1280, 720, 1.0, pic["at"], 1.0)
    ys, xs = np.where((a[..., 1] > 40) & (a[..., 1] > 2.5 * a[..., 0]))
    assert len(xs) and xs.min() > 1090 and ys.min() > 520                             # under Himeesh's shoulder, not between the two
    small, whole = (_drawn(cc, c, {**x, "template": "full", "guest_photo": "", "host_photo": "", "full": {**pic, "source": s}}) for s in ("own", "ai"))
    assert _changed(small, whole)                                                     # only a made one has to fill the thumbnail


def test_nearly_the_same_photo_is_not_another_photo(cc, ready):
    with cc._lock:
        st = cc.load()
        c = cc._clip(st, ready)
        base = {"person": "Himeesh", "usable": True, "face": [.3, .2, .3, .3], "face_px": 500, "head_cut": False, "gaze": "off camera left", "turn": -0.4,
                "facing": "picture-left", "expression": "thoughtful", "talking": False}
        still = {"clip": c["sha"], "guest": "Dean Graziosi"}
        st["photos"] = {k: {**base, "file": f"{k}.jpg", "still": {**still, "t": t_}} for k, t_ in (("a", 10.0), ("b", 10.7), ("c", 30.0))}
    m = {"start": 9.0, "end": 14.0, "what": ""}
    first = cc._fresh("Himeesh", "curious", st, "host", "a", set(), c, m, "thoughtful")
    assert first == "a" and cc._fresh("Himeesh", "curious", st, "host", "b", {"a"}, c, m, "thoughtful") == "c"
    assert cc._fresh("Himeesh", "curious", st, "host", "b", {"a", "c"}, c, m, "thoughtful") == "b"                                  # when there is no other


def test_a_bright_shelf_behind_a_head_leaves_no_line_of_light(cc):
    """Clip 5: the shelf behind Himeesh stood as a thin line of light above his hair, where the cut-out itself had already ended."""
    from app import clip_covers_youtube as yt
    rgb = np.full((720, 1280, 3), (20, 40, 34), np.float32)                           # a dark wall
    rgb[60:140] = (225, 210, 180)                                                     # with a bright shelf
    rgb[130:720, 500:780] = (32, 28, 26)                                              # and somebody's dark hair in front of it
    a = np.zeros((720, 1280), np.float32)
    a[130:720, 500:780] = 1
    a[126:130, 490:790] = 0.06                                                        # the breath of it the matte leaves
    for y in range(200, 400, 9):                                                      # thin strands, lit a little, against the dark wall
        rgb[y, 780:796], a[y, 780:796] = (120, 100, 84), 0.45
    share, room, pre = yt._own(rgb, a)
    assert pre[60:127, 440:840].max() < 14 and share[60:127].max() < 0.1              # nothing of the shelf
    assert pre[200, 784:794].max(-1).min() > 40 and share[200, 784:794].min() > 0.35  # the strands are all there
    assert (abs(pre[300, 600:700] - (32, 28, 26)) < 2).all()
    a[126:130, 490:790] = 0.45                                                        # curls in front of it, half person, half shelf: never cut into
    assert yt._haze(rgb, a)[126:130, 500:780].max() < 0.05


def test_as_clear_as_before_is_not_better(cc, vw, pictured, monkeypatch, tmp_path):
    """Clip 5: the steering wheel for "My life, my decision" gave way to a car key the stranger understood no better, and it took four minutes."""
    from app import tools
    _online(monkeypatch, tmp_path)
    monkeypatch.setattr(tools, "switched_on", lambda use: ["flow"] if use == "ai_image" else [])
    monkeypatch.setattr(tools, "make_image", lambda *a, **k: pytest.fail("no time to make one now"))
    fake = FakeClaude(cc, [])
    better = {"show": "a car key", "articles": ["Key"], "search": ["car key"], "who": "", "scene": "a car key in the light", "from": "x"}
    fake.guesses = [[_guess(1, "Her own choices", 3, "why a steering wheel?"), _guess(2, "War", 4), _guess(3, "War", 4)], [_guess(1, "Buying a car", 3, "why a key?")]]
    fake.verdicts = [[{"n": 1, "got": True, "left_picture": better}, {"n": 2, "got": True}, {"n": 3, "got": True}]]
    monkeypatch.setattr(cc, "_ask", fake)
    before = cc.get(pictured)["options"][0]
    vw.check(pictured, cc.root() / "work" / pictured)
    now = cc.get(pictured)["options"][0]
    assert now["left"] == before["left"] and vw.said_of(now)["about"] == "Her own choices"


def test_a_request_in_words_may_name_a_song_too(cc, pictured, monkeypatch):
    says = Says(cc, {"changes": [{"n": 1, "what": "words", "hook": '"3 Peg" written in 5 minutes', "accent": "5 minutes"}], "cannot": []})
    monkeypatch.setattr(cc, "_ask", says)
    cc.ask_for_changes(pictured, "say that 3 Peg was written in five minutes", 1, background=False)
    assert cc.get(pictured)["options"][0]["hook"] == "“3 Peg” written in 5 minutes" and "counts as one word" in says.asked[0]
    assert "counts as one word" in cc.SHORTEN_PROMPT and "counts as one" in cc.HOOKS_PROMPT.replace("\n", " ")


def test_a_clip_says_which_covers_flow_failed(cc, tp, ready, monkeypatch):
    """Clip 7, 2026-12-29: Flow made nothing and Shashank only noticed by looking."""
    from app import tools
    c = cc.get(ready)
    c["started_at"] = "2026-12-29T14:00:00+05:30"
    want = {"show": "a drum", "who": ""}
    a, b, d = ({**o, "template": "full"} for o in c["options"])
    c["options"] = [{**a, "wanted": {"full": want}, "full": {"file": "x", "source": "wikipedia"}}, {**b, "wanted": {"full": want}, "full": {"file": "x", "source": "ai"}},
                    {**d, "wanted": {"full": {**want, "who": "A. R. Rahman"}}, "full": {"file": "x", "source": "wikipedia"}}]       # a real person is never made
    assert "Google Flow" not in cc._missing(c)
    monkeypatch.setattr(tools, "flow_trouble", lambda: {"text": "a pop-up may be in the way.", "when": "2026-12-29T14:49:06+05:30"})
    assert "Google Flow didn't make the pictures for cover 1: a pop-up may be in the way." in cc._missing(c) and cc.status()["flow_trouble"]["when"]
