"""The templates of the YouTube thumbnail (app/clip_covers_templates.py). Shashank, 2026-12-23, after seeing five drawn examples:
"along with our previous template which we are using right now, I want you to build these templates in podcast brain as well,
there should be a toggle in podcast brain where the user can choose a template before the images are generated and once the
images are generated, there should be a drop down menu in individual thumbnails where the user can change the design".

Same tiny workspace, stand-in transcriber and canned Claude as test_clip_covers.py; nothing goes online."""
import json
import time

import pytest
from PIL import Image

from test_clip_covers import FakeClaude, _clip, _people, _plan, cc, prepared, ready  # noqa: F401 - cc and ready are fixtures
from test_clip_covers_youtube import Says, _changed, _online, _pic, _with_pictures, pictured  # noqa: F401 - pictured is a fixture

QUOTE = {"hook": "My life, my decision.", "accent": "decision.", "said": {"words": "My life, my decision.", "from": "my life, my decision"}}
YELLOW, WHITE, RED = (240, 192, 47), (250, 249, 246), (178, 18, 30)


@pytest.fixture()
def tp(cc):
    from app import clip_covers_templates
    return clip_covers_templates


def _near(im: Image.Image, colour, box, off=14) -> int:
    """How many pixels in this part of the picture have this colour."""
    import numpy as np
    return int((abs(np.asarray(im.convert("RGB").crop(box), int) - colour) <= off).all(-1).sum())


def _drawn(cc, c, o, **new) -> Image.Image:
    return cc.render(c, {**o, **new}, 1.0, fmt="youtube")


# ------------------------------------------------------------------ the one used so far

def test_the_template_used_so_far_is_the_default_and_looks_as_it_did(cc, tp, ready):
    assert list(tp.TEMPLATES) == ["prints", "quote", "full"] and tp.DEFAULT == "prints"
    assert cc.load()["settings"]["template"] == "prints"
    c = cc.get(ready)
    o = _with_pictures(cc, c["options"][0])
    before = {k: v for k, v in o.items() if k not in ("template", "said", "full")}         # a cover made before there were templates
    assert tp.of(before) == "prints" and tp.of({"template": "nonsense"}) == "prints"
    assert _changed(_drawn(cc, c, before), _drawn(cc, c, o, template="prints", said=QUOTE["said"])) is None
    assert cc.DRAW_VERSION == 19                                                           # 19: One quote with its logo on top, FT. and double quotes


# ------------------------------------------------------------------ one quote

def test_one_quote_shows_the_guest_alone_beside_their_own_words(cc, tp, ready):
    c = cc.get(ready)
    o = _with_pictures(cc, {**c["options"][0], "template": "quote", **QUOTE})
    im, rep = cc.render_checked(c, o, 1.0, fmt="youtube")
    assert im.size == (1280, 720) and all(v["ok"] for v in rep.values()), rep
    json.dumps(rep)                                                                        # it is saved with the cover
    assert _near(im, WHITE, (60, 150, 620, 400)) > 4000 and _near(im, YELLOW, (60, 300, 620, 560)) > 4000
    assert not _near(im, RED, (0, 0, 1280, 720))                                           # no red box here
    # nobody else and no other picture is on it
    him = next(k for k, v in cc.load()["photos"].items() if v["person"] == "Himeesh" and k != o["host_photo"])
    assert _changed(im, _drawn(cc, c, o, host_photo=him, left=None, right=None, arrow=True, colours="black-red")) is None
    # and the guest stands on the right, clear of the words
    dean = next(k for k, v in cc.load()["photos"].items() if v["person"] == "Dean Graziosi" and k != o["guest_photo"])
    assert _changed(im, _drawn(cc, c, o, guest_photo=dean))[2] > 1000


@pytest.mark.parametrize("words, accent, lines, main", [
    ("My life, my decision.", "decision.", ["MY LIFE,", "MY", "DECISION."], 2),            # as in the example he chose
    ("Never again.", "again", ["NEVER", "AGAIN."], 1),
    ("Enough.", "enough", ["ENOUGH."], 0),
    ("I chose myself", "chose", ["I", "CHOSE", "MYSELF"], 1)])
def test_the_main_word_of_a_quote_has_a_line_of_its_own(tp, words, accent, lines, main):
    got = tp.quote_lines(words, accent)
    assert [t for t, _ in got] == lines and [i for i, (_, m) in enumerate(got) if m] == [main]


def test_long_and_short_quotes_all_stay_in_their_place_and_read_on_a_phone(cc, tp, ready):
    c, o = {**cc.get(ready), "guest": ""}, cc.get(ready)["options"][0]                     # the name under them moves with the words
    plain = _drawn(cc, c, o, template="quote", hook="", accent="", said=None)
    for words, accent in (("Manifestation changed everything", "Manifestation"), ("I said no.", "no."), ("Fear is a liar", "liar"),
                          ("They laughed. I stayed.", "stayed.")):
        im, rep = cc.render_checked(c, {**o, "template": "quote", "hook": words, "accent": accent, "said": {"words": words, "from": words}}, 1.0, fmt="youtube")
        assert all(rep[k]["ok"] for k in rep if k != "spacing"), (words, rep)
        x0, y0, x1, y1 = _changed(im, plain)
        assert x0 >= 18 and x1 <= 640 and y0 >= 38 and y1 <= 690, (words, (x0, y0, x1, y1))


def test_a_cover_has_one_text_in_every_template(cc, tp):
    """Shashank, 2026-12-23: "When i change the template on a thumbnail THE TEXT REMAINS THE SAME"."""
    o = {"hook": "Be the main character", "accent": "main"}
    for more in ({}, {"own_words": True}, {"said": {"words": "Be the main character", "from": "I wanted to be the main character"}}, {"said": QUOTE["said"]},
                 {"quote": {"words": "My life, my decision.", "accent": "decision", "from": "my life, my decision"}}):      # his cover, as it was saved
        assert {tp.words_on({**o, **more, "template": k})[:2] for k in tp.TEMPLATES} == {("Be the main character", "main")}


def test_the_words_always_stand_in_double_quotes(cc, tp, ready):
    o = {"hook": "Be the main character", "accent": "main", "template": "quote"}
    said = {"words": "be the main character", "from": "I wanted to be the main character"}
    assert tp.words_on({**o, "said": said})[2] and not tp.words_on({**o, "said": said, "template": "full"})[2]
    assert not tp.words_on(o)[2] and not tp.words_on({**o, "said": {**said, "from": ""}})[2]                 # nobody knows yet; or it isn't said
    assert not tp.words_on({**o, "said": {**said, "words": "Another text"}})[2]                              # the words have changed since
    assert tp.words_on({**o, "said": {"words": o["hook"], "from": "", "own": True}})[2]                      # the editor typed it as the quote
    c, x = cc.get(ready), {**cc.get(ready)["options"][0], "template": "quote", "guest_photo": ""}
    with_marks, without = _drawn(cc, c, x, **QUOTE), _drawn(cc, c, x, **{**QUOTE, "said": None})
    assert _changed(with_marks, without) is None                                                             # Shashank, 2026-12-28: also around our words
    # the first mark hangs to the left of the words; the logo is at the top in the centre; the guest's name on yellow under the words
    assert _near(with_marks, WHITE, (12, 60, 66, 400)) > 200
    assert _near(with_marks, (255, 255, 255), (605, 10, 675, 52)) > 800 and not _near(with_marks, (255, 255, 255), (60, 480, 170, 700))
    nameless = _drawn(cc, {**c, "guest": "Guest of clip 1"}, x, **QUOTE)
    box = _changed(with_marks, nameless)
    assert 60 <= box[0] <= 75 and box[1] > 400 and box[2] < 600
    # marks that were typed around the words aren't drawn twice, and a name in the text keeps single ones
    assert tp._quoted([("“YOU DID", False), ("WELL”", True)]) == [("YOU DID", False), ("WELL", True)]
    assert tp._quoted([("WHO WROTE", False), ("“3 PEG”?", True)]) == [("WHO WROTE", False), ("‘3 PEG’?", True)]


# ------------------------------------------------------------------ full picture

def _full(cc, o: dict, colour=(40, 130, 60), **more) -> dict:
    f = _pic(cc.root() / "work" / "t" / f"full-{colour[0]}.jpg", colour, (1600, 900))
    return {**o, "template": "full", "full": {"file": cc._rel(f), "credit": {}, "source": "own"}, **more}


def test_a_full_picture_fills_the_thumbnail_behind_them_both(cc, tp, ready):
    c = cc.get(ready)
    o = _full(cc, c["options"][0], hook="Who controls your life?", accent="life?")
    im, rep = cc.render_checked(c, o, 1.0, fmt="youtube")
    assert im.size == (1280, 720) and all(v["ok"] for v in rep.values()), rep
    json.dumps(rep)
    r, g, b = im.getpixel((640, 240))
    assert g > 90 and g > 2 * r                                                            # the picture, not the dark studio
    assert _near(im, YELLOW, (300, 560, 980, 700)) > 20000 and _near(im, WHITE, (300, 480, 980, 560)) > 3000
    # both of them are there, each on their own side
    st = cc.load()
    for person, field, x0, x1 in (("Dean Graziosi", "guest_photo", 0, 520), ("Himeesh", "host_photo", 740, 1280)):
        other = next(k for k, v in st["photos"].items() if v["person"] == person and k != o[field])
        box = _changed(im, _drawn(cc, c, o, **{field: other}))
        assert box and box[0] >= x0 and box[2] <= x1, (person, box)
    # the two prints are not on it, and without a picture the studio is behind them
    assert _changed(im, _drawn(cc, c, _with_pictures(cc, o), arrow=True)) is None
    assert max(_drawn(cc, c, o, full=None).getpixel((640, 240))) < 80


@pytest.mark.parametrize("hook, accent, lines", [
    ("Who controls your life?", "life?", ("WHO CONTROLS", "YOUR LIFE?")),                  # as in the example he chose
    ("Three pegs?", "pegs", ("THREE", "PEGS?")), ("Why?", "Why?", ("", "WHY?")),
    ("Playing safe is risky", "risky", ("PLAYING SAFE", "IS RISKY")),
    ("My life, my decision.", "decision.", ("MY LIFE,", "MY DECISION.")),                  # a line rather ends where the sentence pauses
    ("₹50 crore gone", "₹50 crore", ("₹50 CRORE", "GONE"))])                               # two words that belong together stay together
def test_the_yellow_line_carries_the_end_of_the_headline(tp, hook, accent, lines):
    assert tp.two_lines(hook, accent) == lines


def test_nothing_sits_under_youtubes_time_stamp(cc, tp, ready):
    """The time stamp covers the bottom right corner: 1075 and further right, 610 and lower. The words never go there."""
    c = cc.get(ready)
    o = _full(cc, c["options"][0])
    for a, b in (("Unbelievable transformations everywhere", "Ok?"), ("Entrepreneurship destroys friendships", "No.")):
        box = _changed(_drawn(cc, c, o, hook=a, accent=a.split()[-1]), _drawn(cc, c, o, hook=b, accent=b))
        assert box[2] <= 1075 and box[0] >= 205, (a, box)


def test_a_new_picture_changes_only_what_is_behind_them(cc, tp, ready):
    c = cc.get(ready)
    o = _full(cc, c["options"][0], hook="Who controls your life?", accent="life?")
    a, b = _drawn(cc, c, o), _drawn(cc, c, _full(cc, o, (150, 40, 40)))
    band = (320, 590, 960, 680)
    assert _changed(a, b) and _changed(a.crop(band), b.crop(band)) is None                 # the caption stays as it was


def test_a_draft_and_its_4k_are_the_same_design(cc, tp, ready):
    from PIL import ImageChops, ImageStat
    c, o = cc.get(ready), cc.get(ready)["options"][0]
    for x in ({**o, "template": "quote", **QUOTE}, _full(cc, o)):
        small = cc.render(c, x, 1.0, fmt="youtube")
        large = cc.render(c, x, cc.K4_SCALE["youtube"], fmt="youtube")
        assert large.size == (3840, 2160)
        off = ImageStat.Stat(ImageChops.difference(large.resize(small.size, Image.LANCZOS), small)).mean
        assert max(off) < 4, (x["template"], off)


def test_a_face_in_the_picture_never_makes_the_bot_zoom_in(cc, tp, ready, monkeypatch):
    """The first real one: the bot took a string puppet's face for a person's and showed it far too close."""
    c, o = cc.get(ready), _full(cc, cc.get(ready)["options"][0])
    f = cc.root() / o["full"]["file"]
    im = Image.new("RGB", (1600, 900), (40, 130, 60))
    im.paste((200, 200, 60), (700, 200, 900, 400))
    im.save(f)
    before = _drawn(cc, c, o)
    monkeypatch.setattr(cc, "_face_landmarks", lambda im: (0.44, 0.22, 0.12, 0.2))
    assert _changed(before, _drawn(cc, c, o)) is None


def test_a_grainy_picture_is_calmed_and_a_clean_one_left_alone(cc, tp, ready):
    import numpy as np
    c, o = cc.get(ready), _full(cc, cc.get(ready)["options"][0])
    f = cc.root() / o["full"]["file"]
    grain = np.random.default_rng(1).normal(0, 22, (900, 1600, 3))

    def rough(extra) -> float:
        """How uneven the picture looks between their heads."""
        Image.fromarray(np.clip(np.float32([90, 120, 80]) + extra, 0, 255).astype("uint8")).save(f, quality=96)
        return float(np.asarray(_drawn(cc, c, o).crop((560, 120, 720, 380)).convert("L"), np.float32).std())
    assert rough(grain) < 3
    fine = 40.0 * (np.indices((900, 1600)).sum(0) // 12 % 2)[..., None]                    # sharp stripes are not grain
    assert rough(fine) > 12


# ------------------------------------------------------------------ the menu: every template with stand-ins

def test_the_menu_shows_every_template_with_stand_ins(cc, tp, monkeypatch):
    """"there should be stand ins for the guest and himeesh, like crash testing dummies and "TEXT GOES HERE" for text and a random
    stock image in the place of images". It works before there is any clip or photo."""
    from app import clip_covers_youtube as yt
    seen, real = [], yt.render
    monkeypatch.setattr(yt, "render", lambda c, o, s, st: seen.append((c, o, st)) or real(c, o, s, st))
    got = tp.samples(pick=lambda xs: xs[0])
    assert list(got) == ["prints", "quote", "full"]
    for (key, x), (c, o, st) in zip(got.items(), seen):
        im = Image.open(cc.root() / x["sample"])
        assert abs(im.width / im.height - 16 / 9) < 0.01 and im.width >= 900
        assert x["label"] == tp.TEMPLATES[key]["label"] and x["about"]
        assert tp.of(o) == key and tp.words_on(o) == ("Text goes here", "here", key == "quote")
        files = {v["file"] for v in st["photos"].values()} | {p["file"] for p in yt.pictures(c, o)}
        assert files and all(str(f).startswith(str(tp.STAND_INS)) for f in files), files
        assert len(yt.pictures(c, o)) == {"prints": 2, "quote": 0, "full": 1}[key]
    assert not cc.load()["clips"] and not cc.load()["photos"]                              # nothing of it ends up among the real things


def test_the_stock_picture_is_a_random_one_and_nothing_is_drawn_twice(cc, tp, monkeypatch):
    first = tp.samples(pick=lambda xs: xs[0])
    other = tp.samples(pick=lambda xs: xs[-1])
    assert first["full"]["sample"] != other["full"]["sample"] and first["prints"]["sample"] != other["prints"]["sample"]
    assert first["quote"]["sample"] == other["quote"]["sample"]                            # there is no picture on that one
    monkeypatch.setattr(cc, "render", lambda *a, **k: pytest.fail("drawn again"))
    assert tp.samples(pick=lambda xs: xs[0]) == first


def test_the_stand_ins_say_who_they_are(cc, tp):
    got = tp.samples(pick=lambda xs: xs[0])
    for key, spots in (("prints", 2), ("quote", 1), ("full", 2)):
        im = Image.open(cc.root() / got[key]["sample"]).resize((1280, 720))
        labels = [(x, y) for _, x, y in tp.labels(key)]
        assert len(labels) == spots
        for x, y in labels:
            assert _near(im, WHITE, (x - 40, y - 14, x + 40, y + 14), 30) > 700, (key, x, y)
    assert [t for t, _, _ in tp.labels("prints")] == ["GUEST", "HIMEESH"] and [t for t, _, _ in tp.labels("quote")] == ["GUEST"]


# ------------------------------------------------------------------ choosing one before the covers are made

SAID = "मैंने एक चीज नोटिस करी है"                                                          # in the stand-in transcriber's clip


def _ideas(cc, quote=None) -> dict:
    """A plan that has something for every template."""
    p = _plan(cc)
    for i, o in enumerate(p["options"], 1):
        o["left_picture"]["search"], o["right_picture"]["search"] = [f"left {i}"], [f"right {i}"]
        o["quote"] = quote or {"words": "I noticed one thing.", "accent": "one", "from": SAID}
        o["full_picture"] = {"show": f"string puppets in a row {i}", "articles": ["Puppet"], "search": [f"full {i}"], "who": "", "from": "x"}
    return p


@pytest.fixture()
def new_clip(cc, monkeypatch):
    """A clip nobody has made covers for yet, for YouTube only."""
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    cid = cc.load()["clips"][0]["id"]
    cc.set_makes(cid, "youtube")
    return cid


def test_a_clip_follows_the_page_until_it_has_a_template_of_its_own(cc, tp, new_clip):
    assert tp.for_clip(cc.get(new_clip)) == "prints"
    cc.set_settings(template="full")
    assert tp.for_clip(cc.get(new_clip)) == "full"
    tp.choose(new_clip, "quote")
    cc.set_settings(template="prints")
    assert tp.for_clip(cc.get(new_clip)) == "quote" and cc.load()["settings"]["template"] == "prints"
    for wrong in (lambda: cc.set_settings(template="poster"), lambda: tp.choose(new_clip, "poster")):
        with pytest.raises(cc.CoverProblem, match="template"):
            wrong()


@pytest.mark.parametrize("template, looked_for", [
    ("prints", {f"{s} {i}" for s in ("left", "right") for i in (1, 2, 3)}), ("quote", set()), ("full", {"full 1", "full 2", "full 3"})])
def test_new_covers_are_made_in_the_chosen_template(cc, tp, new_clip, monkeypatch, tmp_path, template, looked_for):
    searches = _online(monkeypatch, tmp_path, size=(1600, 900))
    fake = FakeClaude(cc, [_ideas(cc)])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.set_settings(template=template)
    cc.make(new_clip, background=False)
    c = cc.get(new_clip)
    assert c["status"] == "ready", c["message"]
    assert [tp.of(o) for o in c["options"]] == [template] * 3 and all(o["youtube_draft"] for o in c["options"])
    assert set(searches) == looked_for                                                     # only what this design shows is looked for
    assert bool(c["options"][0]["full"]) == (template == "full") and bool(c["options"][0]["left"]) == (template == "prints")
    plan = next(x for x in fake.asked if "You plan the covers" in x)
    assert f'"{tp.TEMPLATES[template]["label"]}" design' in plan and "full_picture" in plan and ('"quote"' in plan) == (template == "quote")
    if template == "quote":
        o = c["options"][0]
        assert (o["hook"], o["accent"], o["said"]) == ("I noticed one thing.", "one", {"words": "I noticed one thing.", "from": SAID})
        assert "No good picture" not in c["message"]
    # the clip keeps the template its covers were made in, whatever the page's choice is later
    cc.set_settings(template="prints" if template != "prints" else "full")
    assert tp.for_clip(cc.get(new_clip)) == template


def test_only_a_checked_line_earns_quote_marks(cc, tp, new_clip, monkeypatch):
    """Claude's plan can't declare its own headline a quote."""
    p = _ideas(cc)
    for o in p["options"]:
        o["said"] = {"words": o["hook"], "from": "I really said that", "own": True}
    p["options"][1]["quote"] = None
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [p, p, {"options": []}]))
    tp.choose(new_clip, "quote")
    cc.make(new_clip, background=False)
    o = cc.get(new_clip)["options"]
    assert tp.words_on(o[0]) == ("I noticed one thing.", "one", True) and tp.words_on(o[1]) == ("Putin's real plan", "plan", False)


def test_what_was_chosen_when_the_button_was_pressed_counts(cc, tp, new_clip, monkeypatch):
    """Writing down a long clip takes many minutes, and somebody may choose another template for the next clip meanwhile."""
    fake = FakeClaude(cc, [_ideas(cc)])

    def ask(folder, text):
        cc.set_settings(template="prints")
        return fake(folder, text)
    monkeypatch.setattr(cc, "_ask", ask)
    cc.set_settings(template="quote")
    cc.make(new_clip, background=False)
    assert [tp.of(o) for o in cc.get(new_clip)["options"]] == ["quote"] * 3


# ------------------------------------------------------------------ a quote is something the guest really said

@pytest.mark.parametrize("line, there", [
    ("मैंने एक चीज नोटिस करी है", True), ("एक चीज नोटिस", True), ("मैंने एक चीज़, नोटिस करी है!", True),
    ("My life, my decision", False), ("मैंने कल एक गाड़ी खरीदी थी", False), ("", False)])
def test_a_line_is_looked_up_in_what_is_said(tp, line, there):
    assert tp.was_said(line, "तो फाइनली 2027 इज ऑलमोस्ट हियर। मैंने एक चीज नोटिस करी है। हाँ") is there


def test_a_made_up_quote_goes_back_and_never_reaches_a_thumbnail(cc, tp, new_clip, monkeypatch):
    tp.choose(new_clip, "quote")
    made_up = {"words": "My life, my decision.", "accent": "decision.", "from": "my life my decision"}
    too_long = {"words": "I noticed one thing about you and me", "accent": "one", "from": SAID}
    fake = FakeClaude(cc, [_ideas(cc, made_up), _ideas(cc, too_long), {"options": [
        {"n": 1, "quote": {"words": "I noticed one thing.", "accent": "one", "from": SAID}}, {"n": 2, "quote": made_up}]}])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.make(new_clip, background=False)
    c = cc.get(new_clip)
    assert c["status"] == "ready", c["message"]
    back = next(x for x in fake.asked if "Your plan has these problems" in x)
    assert "Option 1: the quote" in back and "isn't in the transcript" in back
    assert tp.words_on(c["options"][0]) == ("I noticed one thing.", "one", True)           # found when asked for on its own
    assert [tp.words_on(o)[::2] for o in c["options"][1:]] == [("Putin's real plan", False), ("Nobody saw this", False)]   # not real: the headline
    assert "cover 2 and 3" in c["message"] and "Edit words" in c["message"]


def test_a_quote_keeps_the_word_rules(cc, tp):
    ok = {"words": "I noticed one thing.", "accent": "one", "from": SAID}
    assert tp.quote_of(ok, SAID) == ok
    assert tp.quote_of({**ok, "words": "“I noticed one thing.”"}, SAID) == ok              # the marks are drawn, not written
    assert tp.quote_of({**ok, "accent": "never"}, SAID)["accent"] == "thing."              # a main word that isn't in it: the last one
    for bad in ({**ok, "words": "Maine ek cheez notice kiya hai"}, {**ok, "words": "मैंने एक चीज"}, {**ok, "words": ""}, {**ok, "from": ""}, None, "x"):
        assert tp.quote_of(bad, SAID) is None, bad


def test_the_job_has_no_picture_step_when_no_picture_is_needed(cc, tp, new_clip, monkeypatch):
    from app import clip_covers_progress as progress
    begun = []
    monkeypatch.setattr(progress, "begin", lambda cid, steps, kind="", length=0: begun.append((steps, kind)))
    for template in ("quote", "full", "prints"):
        monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_ideas(cc)]))
        tp.choose(new_clip, template)
        cc.make(new_clip, background=False)
    assert [("pictures" in steps, kind) for steps, kind in begun] == [(False, "youtube-quote"), (True, "youtube-full"), (True, "youtube")]


def test_only_what_is_on_the_thumbnail_is_credited_and_named(cc, tp, new_clip, monkeypatch, tmp_path):
    _online(monkeypatch, tmp_path, size=(1600, 900))
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_ideas(cc)]))
    monkeypatch.setitem(cc.K4_SCALE, "youtube", 0.25)
    tp.choose(new_clip, "full")
    cc.make(new_clip, background=False)
    cc.save_covers(new_clip, [1])
    text = next(cc.final_dir().glob("*credits.txt")).read_text()
    assert text.count("A. Person") == 1 and "full 1" in text
    with cc._lock:
        st = cc.load()
        st["clips"][0]["options"][1]["template"] = "quote"
        cc.save(st)
    c = cc.save_covers(new_clip, [2])
    assert "Putins real plan" in c["options"][1]["saved"]["files"]["youtube"].replace("'", "")
    assert "Cover 2" not in next(cc.final_dir().glob("*credits.txt")).read_text()          # a quote has no picture to credit


# ------------------------------------------------------------------ changing the design of a finished thumbnail

@pytest.fixture()
def searches(cc, monkeypatch, tmp_path):
    return _online(monkeypatch, tmp_path, size=(1600, 900))


@pytest.fixture()
def made(cc, searches, monkeypatch, tmp_path, tmp_path_factory):
    """Three finished thumbnails in the template used so far, planned with something for every template."""
    def make(cc):
        _people(cc)
        _clip(cc)
        cc.check_inbox()
        cc.scan_photos()
        cid = cc.load()["clips"][0]["id"]
        cc.set_makes(cid, "youtube")
        monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_ideas(cc)]))
        cc.make(cid, background=False)
        assert cc.get(cid)["status"] == "ready", cc.get(cid)["message"]
        return cid
    cid = prepared(cc, tmp_path, tmp_path_factory, "every template", make)
    searches.clear()
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, []))
    return cid


KEPT = ("hook", "accent", "own_words", "guest_photo", "host_photo", "left", "right", "arrow", "colours", "box", "wanted")


def _look(cc, o) -> Image.Image:
    return Image.open(cc.root() / o["youtube_draft"]).copy()


def test_one_thumbnail_changes_its_design_and_goes_back(cc, tp, made, searches, monkeypatch):
    fake = FakeClaude(cc, [{"from": ""}])                                                  # asked once: does the guest say this?
    monkeypatch.setattr(cc, "_ask", fake)
    before = cc.get(made)["options"]
    first = _look(cc, before[1])
    c = tp.change(made, 2, "quote", background=False)
    assert c["status"] == "ready" and [tp.of(o) for o in c["options"]] == ["prints", "quote", "prints"]
    assert _changed(first, _look(cc, c["options"][1])) and c["options"][0] == before[0] and c["options"][2] == before[2]
    assert {f: c["options"][1].get(f) for f in KEPT} == {f: before[1].get(f) for f in KEPT}
    back = tp.change(made, 2, "prints", background=False)["options"][1]
    assert _changed(first, _look(cc, back)) is None and not searches                       # exactly as it was, and nothing looked for
    assert cc.get(made)["message"] == 'Cover 2 is now in the "Two photos" template, with the same words.'
    assert tp.of(tp.change(made, 2, "quote", background=False)["options"][1]) == "quote" and len(fake.asked) == 1


def test_changing_the_template_never_changes_the_text(cc, tp, made, monkeypatch):
    """Shashank, 2026-12-23, after a headline became one of the guest's quotes: "When i change the template on a thumbnail THE TEXT
    REMAINS THE SAME, fix it"."""
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": SAID}, {"from": ""}]))
    cc.set_words(made, 3, "She walked away", "away")
    text = [(o["hook"], o["accent"]) for o in cc.get(made)["options"]]
    for n, marks in ((1, True), (3, False)):                                               # one the guest says, one the editor typed
        for template in ("quote", "full", "prints", "quote"):
            o = cc._opt(tp.change(made, n, template, background=False), n)
            assert tp.words_on(o) == (*text[n - 1], template == "quote" and marks), (n, template)
            assert (o["hook"], o["accent"]) == text[n - 1]


def test_the_text_of_a_quote_stays_too(cc, tp, new_clip, monkeypatch, tmp_path):
    _online(monkeypatch, tmp_path, size=(1600, 900))
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_ideas(cc)]))
    tp.choose(new_clip, "quote")
    cc.make(new_clip, background=False)
    for template in ("full", "prints", "quote"):
        o = tp.change(new_clip, 1, template, background=False)["options"][0]
        assert tp.words_on(o) == ("I noticed one thing.", "one", template == "quote")


def test_the_page_says_when_it_is_not_a_real_quote(cc, tp, made, monkeypatch):
    fake = FakeClaude(cc, [{"from": "मैंने कल एक गाड़ी खरीदी थी"}, {"from": SAID}])
    monkeypatch.setattr(cc, "_ask", fake)
    c = tp.change(made, 1, "quote", background=False)                                       # Claude names a line nobody says: not taken
    assert c["message"] == ('Cover 1 is now in the "One quote" template, with the same words. They stand in quote marks, but Dean Graziosi '
                            "doesn't say exactly this in the clip.")
    assert c["options"][0]["hook"] in fake.asked[0] and "Dean Graziosi" in fake.asked[0]
    c = tp.change(made, 2, "quote", background=False)
    assert c["message"] == 'Cover 2 is now in the "One quote" template, with the same words.' and tp.words_on(c["options"][1])[2]
    monkeypatch.setattr(cc, "_ask", lambda *a: (_ for _ in ()).throw(cc.CoverProblem("Claude can't be reached.")))
    c = tp.change(made, 3, "quote", background=False)                                       # the design changes all the same
    assert tp.of(c["options"][2]) == "quote" and not tp.words_on(c["options"][2])[2] and "couldn't check" in c["message"]


def test_the_picture_is_looked_for_when_a_thumbnail_needs_it_and_only_once(cc, tp, made, searches):
    c = tp.change(made, 1, "full", background=False)
    o = c["options"][0]
    assert searches == ["full 1"] and o["full"]["show"] == "string puppets in a row 1" and tp.of(o) == "full"
    assert c["status"] == "ready" and not c.get("editing") and c["message"] == 'Cover 1 is now in the "Full picture" template, with the same words.'
    tp.change(made, 1, "prints", background=False)
    assert tp.change(made, 1, "full", background=False)["options"][0]["full"] == o["full"] and searches == ["full 1"]


def test_a_cover_from_before_the_templates_asks_claude_for_what_it_needs(cc, tp, made, searches, monkeypatch):
    st = cc.load()
    for o in st["clips"][0]["options"]:                                                    # as they were saved until now
        for f in ("template", "said", "full"):
            o.pop(f)
        o["wanted"].pop("full")
    cc.save(st)
    fake = FakeClaude(cc, [{"options": [{"n": 2, "full_picture": {"show": "a row of puppets", "articles": ["Puppet"], "search": ["puppets"], "who": ""}}]}])
    monkeypatch.setattr(cc, "_ask", fake)
    text = st["clips"][0]["options"][1]["hook"]
    c = tp.change(made, 2, "full", background=False)
    assert '"Full picture" design' in fake.asked[0] and "Thumbnail 2, " in fake.asked[0] and "Thumbnail 1, " not in fake.asked[0]
    assert c["options"][1]["hook"] == text
    assert c["options"][1]["full"]["show"] == "a row of puppets" and searches == ["puppets"]
    assert "chess piece" in fake.asked[0] and "hourglass" in fake.asked[0]                  # worn-out symbols he turned down before


def test_when_nothing_good_is_found_it_changes_all_the_same_and_says_so(cc, tp, made, monkeypatch):
    fake = FakeClaude(cc, [])
    fake.reject_all = True
    monkeypatch.setattr(cc, "_ask", fake)
    c = tp.change(made, 3, "full", background=False)
    assert tp.of(c["options"][2]) == "full" and c["options"][2]["full"] is None and c["options"][2]["youtube_draft"]
    assert "No good picture was found for cover 3" in c["message"] and "Use my own" in c["message"]


def test_a_change_of_design_that_fails_leaves_the_thumbnail_as_it_was(cc, tp, made, monkeypatch):
    before = cc.get(made)
    monkeypatch.setattr(tp, "fill", lambda *a, **k: 1 / 0)
    from app import clip_covers_story as story
    monkeypatch.setattr(story, "look", lambda *a, **k: 1 / 0)
    c = tp.change(made, 1, "full", background=False)
    assert c["status"] == before["status"] and c["options"] == before["options"] and "wasn't finished" in c["message"]


def test_a_design_is_only_changed_when_it_can_be(cc, tp, made, monkeypatch):
    with pytest.raises(cc.CoverProblem, match="template"):
        tp.change(made, 1, "poster")
    monkeypatch.setattr(cc, "draw_option", lambda *a, **k: pytest.fail("nothing changed, so nothing is drawn"))
    assert tp.change(made, 1, "prints", background=False)["options"] == cc.get(made)["options"]
    st = cc.load()
    st["clips"][0]["makes"] = "reel"
    cc.save(st)
    with pytest.raises(cc.CoverProblem, match="YouTube"):
        tp.change(made, 1, "quote")


def test_the_picture_behind_them_can_be_the_next_one_or_the_editors_own(cc, tp, made):
    import io
    from app import clip_covers_story as story
    first = tp.change(made, 1, "full", background=False)["options"][0]["full"]
    second = story.swap(made, 1, "full")["options"][0]["full"]
    assert second["file"] != first["file"]
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1350), (200, 40, 160)).save(buf, "JPEG")
    o = story.put(made, 1, "full", buf.getvalue(), "my picture.jpg")["options"][0]
    r, g, b = _look(cc, o).getpixel((640, 240))
    assert o["full"]["source"] == "own" and r > 120 and g < 80
    assert o["left"] and o["right"]                                                        # the other design's pictures stay


def test_words_typed_on_a_quote_are_the_editors_quote(cc, tp, made, monkeypatch):
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": ""}]))
    tp.change(made, 2, "quote", background=False)
    c = cc.set_words(made, 2, "I walked away.", "away")
    assert tp.words_on(c["options"][1]) == ("I walked away.", "away", True)
    c = tp.change(made, 2, "prints", background=False)
    assert tp.words_on(c["options"][1]) == ("I walked away.", "away", False)                # the same text in the other design
    # new covers keep what was typed; the others get real quotes
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_ideas(cc)]))
    tp.choose(made, "quote")
    cc.make(made, background=False)
    assert [tp.words_on(o) for o in cc.get(made)["options"]] == [
        ("I noticed one thing.", "one", True), ("I walked away.", "away", True), ("I noticed one thing.", "one", True)]
    for nothing in ("", '""', "..."):
        with pytest.raises(cc.CoverProblem, match="empty"):
            cc.set_words(made, 1, nothing)


def test_a_clip_switched_to_youtube_gets_the_pictures_of_the_covers_it_has(cc, tp, made, searches, monkeypatch):
    """Its covers were made in one template; the choice for the next ones may be another by now."""
    st = cc.load()
    c = st["clips"][0]
    c["makes"], c["backdrop"]["looked"], c["backdrop"]["support"] = "reel", ["instagram"], []
    for o in c["options"]:
        o.update(left=None, right=None, youtube_draft=None)
    cc.save(st)
    tp.choose(made, "full")
    c = cc.set_makes(made, "youtube", background=False)
    assert c["status"] == "ready" and all(o["left"] and o["right"] and tp.of(o) == "prints" for o in c["options"])
    assert set(searches) == {f"{s} {i}" for s in ("left", "right") for i in (1, 2, 3)}


# ------------------------------------------------------------------ asking for it in words

def test_a_cover_number_may_come_back_as_text(cc, tp, made, monkeypatch):
    fake = Says(cc, {"changes": [{"n": "2", "what": "template", "template": "quote"}]})
    fake.plans = [{"from": ""}]
    monkeypatch.setattr(cc, "_ask", fake)
    cc.ask_for_changes(made, "make the second one a quote", background=False)
    assert [tp.of(o) for o in cc.get(made)["options"]] == ["prints", "quote", "prints"]


def test_the_editor_can_ask_for_a_template_in_words(cc, tp, made, searches, monkeypatch):
    before = cc.get(made)["options"]
    fake = Says(cc, {"changes": [{"n": 2, "what": "template", "template": "quote"}, {"n": 3, "what": "template", "template": "full"}]})
    fake.plans = [{"from": SAID}]
    monkeypatch.setattr(cc, "_ask", fake)
    cc.ask_for_changes(made, "second one as a quote, third with one big picture behind", background=False)
    c = cc.get(made)
    assert [tp.of(o) for o in c["options"]] == ["prints", "quote", "full"] and c["options"][0] == before[0]
    assert c["message"] == "Changed on cover 2: the template; cover 3: the template. Everything else is as it was."
    assert searches == ["full 3"] and c["options"][2]["full"]
    assert "full (Full picture" in fake.asked[0] and "quote (One quote" in fake.asked[0]
    told = json.loads((fake.folder / "covers.json").read_text())["covers"]
    assert [x["template"] for x in told] == ["prints"] * 3
    assert [o["hook"] for o in c["options"]] == [o["hook"] for o in before] and tp.words_on(c["options"][1])[2]      # the same text on all three


def test_other_words_on_a_quote_are_another_real_quote(cc, tp, made, monkeypatch):
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": ""}]))
    tp.change(made, 2, "quote", background=False)
    hook = cc.get(made)["options"][1]["hook"]
    fake = Says(cc, {"changes": [{"n": 2, "what": "words", "hook": "Finally, almost 2027", "accent": "2027", "from": "फाइनली 2027 इज ऑलमोस्ट हियर"}]},
                {"changes": [{"n": 2, "what": "words", "hook": "I never said this", "accent": "never", "from": "I never said this"}]},
                {"changes": [{"n": 2, "what": "words", "hook": "Fear is a liar", "accent": "liar"}]})
    monkeypatch.setattr(cc, "_ask", fake)
    cc.ask_for_changes(made, "use another line of hers", 2, background=False)
    o = cc.get(made)["options"][1]
    assert tp.words_on(o) == ("Finally, almost 2027", "2027", True)
    told = json.loads((fake.folder / "covers.json").read_text())["covers"][1]
    assert told["words"] == hook and told["template"] == "quote"
    cc.ask_for_changes(made, "something about lying", 2, background=False)                          # nobody says that in the clip
    c = cc.get(made)
    assert tp.words_on(c["options"][1])[0] == "Finally, almost 2027" and "Not done" in c["message"] and "I never said this" in c["message"]
    cc.ask_for_changes(made, 'write "Fear is a liar" on it', 2, background=False)                   # the editor's own words are the editor's
    o = cc.get(made)["options"][1]
    assert tp.words_on(o) == ("Fear is a liar", "liar", True) and o["own_words"]


def test_the_picture_behind_them_can_be_asked_for_in_words(cc, tp, made, searches, monkeypatch):
    tp.change(made, 1, "full", background=False)
    before = cc.get(made)["options"][0]
    searches.clear()
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [
        {"n": 1, "what": "full_picture", "show": "a red boxing glove", "articles": ["Boxing glove"], "search": ["boxing glove"], "who": ""}]}))
    cc.ask_for_changes(made, "put a boxing glove behind them", 1, background=False)
    c = cc.get(made)
    assert c["options"][0]["full"]["show"] == "a red boxing glove" and searches == ["boxing glove"]
    assert c["options"][0]["left"] == before["left"] and "cover 1: the picture behind them" in c["message"]


# ------------------------------------------------------------------ the page

def test_the_page_is_told_what_each_thumbnail_shows(cc, tp, made, monkeypatch):
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": SAID}]))
    tp.change(made, 2, "quote", background=False)
    tp.change(made, 3, "full", background=False)
    d = cc.status()
    assert d["templates"] == tp.TEMPLATES and d["settings"]["template"] == "prints"
    c = d["clips"][0]
    assert c["next_template"] == "prints" and [o["template"] for o in c["options"]] == ["prints", "quote", "full"]
    assert c["options"][1]["says"] == {"quote": True, "from": SAID, "checked": True}
    assert c["options"][0]["says"] == {"quote": False, "from": "", "checked": False}
    assert c["options"][2]["full_found"] == 2 and c["options"][0]["full_found"] == 0


def test_the_pages_routes(cc, tp, made, monkeypatch, tmp_path):
    monkeypatch.setenv("PB_RUNS_DIR", str(tmp_path / "runs"))
    from fastapi.testclient import TestClient
    from app.main import app
    api = TestClient(app)
    menu = api.get("/api/clip-covers/templates").json()
    assert list(menu) == ["prints", "quote", "full"]
    assert all(api.get("/api/clip-covers/file", params={"path": x["sample"]}).headers["content-type"] == "image/jpeg" for x in menu.values())
    assert api.post("/api/clip-covers/settings", json={"template": "full"}).json()["settings"]["template"] == "full"
    assert api.post(f"/api/clip-covers/{made}/template", json={"template": "quote"}).json()["template"] == "quote"
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": ""}]))
    assert api.post(f"/api/clip-covers/{made}/2/template", json={"template": "quote"}).json()["status"] == "working"
    for _ in range(200):
        if cc.get(made)["status"] != "working":
            break
        time.sleep(0.05)
    assert [tp.of(o) for o in cc.get(made)["options"]] == ["prints", "quote", "prints"]
    for url in ("settings", f"{made}/template", f"{made}/2/template"):
        r = api.post(f"/api/clip-covers/{url}", json={"template": "poster"})
        assert r.status_code == 400 and "One quote" in r.json()["detail"]


# ------------------------------------------------------------------ saving

def test_each_template_is_saved_in_a_file_of_its_own(cc, tp, made, monkeypatch):
    """With the same text in every template, downloading the second one would have replaced the first in Final Covers."""
    monkeypatch.setitem(cc.K4_SCALE, "youtube", 0.25)
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": ""}]))
    files = {}
    for template in ("prints", "full", "quote"):
        tp.change(made, 1, template, background=False)
        files[template] = cc.save_covers(made, [1])["options"][0]["saved"]["files"]["youtube"]
    assert len(set(files.values())) == 3 and all((cc.root() / f).is_file() for f in files.values())
    assert files["prints"].endswith("(4K).jpg") and "Full picture" in files["full"] and "One quote" in files["quote"]
    text = next(cc.final_dir().glob("*credits.txt")).read_text()
    assert text.count("A. Person") == 3 and "(Full picture)" in text and "One quote" not in text      # two prints and one large picture
    # what is thrown away needs no credit any more; the page still hands over the version it shows
    (cc.root() / files["full"]).unlink()
    assert cc.download(made, 1)[1] == cc.root() / files["quote"]
    cc.save_covers(made, [2])
    assert "(Full picture)" not in next(cc.final_dir().glob("*credits.txt")).read_text()


def test_a_cover_saved_before_this_keeps_its_credits(cc, tp, made, monkeypatch):
    monkeypatch.setitem(cc.K4_SCALE, "youtube", 0.25)
    cc.save_covers(made, [1])
    st = cc.load()
    st["clips"][0].pop("credited")                                                         # as it was saved until now
    cc.save(st)
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [{"from": ""}]))
    tp.change(made, 1, "quote", background=False)
    cc.save_covers(made, [1])
    assert next(cc.final_dir().glob("*credits.txt")).read_text().count("A. Person") == 2


# ------------------------------------------------------------------ two photos only for a change, and what everybody knows

def test_two_photos_only_for_a_transformation(cc, tp, monkeypatch, tmp_path):
    """Shashank, 2026-12-28: "We need to make sure this template is ONLY used in texts that show transformation of some kind"."""
    _online(monkeypatch, tmp_path)
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    p = _plan(cc)
    big = {"show": "a big red radio", "articles": ["Radio"], "search": ["radio"], "who": "", "from": "x"}
    for i, o in enumerate(p["options"]):
        o.update(story="old to new" if i == 1 else "two sides", full_picture=big)
    fake = FakeClaude(cc, [p])
    monkeypatch.setattr(cc, "_ask", fake)
    cid = cc.load()["clips"][0]["id"]
    cc.set_makes(cid, "youtube")
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert [tp.of(o) for o in c["options"]] == ["full", "prints", "full"]
    assert [[s for s in ("left", "right", "full") if o[s]] for o in c["options"]] == [["full"], ["left", "right"], ["full"]]
    judge = next(t for t in fake.asked if "A viewer who knows nothing" in t)
    assert 'For a "Two photos" thumbnail' in judge and 'For a "Full picture" thumbnail' in judge
    # the editor can still choose it by hand, and is told

    cc.draw_option(cid, 1, {"template": "prints"})
    assert "meant for texts that show a change" in tp._done(cid, 1, "ready", []) and "meant for" not in tp._done(cid, 2, "ready", [])


def test_a_known_person_can_be_the_full_picture_but_never_ai(cc, tp, monkeypatch):
    from app import clip_covers_story as story
    assert story.wanted({"show": "Chris Martin singing", "who": "Chris Martin", "scene": "Chris Martin on a stage"})["scene"] == ""
    here = ("Sharry Mann", "Himeesh")
    lamp = {"id": "1-full-aa", "show": "a lamp", "who": "", "scene": "a lamp", "wide": True}
    new = story._instead(lamp, {"show": "Chris Martin singing", "who": "Chris Martin", "articles": ["Chris Martin"], "search": []}, here, False)
    assert new["who"] == "Chris Martin" and new["scene"] == ""
    assert story._instead(lamp, {"show": "a singer", "who": "Sharry Mann", "articles": ["x"], "search": []}, here, False)["who"] == ""
    monkeypatch.setattr(story, "_made", lambda *a: pytest.fail("AI never draws a real person"))
    monkeypatch.setattr(story, "_photographs", lambda *a: [])
    monkeypatch.setattr(story, "_check", lambda need, found, d, suggest="": ({}, {}))
    assert story.look([new], cc.root() / "work" / "t", here) == {"1-full-aa": []}


def test_a_known_person_may_be_on_an_upright_photo(cc, monkeypatch, tmp_path):
    """Every good free photo of Shah Rukh Khan is upright, so an AI trophy stood there instead (clip 9)."""
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path, size=(1280, 1700))
    p = {"id": "1-full-aa", "show": "a star singing", "articles": ["Singer"], "search": ["singer"], "wide": True, "from": ""}
    d = cc.root() / "work" / "t"
    d.mkdir(parents=True)
    assert story._photographs({**p, "who": "A Star"}, d, story._Free()) and not story._photographs({**p, "who": ""}, d, story._Free())
