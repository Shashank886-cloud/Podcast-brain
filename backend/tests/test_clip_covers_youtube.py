"""The YouTube thumbnail by the designer's master prompt (app/clip_covers_master_prompt.md, sent by Shashank on 2026-12-22):
the look (clip_covers_youtube.py), the two pictures at the bottom (clip_covers_story.py) and changes that touch only what
was asked (clip_covers_edits.py). Same tiny workspace and canned Claude as test_clip_covers.py; nothing goes online."""
import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

from test_clip_covers import FakeClaude, _clip, _people, _plan, cc, prepared, ready  # noqa: F401 - cc and ready are fixtures


def _pic(path: Path, colour, size=(900, 700)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def _changed(a: Image.Image, b: Image.Image):
    """The box around every pixel that differs."""
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()


def _with_pictures(cc, o: dict, **more) -> dict:
    d = cc.root() / "work" / "t"
    left, right = _pic(d / "l.jpg", (40, 90, 160)), _pic(d / "r.jpg", (60, 140, 70))
    return {**o, "left": {"file": cc._rel(left), "credit": {}, "source": "own"},
            "right": {"file": cc._rel(right), "credit": {}, "source": "own"}, **more}


class Says(FakeClaude):
    """FakeClaude that also answers the editor's requests with canned changes."""

    def __init__(self, cc, *replies):
        super().__init__(cc, [])
        self.replies = list(replies)

    def __call__(self, folder: Path, text: str) -> str:
        if "You carry out the editor's changes" in text:
            self.asked.append(text)
            self.folder = folder
            r = self.replies.pop(0)
            return "```json\n" + json.dumps(r) + "\n```"
        return super().__call__(folder, text)


# ------------------------------------------------------------------ the prompt itself

def test_the_designers_prompt_is_kept_whole_and_goes_to_claude(cc, ready):
    text = cc.MASTER.read_text(encoding="utf-8")
    for line in ("ROLE: SENIOR YOUTUBE THUMBNAIL DESIGNER & CREATIVE DIRECTOR", "BLACK + DEEP RED",
                 "NEVER redesign the entire thumbnail when I request a small modification.",
                 "Never change my supplied headline without permission.", "10. COMMUNICATION RULES",
                 "Composition consistency + facial accuracy + realistic image compositing + strong storytelling = the final goal."):
        assert line in text, line
    assert (cc.root() / "work" / ready / "plan" / "master_prompt.md").read_text(encoding="utf-8") == text
    assert "master_prompt.md" in cc.PLAN_PROMPT and "ONE word" in cc.PLAN_PROMPT


# ------------------------------------------------------------------ the look

def test_guest_left_host_right_same_size_and_nobody_moves_the_other(cc, ready):
    from app import clip_covers_youtube as yt
    st = cc.load()
    for v in st["photos"].values():
        v["face"] = (0.36, 0.2, 0.27, 0.25)
    dean = [k for k, v in st["photos"].items() if v["person"] == "Dean Graziosi"]
    him = [k for k, v in st["photos"].items() if v["person"] == "Himeesh"]
    g, h = yt._place(st, dean[0], "guest"), yt._place(st, him[0], "host")
    assert g["cx"] < 400 < 880 < h["cx"]
    for p, k in ((g, dean[0]), (h, him[0])):
        face = st["photos"][k]["face"][3] * p["lay"]["a"].height * p["r"]
        assert face == pytest.approx(yt.FACE_H)                       # both faces always the same size
    # another guest photo leaves Himeesh's half of the picture exactly as it was
    c, o = cc.get(ready), cc.get(ready)["options"][0]
    a = cc.render(c, {**o, "guest_photo": dean[0]}, 0.5, st, "youtube")
    b = cc.render(c, {**o, "guest_photo": dean[1]}, 0.5, st, "youtube")
    box = _changed(a, b)
    assert box and box[2] <= 430                                      # nothing past the blend in the middle


def test_youtube_shows_both_even_when_the_reel_shows_the_guest_alone(cc, ready, monkeypatch):
    from app import clip_covers_youtube as yt
    o = dict(next(o for o in cc.get(ready)["options"] if o["layout"] == "solo"), host_photo="")
    placed, real = {}, yt._place
    monkeypatch.setattr(yt, "_place", lambda st, key, who: placed.update({who: key}) or real(st, key, who))
    cc.render(cc.get(ready), o, 0.5, fmt="youtube")
    people = {who: cc.load()["photos"][k]["person"] for who, k in placed.items()}
    assert people == {"guest": "Dean Graziosi", "host": "Himeesh"}


def test_new_words_change_only_the_words(cc, ready):
    """The prompt: "Change only the text" keeps every other element. Everything has a fixed place of its own."""
    from app import clip_covers_youtube as yt
    c = cc.get(ready)
    o = _with_pictures(cc, c["options"][0])
    a = cc.render(c, {**o, "hook": "World War 3?", "accent": "3?"}, 1.0, fmt="youtube")
    b = cc.render(c, {**o, "hook": "I became a star", "accent": "star"}, 1.0, fmt="youtube")
    x0, y0, x1, y1 = _changed(a, b)
    half = yt.WORDS["maxw"] / 2
    assert x0 >= yt.WORDS["cx"] - half - 2 and x1 <= yt.WORDS["cx"] + half + 2
    assert y0 >= yt.WORDS["y0"] - 1 and y1 <= yt.WORDS["y1"] + yt.UNDER             # the words and the stroke under them


def test_the_words_never_leave_their_own_place(cc):
    """A two-letter payoff wants to be huge, and once ran into the pictures below it."""
    from app import clip_covers_youtube as yt
    w = yt.WORDS
    for hook, accent in (("World War 3?", "3?"), ("Why?", "Why?"), ("I became a star", "star"), ("Is it ok now?", "ok"),
                         ("Unbelievable transformations", "transformations"), ("He finally said everything", "everything")):
        for colours, look in yt.COLOURS.items():
            for boxed in yt.BOXES:
                im = Image.new("RGB", (1280, 720), look["wall"] or (30, 30, 32))
                rep, box = yt._headline(im, hook, accent, colours, 1.0, boxed)
                assert box[0] >= w["cx"] - w["maxw"] / 2 - 2 and box[2] <= w["cx"] + w["maxw"] / 2 + 2, (hook, colours, boxed, box)
                assert box[1] >= w["y0"] - 1 and box[3] <= w["y1"] + 1, (hook, colours, boxed, box)
                assert all(rep[k]["ok"] for k in ("leading", "alignment", "contrast", "hierarchy")), (hook, colours, boxed, rep)
                json.dumps(rep)      # it is saved with the cover: plain numbers only (black words once broke this)


def test_a_lone_a_joins_the_payoff_and_a_short_payoff_stays_in_proportion(cc):
    """Both from the first real clip: "A / PIZZA / SHOP SONG?" and a HIT whose block ran into the guest's shoulder."""
    from app import clip_covers_youtube as yt

    def words(hook, accent):
        im = Image.new("RGB", (1280, 720), (30, 30, 32))
        return yt._headline(im, hook, accent, "white-red", 1.0), im
    (_, joined), a = words("A pizza shop song?", "pizza")
    (_, plain), b = words("A pizza shop song?", "A pizza")
    assert joined == plain and a.tobytes() == b.tobytes()
    rep, box = words("Rejected, then a hit", "hit")[0]
    tall = int(rep["hierarchy"]["note"].split()[1])
    assert yt.CAPS["payoff"] * 0.9 < tall <= yt.CAPS["payoff"] * 1.02 and box[3] - box[1] < yt.WORDS["y1"] - yt.WORDS["y0"] + 2
    # a long payoff is drawn narrower rather than smaller, so it stays large ("MANIFESTATION" in Shashank's example)
    long = int(words("The real power of manifestation", "manifestation")[0][0]["hierarchy"]["note"].split()[1])
    assert long > 90


def test_a_new_bottom_picture_changes_only_its_own_place(cc, ready):
    from app import clip_covers_youtube as yt
    c = cc.get(ready)
    o = _with_pictures(cc, c["options"][0], arrow=False)
    other = _pic(cc.root() / "work" / "t" / "l2.jpg", (200, 60, 30))
    a = cc.render(c, o, 1.0, fmt="youtube")
    new = {**o, "left": {"file": cc._rel(other), "credit": {}, "source": "own"}}
    b = cc.render(c, new, 1.0, fmt="youtube")
    box, place = _changed(a, b), yt.card_boxes(2)[0]
    assert box[0] >= place[0] - 1 and box[1] >= place[1] - 1 and box[2] <= place[2] + 1 and box[3] <= place[3] + 1
    # the picture itself is not recoloured or redrawn
    mid = tuple(round(v) for v in ((place[0] + place[2]) / 2, (place[1] + place[3]) / 2))
    assert all(abs(p - q) <= 4 for p, q in zip(b.getpixel(mid), (200, 60, 30)))
    # with an arrow it is the "before" of a change: the same picture in black and white
    r, g, bl = cc.render(c, {**new, "arrow": True}, 1.0, fmt="youtube").getpixel(mid)
    assert abs(r - g) <= 2 and abs(g - bl) <= 2 and 60 < r < 140


def test_the_three_colour_choices_are_the_prompts_and_all_read(cc, ready):
    from app import clip_covers_youtube as yt
    c = cc.get(ready)
    o = _with_pictures(cc, c["options"][0], hook="They never leave", accent="never")
    assert set(yt.COLOURS) == {"white-red", "black-red", "black-white"} and yt.DEFAULT_COLOURS == "white-red"
    for name in yt.COLOURS:
        im, rep = cc.render_checked(c, {**o, "colours": name}, 1.0, fmt="youtube")
        assert all(v["ok"] for v in rep.values()), (name, rep)
        middle = list(im.crop((400, 40, 900, 400)).getdata())
        reds = sum(1 for r, g, b in middle if r > 140 and g < 50 and b < 60)
        assert (reds > 3000) == ("red" in name), (name, reds)
    # the reel cover keeps its topic colour whatever the YouTube words use
    a = cc.render(c, {**o, "colours": "white-red"}, 0.5, fmt="instagram")
    b = cc.render(c, {**o, "colours": "black-white"}, 0.5, fmt="instagram")
    assert _changed(a, b) is None


def test_the_frame_the_name_and_the_logo_stay(cc, ready):
    c = cc.get(ready)
    im = cc.render(c, c["options"][0], 1.0, fmt="youtube")
    assert im.size == (1280, 720)
    r, g, b = im.getpixel((3, 360))
    assert r > 200 and g > 150 and b < 90                             # the yellow frame, at the very edge
    # Shashank, 2026-12-29: the logo in a circle on Himeesh's side, "at the same level of where the guest name is", and the name under the guest
    import numpy as np
    a = np.asarray(im.convert("RGB"), int)
    name = np.argwhere((abs(a[600:712, 12:480] - (240, 192, 47)) < 14).all(-1))
    disc = np.argwhere((a[600:712, 1020:1140] > 245).all(-1))
    top, foot = name[:, 0].min(), name[:, 0].max()
    assert len(name) > 3000 and len(disc) > 1000
    assert abs((top + foot) / 2 - (disc[:, 0].min() + disc[:, 0].max()) / 2) <= 2
    assert 1020 + disc[:, 1].max() < 1118                                     # clear of the video's length, which YouTube puts in the corner
    logo = cc.hm_mark(60)
    assert logo.mode == "RGBA" and logo.height == 60 and 90 < logo.width < 120 and logo.getbbox()
    assert cc.three_lines("I became a star by accident", "star") == ("I became a", "star", "by accident")
    assert cc.three_lines("Who was she proving?", "proving") == ("Who was she", "proving?", "")


def test_the_reels_font_picker_does_not_touch_youtube(cc, ready):
    c, st = cc.get(ready), cc.load()
    o = dict(c["options"][0], hook="I lost my 20s", accent="20s")
    a = cc.render(c, o, 0.5, {**st, "settings": {**st["settings"], "typeface": "inter"}}, "youtube")
    b = cc.render(c, o, 0.5, {**st, "settings": {**st["settings"], "typeface": "manrope"}}, "youtube")
    assert _changed(a, b) is None


def test_words_that_touch_a_face_fail_the_spacing_check(cc, ready, monkeypatch):
    from app import clip_covers_youtube as yt
    c = cc.get(ready)
    assert cc.render_checked(c, c["options"][0], 1.0, fmt="youtube")[1]["spacing"]["ok"]
    real = yt._place
    monkeypatch.setattr(yt, "_place", lambda st, k, who: {**real(st, k, who), "edge": 700 if who == "guest" else 1000})
    rep = cc.render_checked(c, c["options"][0], 1.0, fmt="youtube")[1]
    assert not rep["spacing"]["ok"] and "the guest" in rep["spacing"]["note"] and "Himeesh" not in rep["spacing"]["note"]


def test_photos_with_the_whole_head_and_a_large_face_come_first(cc):
    base = {"person": "H", "expression": "serious", "talking": False, "facing": "picture-left", "gaze": "off camera left",
            "face": [0, 0, 1, 1]}
    st = {"photos": {"cut": {**base, "file": "a", "head_cut": True, "face_px": 500}, "small": {**base, "file": "b", "face_px": 200},
                     "good": {**base, "file": "c", "face_px": 500, "head_cut": False}}}
    assert cc.ordered_photos("H", "serious", st, "host") == ["good", "small", "cut"]


# ------------------------------------------------------------------ the story and its pictures

def test_a_plan_says_which_story_and_which_two_pictures(cc, ready):
    from app import clip_covers_story as story
    st = cc.load()
    good = _plan(cc)
    assert not cc.check_plan(good, st)
    bad = json.loads(json.dumps(good))
    bad["options"][0]["story"] = "epic journey"
    bad["options"][1]["left_picture"] = {"show": "", "articles": []}
    probs = cc.check_plan(bad, st)
    assert any("Option 1: story must be one of" in p for p in probs) and any("Option 2: left_picture" in p for p in probs)
    for o in bad["options"]:
        story.tidy(o)
    assert bad["options"][0]["story"] == "two sides" and bad["options"][1]["left_picture"] is None
    # an arrow means "this turned into that": only for a story that is a change
    bd = {"scene": [], "famous": [], "support": []}
    assert cc._story_of({"story": "failure to success"}, 1, bd)["arrow"] and not cc._story_of({"story": "two sides"}, 1, bd)["arrow"]


def test_a_plan_with_no_story_after_one_more_try_still_makes_covers(cc, monkeypatch):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    p = _plan(cc)
    for o in p["options"]:
        o.pop("story"), o.pop("left_picture"), o.pop("right_picture")
    fake = FakeClaude(cc, [p] * 4)
    monkeypatch.setattr(cc, "_ask", fake)
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert all(o["story"] == "two sides" and not o["left"] and not o["right"] for o in c["options"])


def _online(monkeypatch, tmp_path, per_search=2, size=(1200, 900)):
    """Commons finds pictures; each is a file of its own."""
    from app import reel_broll
    searches = []

    def commons(q, want="video", fetch=None):
        assert want == "image" and "-drawing" in q             # photographs are asked for
        q = q.split(" -")[0]
        searches.append(q)
        return [{"source": "commons", "url": f"https://example.org/{q.replace(' ', '-')}-{i}.jpg", "type": "image",
                 "credit": {"title": q, "author": "A. Person", "license": "CC BY 4.0", "url": f"https://example.org/{q}-{i}"}}
                for i in range(per_search)]

    def download(url, dest):
        Image.new("RGB", size, (sum(url.encode()) % 200, 90, 90)).save(dest, "JPEG")
    monkeypatch.setattr(reel_broll, "from_commons", commons)
    monkeypatch.setattr(reel_broll, "_download", download)
    return searches


def test_real_photographs_first_and_every_one_is_looked_at(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story, tools
    searches = _online(monkeypatch, tmp_path)
    made = []
    monkeypatch.setattr(tools, "switched_on", lambda use: ["imagen"] if use == "ai_image" else [])
    monkeypatch.setattr(tools, "make_image", lambda *a, **k: made.append(a[1]))
    cc._ask = fake = FakeClaude(cc, [])
    d = cc.root() / "work" / "t" / "backdrop"
    want = {"search": ["ganga aarti"], "who": "", "show": "a fire ceremony on the river", "from": "x"}
    got = story.look([{"id": "1-left-aa", **want}], d)
    assert searches == ["ganga aarti"] and len(got["1-left-aa"]) == 2 and not made      # found: AI is not asked
    prompt = fake.asked[-1]
    assert "a fire ceremony on the river" in prompt and "recognisable" in prompt and "no political rallies" in prompt
    assert (d / "sheet-1-left-aa.jpg").exists()
    # what Claude turns down never reaches a cover, and only then may AI make it
    cc._ask = fake = FakeClaude(cc, [])
    fake.reject_all = True
    got = story.look([{"id": "1-left-bb", **want}], d)
    assert got["1-left-bb"] == [] and not list(d.glob("story-1-left-bb-*")) and made == [want["show"]]
    # a real person is never AI-made, whether named as "who" or in the description
    made.clear()
    story.look([{"id": "1-left-cc", **want, "who": "Elon Musk"}], d)
    story.look([{"id": "1-left-dd", **want, "show": "Himeesh as a child"}], d, ("Dean Graziosi", "Himeesh"))
    assert not made


def test_claude_gets_a_second_go_with_better_words(cc, monkeypatch, tmp_path):
    """The first real clip found nothing for six pictures: "three whisky glasses" matches no title. After seeing what the
    library has, Claude suggests other words, once."""
    from app import clip_covers_story as story
    searched = _online(monkeypatch, tmp_path)
    fake = FakeClaude(cc, [])
    fake.reject_all = True
    fake.other = {"1-left-aa": {"articles": ["Whisky"], "search": ["whisky", "bar counter"], "show": "a bottle of whisky"}}
    cc._ask = lambda folder, text: (setattr(fake, "reject_all", len(fake.asked) == 0), fake(folder, text))[1]
    place = {"id": "1-left-aa", "show": "three glasses of whisky", "search": ["whisky glasses"], "who": "", "from": "tin peg", "hook": "Why three pegs?"}
    got = story.look([place], cc.root() / "work" / "t")["1-left-aa"]
    assert searched == ["whisky glasses", "whisky", "bar counter"] and got and got[0]["show"] == "a bottle of whisky"
    assert "Looked in: whisky glasses" in fake.asked[0] and '"other"' in fake.asked[0] and "plainest" in fake.asked[1]      # and once more, if need be
    assert "ANOTHER" in fake.asked[0] and "Why three pegs?" in fake.asked[0] and "tin peg" in fake.asked[0]   # what it has to tell
    # when the editor asked for this very picture, only the search words may change
    fake.asked.clear()
    got = story.look([place], cc.root() / "work" / "t2", exact=True)["1-left-aa"]
    assert got[0]["show"] == "three glasses of whisky" and "very same picture" in fake.asked[0] and "ANOTHER" not in fake.asked[0]


def _wikipedia(articles: dict, lead: str = "", at_once: int = 50, albums: dict | None = None):
    """A Wikipedia with these articles: {title: [(file title, description, more), ...]}. It answers for at_once pictures at a
    time, like the real one. albums: the photo library's, {name: [file titles, or names of the albums in it]}."""
    import urllib.parse
    asked = []

    def web(url):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
        if "gcmtitle" in q:
            asked.append({**q, "redirects": "1"})
            inside = (albums or {}).get(q["gcmtitle"].removeprefix("Category:"), [])
            return {"query": {"pages": [{"title": "File:" + f, "ns": 6, "imageinfo": [{
                "mime": "image/jpeg", "width": 1200, "height": 1800, "url": f"https://x/{f}", "descriptionurl": f"https://x/page/{f}",
                "extmetadata": {"LicenseShortName": {"value": "CC BY 3.0"}, "Artist": {"value": "A. Person"}}}]}
                if f.endswith(".jpg") else {"title": "Category:" + f, "ns": 14} for f in inside]}}
        asked.append(q)
        if q["prop"] == "pageimages":
            return {"query": {"pages": [{"title": x, "pageimage": lead.replace(" ", "_")} for x in q["titles"].split("|")]}}
        files = [f for x in q["titles"].split("|") for f in articles.get(x, [])]
        start = int(q.get("iicontinue", 0))
        pages = [{"title": "File:" + f} for f, _, _ in files]
        for i, (f, about, more) in enumerate(files[start:start + at_once], start):
            pages[i]["imageinfo"] = [{"mime": "image/jpeg", "width": 3000, "height": 2000, "url": f"https://x/{f}",
                                      "thumburl": f"https://x/1280/{f}", "descriptionurl": f"https://x/page/{f}",
                                      "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "<a>A. Person</a>"},
                                                      "ImageDescription": {"value": about}}, **more}]
        return {"query": {"pages": pages}, **({"continue": {"iicontinue": start + at_once, "continue": "||"}} if start + at_once < len(files) else {})}
    web.asked = asked
    return web


def test_pictures_come_from_wikipedias_own_articles(cc, monkeypatch, tmp_path):
    """Its search is often too busy, and matches every word; the photos in an article were chosen to show that very thing."""
    from app import clip_covers_story as story
    searched = _online(monkeypatch, tmp_path)
    free = {"LicenseShortName": {"value": "CC BY 4.0"}}
    articles = {"Whisky": [("Barrels.jpg", "Barrels in a warehouse", {}), ("Map of Islay.png", "Map", {"mime": "image/png"}),
                           ("Glass of whisky.jpg", "A glass of whisky on a counter", {}),
                           ("Label.jpg", "whisky glass counter", {"extmetadata": {"LicenseShortName": {"value": "Fair use"}}}),
                           ("Tiny.jpg", "whisky glass counter", {"width": 300, "height": 200, "extmetadata": free})],
                "Bar": [("Bar.jpg", "People at a bar", {}), ("Taps.jpg", "Beer taps", {})]}
    web = _wikipedia(articles, lead="Bar.jpg", at_once=3)
    monkeypatch.setattr(story, "_web", web)
    cc._ask = fake = FakeClaude(cc, [])
    place = {"id": "1-left-aa", "show": "a glass of whisky on a bar counter", "articles": ["Whisky", "Bar"], "search": ["whisky glass"],
             "who": "", "from": ""}
    got = story.look([place], cc.root() / "work" / "t")["1-left-aa"]
    # the one whose description fits best is first; no maps, nothing small, nothing that isn't free; and the ones Wikipedia
    # only gave on asking for the rest are there too
    assert [x["credit"]["title"] for x in got] == ["Glass of whisky", "Bar", "Barrels", "Taps"]
    assert got[0]["credit"] == {"title": "Glass of whisky", "author": "A. Person", "license": "CC BY-SA 4.0", "url": "https://x/page/Glass of whisky.jpg"}
    assert searched == [] and len(fake.asked) == 1                        # enough there: the search isn't needed
    assert all("redirects" in q for q in web.asked)
    # what a photo is filed under counts too, but not the camera it was taken with
    filed = lambda x: {"extmetadata": {**free, "Categories": {"value": x}}}  # noqa: E731
    monkeypatch.setattr(story, "_web", _wikipedia({"Phones": [("A bridge.jpg", "A bridge", filed("Taken with smartphone|Bridges")),
                                                              ("Abendrot.jpg", "Handy record", filed("Taken with Sony ILCE-7|" * 9 + "Smartphones|Cameras mounted on tripods"))]}))
    assert [x["credit"]["title"] for x in story._Free().in_articles(["Phones"], "a smartphone on a tripod")] == ["Abendrot", "A bridge"]
    # Claude sees what each photo really is: a Finnish trail once stood for Canada, and a Bible for "an open book"
    assert all(repr(x["credit"]["title"]) in fake.asked[0] for x in got) and "Titles: " in fake.asked[0]
    # a real person's photos are looked up in the article about them, and Claude goes by the titles, not the face
    monkeypatch.setattr(story, "_web", _wikipedia({"Elon Musk": [("Elon Musk in 2022.jpg", "Musk", {}), ("Tesla.jpg", "A car", {})]}))
    fake.asked.clear()
    story.look([{"id": "1-left-bb", "show": "Elon Musk on a stage", "articles": [], "search": [], "who": "Elon Musk", "from": ""}], cc.root() / "work" / "t")
    assert "'Elon Musk in 2022'" in fake.asked[0] and "not by the" in fake.asked[0]


def test_a_busy_library_is_asked_again_and_never_looks_like_nothing_found(cc, monkeypatch):
    import urllib.error
    from app import clip_covers_story as story
    waits, answers = [], []

    def web(url):
        a = answers.pop(0)
        if isinstance(a, int):
            raise urllib.error.HTTPError(url, a, "no", {"retry-after": "35"}, None)
        return a
    monkeypatch.setattr(story, "_web", web)
    monkeypatch.setattr(story.time, "sleep", lambda s: waits.append(round(s)))
    busy, fine = {"error": {"code": "cirrussearch-too-busy-error"}}, {"query": {"pages": []}}
    answers += [429, fine]
    lib = story._Free()
    assert lib._search("https://example.org/x") == fine and not lib.busy and 36 in waits      # as long as it asked for
    answers += [busy, busy]
    with pytest.raises(OSError):
        lib._search("https://example.org/y")
    assert lib.busy and not lib.searching and lib.by_search("anything") == [] and not answers  # no more searches this time
    # and the editor is told, instead of "nothing found"
    answers += [busy] * 4
    notes = []
    place = {"id": "1-left-aa", "show": "a river", "articles": ["River"], "search": [], "who": "", "from": ""}
    assert story.look([place], cc.root() / "work" / "t", notes=notes) == {"1-left-aa": []}
    assert len(notes) == 1 and "too busy" in notes[0]


def test_missing_pictures_are_named_in_a_few_words(cc):
    want = {"left": {"show": "hands kneading dough on a floured counter"}, "right": {"show": "a sparrow"}}
    c = {"makes": "youtube", "backdrop": {"notes": ["The library was too busy."]},
         "options": [{"n": 1, "wanted": want, "left": None, "right": None}, {"n": 2, "wanted": want, "left": {"file": "a"}, "right": {"file": "b"}},
                     {"n": 3, "wanted": want, "left": {"file": "a"}, "right": None}]}
    assert cc._missing(c) == (" No good picture was found for cover 1 (left and right), cover 3 (right): put in your own with Use my own."
                              " The library was too busy.")
    c["options"] = c["options"][1:2]
    assert cc._missing(c) == ""


def test_if_the_check_cannot_run_no_picture_is_used(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path)

    def broken(folder, text):
        raise cc.CoverProblem("Claude isn't reachable.")
    cc._ask = broken
    d = cc.root() / "work" / "t" / "backdrop"
    got = story.look([{"id": "1-left-aa", "show": "a river", "search": "river", "who": "", "from": ""}], d)
    assert got["1-left-aa"] == [] and not list(d.glob("story-*"))


def test_small_pictures_are_left_out(cc, monkeypatch, tmp_path):
    from app import clip_covers_story as story
    _online(monkeypatch, tmp_path, size=(400, 300))
    cc._ask = fake = FakeClaude(cc, [])
    got = story.look([{"id": "1-left-aa", "show": "a river", "search": "river", "who": "", "from": ""}], cc.root() / "work" / "t")
    assert got["1-left-aa"] == [] and not fake.asked          # too soft for a 4K thumbnail: nothing to look at


def test_a_named_person_comes_from_their_own_folder(cc):
    from app import clip_covers_story as story
    _people(cc)

    def no_question(folder, text):
        raise AssertionError("their own photos need no check")
    cc._ask = no_question
    d = cc.root() / "work" / "t"
    p = {"show": "Vladimir Putin at a desk", "search": "putin", "who": "Vladimir Putin", "from": ""}
    got = story.look([{"id": "1-left-aa", **p}], d, ("Dean Graziosi", "Himeesh"))
    assert got["1-left-aa"] and got["1-left-aa"][0]["source"] == "folder"
    # the guest's folder holds photos of this conversation, not the older picture a story needs
    assert story._own({**p, "id": "x", "who": "Dean Graziosi"}, d, ("Dean Graziosi", "Himeesh")) == []


@pytest.fixture()
def pictured(cc, monkeypatch, tmp_path, tmp_path_factory):
    """A clip with covers whose bottom pictures were found on Commons."""
    _online(monkeypatch, tmp_path)

    def make(cc):
        _people(cc)
        _clip(cc)
        cc.check_inbox()
        cc.scan_photos()
        p = _plan(cc)
        for i, o in enumerate(p["options"]):
            o["left_picture"]["search"], o["right_picture"]["search"] = f"left {i}", f"right {i}"
            o["story"] = "failure to success" if i == 0 else "beginning to result"
        monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [p]))
        cid = cc.load()["clips"][0]["id"]
        cc.set_makes(cid, "youtube")
        cc.make(cid, background=False)
        assert cc.get(cid)["status"] == "ready", cc.get(cid)["message"]
        return cid
    return prepared(cc, tmp_path, tmp_path_factory, "pictured", make)


def test_each_cover_gets_its_own_two_pictures(cc, pictured, monkeypatch):
    c = cc.get(pictured)
    files = [o[s]["file"] for o in c["options"] for s in ("left", "right")]
    assert len(set(files)) == 6 and all((cc.root() / f).is_file() for f in files)
    assert [o["arrow"] for o in c["options"]] == [True, True, True]
    assert c["backdrop"]["looked"] == ["youtube"] and c["backdrop"]["scene"] == []    # no reel cover: no reel picture made
    c = cc.pick(pictured, 1)
    text = next(cc.final_dir().glob("*credits.txt")).read_text()
    assert text.count("A. Person") == 2 and "CC BY 4.0" in text and f'Cover 1, "{c["options"][0]["hook"]}":' in text
    assert cc.download(pictured) == (cc.download(pictured, 1)[0], cc.root() / c["options"][0]["saved"]["files"]["youtube"])
    monkeypatch.setitem(cc.K4_SCALE, "youtube", 0.25)                                 # all of them: the credits come along
    cc.save_covers(pictured)
    inside = zipfile.ZipFile(io.BytesIO(cc.download(pictured)[1]))
    credits = inside.read(next(x for x in inside.namelist() if x.endswith("picture credits.txt"))).decode()
    assert len(inside.namelist()) == 4 and all(f"Cover {n}, " in credits for n in (1, 2, 3))
    assert "copy the lines" in c["message"]                                           # these licences ask for a credit


def test_next_picture_then_none_then_back(cc, pictured):
    from app import clip_covers_story as story
    first = cc.get(pictured)["options"][1]
    assert len(story._found(cc.get(pictured), 2, "left")) == 2
    second = story.swap(pictured, 2, "left")["options"][1]
    assert second["left"]["file"] != first["left"]["file"] and second["right"] == first["right"]
    assert story.swap(pictured, 2, "left")["options"][1]["left"] is None              # past the last one: left out
    assert story.swap(pictured, 2, "left")["options"][1]["left"]["file"] == first["left"]["file"]
    with pytest.raises(cc.CoverProblem, match="left or the right"):
        story.swap(pictured, 2, "middle")


def test_the_editors_own_picture_goes_in_as_it_is(cc, pictured):
    from app import clip_covers_story as story, clip_covers_youtube as yt
    before = {o["n"]: o for o in cc.get(pictured)["options"]}
    buf = io.BytesIO()
    Image.new("RGB", (1600, 1200), (12, 200, 90)).save(buf, "PNG")
    c = story.put(pictured, 2, "right", buf.getvalue(), "stadium.png")
    o = c["options"][1]
    assert o["right"]["source"] == "own" and o["left"] == before[2]["left"]
    assert c["options"][0]["youtube_draft"] == before[1]["youtube_draft"]             # the other covers aren't redrawn
    place = yt.card_boxes(2)[1]
    im = Image.open(cc.root() / o["youtube_draft"])
    px = im.getpixel((round((place[0] + place[2]) / 2), round((place[1] + place[3]) / 2)))
    assert px[1] > 170 and px[0] < 60
    with pytest.raises(cc.CoverProblem, match="JPG or PNG"):
        story.put(pictured, 2, "right", b"not a picture", "x.heic")
    with pytest.raises(cc.CoverProblem, match="40 MB"):
        story.put(pictured, 2, "right", b"0" * (story.MAX_UPLOAD + 1), "x.png")


def test_new_covers_clear_the_old_pictures_but_keep_the_editors(cc, pictured, monkeypatch):
    from app import clip_covers_story as story
    buf = io.BytesIO()
    Image.new("RGB", (1600, 1200), (12, 200, 90)).save(buf, "PNG")
    story.put(pictured, 2, "right", buf.getvalue(), "stadium.png")
    d = cc.root() / "work" / pictured / "backdrop"
    old = {f.name for f in d.glob("story-*") if "-mine-" not in f.name}
    p = _plan(cc)
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [p]))
    cc.make(pictured, background=False)
    names = {f.name for f in d.glob("story-*")}
    assert cc.get(pictured)["status"] == "ready" and old and old < names        # the covers they are on can be loaded back
    from app import clip_covers_earlier as earlier
    for k in earlier.listed():
        earlier.forget(k["id"])
    story.clear_old(cc.get(pictured))
    names = {f.name for f in d.glob("story-*")}
    assert not old & names and [n for n in names if "-mine-" in n]


def test_a_clip_switched_to_the_other_format_gets_its_pictures(cc, pictured, monkeypatch):
    monkeypatch.setattr(cc, "find_backdrop", lambda plan, work: {"scene": [], "famous": []})
    left = cc.get(pictured)["options"][0]["left"]
    c = cc.set_makes(pictured, "both", background=False)
    assert c["status"] == "ready" and not c.get("editing") and c["backdrop"]["looked"] == ["instagram", "youtube"]
    assert c["options"][0]["left"] == left and c["options"][0]["draft"] and c["options"][0]["youtube_draft"]


# ------------------------------------------------------------------ the editor's words and photos

def test_words_the_editor_typed_are_never_changed(cc, ready, monkeypatch):
    """The prompt: "Never change my supplied headline without permission"."""
    cc.set_words(ready, 1, "He finally said everything", "everything")
    st = cc.load()
    cc._opt(cc._clip(st, ready), 1)["checks"]["youtube"]["mobile"] = {"ok": False, "note": "small"}
    cc.save(st)

    def no_question(folder, text):
        raise AssertionError("typed words are not Claude's to shorten")
    monkeypatch.setattr(cc, "_ask", no_question)
    cc._fit_phones(ready, cc.root() / "work" / ready)
    assert cc.get(ready)["options"][0]["hook"] == "He finally said everything"
    # they also stay when completely new covers are made
    fake = FakeClaude(cc, [_plan(cc)])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.make(ready, background=False)
    c = cc.get(ready)
    assert c["status"] == "ready", c["message"]
    assert [o["hook"] for o in c["options"]] == ["He finally said everything", "Putin's real plan", "Nobody saw this"]
    assert c["options"][0]["accent"] == "everything" and c["options"][0]["own_words"]
    assert any('"He finally said everything"' in t for t in fake.asked)


def test_the_exact_photo_the_editor_chose(cc, ready):
    st = cc.load()
    dean = [k for k, v in st["photos"].items() if v["person"] == "Dean Graziosi"]
    o = cc.get(ready)["options"]
    want = next(k for k in dean if k != o[0]["guest_photo"])
    c = cc.swap_photo(ready, 1, "guest", want)
    assert c["options"][0]["guest_photo"] == want and c["options"][0]["host_photo"] == o[0]["host_photo"]
    assert [x["youtube_draft"] for x in c["options"][1:]] == [x["youtube_draft"] for x in o[1:]]
    him = next(k for k, v in st["photos"].items() if v["person"] == "Himeesh")
    with pytest.raises(cc.CoverProblem, match="Dean Graziosi's folder"):
        cc.swap_photo(ready, 1, "guest", him)                         # Himeesh's photo can't stand in for the guest


def test_the_editors_own_photo_of_a_person(cc, ready, monkeypatch):
    from app import clip_covers_edits as edits
    im = Image.new("RGB", (700, 900), (40, 40, 50))
    ImageDraw.Draw(im).ellipse((250, 150, 430, 380), fill=(190, 150, 130))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    monkeypatch.setattr(cc, "face_box", lambda img: None)
    with pytest.raises(cc.CoverProblem, match="No face"):
        edits.put_photo(ready, 1, "guest", buf.getvalue(), "me.jpg")
    monkeypatch.setattr(cc, "face_box", lambda img: (0.35, 0.17, 0.27, 0.25))
    c = edits.put_photo(ready, 1, "guest", buf.getvalue(), "new one!.jpg")
    key = c["options"][0]["guest_photo"]
    rec = cc.load()["photos"][key]
    assert rec["person"] == "Dean Graziosi" and Path(rec["file"]).name == "new one.jpg"
    assert (cc.root() / rec["file"]).read_bytes() == buf.getvalue()   # used and kept as it is
    assert key in [p["key"] for p in cc.status()["photos"]["Dean Graziosi"]]


# ------------------------------------------------------------------ "change only what I ask"

FIELDS = ("hook", "accent", "guest_photo", "host_photo", "layout", "scene", "left", "right", "arrow", "colours", "youtube_draft")


def _same_except(before: dict, after: dict, *changed: str) -> None:
    for f in FIELDS:
        assert (before.get(f) != after.get(f)) == (f in changed), (f, before.get(f), after.get(f))


def test_a_request_changes_only_what_it_names(cc, pictured, monkeypatch):
    before = cc.get(pictured)["options"]
    fake = Says(cc, {"changes": [{"n": 2, "what": "words", "hook": "Nobody told him", "accent": "nobody"}], "new_covers": False, "cannot": []})
    monkeypatch.setattr(cc, "_ask", fake)
    cc.ask_for_changes(pictured, 'change only the text on the second one to "Nobody told him"', background=False)
    c = cc.get(pictured)
    assert c["status"] == "ready" and not c.get("editing")
    assert c["message"] == "Changed on cover 2: the words. Everything else is as it was."
    _same_except(before[1], c["options"][1], "hook", "accent", "youtube_draft")
    _same_except(before[0], c["options"][0])
    _same_except(before[2], c["options"][2])
    assert c["options"][1]["own_words"]                               # the editor gave these words
    told = json.loads((fake.folder / "covers.json").read_text())
    assert told["covers"][1]["words"] == before[1]["hook"] and "Himeesh always on the right" in fake.asked[-1]
    assert (fake.folder / "master_prompt.md").read_text(encoding="utf-8") == cc.MASTER.read_text(encoding="utf-8")


def test_only_the_bottom_picture_is_replaced(cc, pictured, monkeypatch):
    before = cc.get(pictured)["options"]
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [
        {"n": 1, "what": "right_picture", "show": "a full stadium at night", "search": "stadium night", "who": ""}]}))
    cc.ask_for_changes(pictured, "change only the bottom right picture to a full stadium", 1, background=False)
    c = cc.get(pictured)
    _same_except(before[0], c["options"][0], "right", "youtube_draft")
    assert c["options"][0]["right"]["show"] == "a full stadium at night"
    assert (cc.root() / before[0]["right"]["file"]).is_file()         # the old one is still there to go back to
    from app import clip_covers_story as story
    found = [x["file"] for x in story._found(c, 1, "right")]
    assert before[0]["right"]["file"] in found and c["options"][0]["right"]["file"] == found[0]


def test_what_cannot_be_done_is_said_and_nothing_else_happens(cc, pictured, monkeypatch, tmp_path):
    from app import reel_broll
    before = cc.get(pictured)["options"]
    him = before[0]["host_photo"]
    monkeypatch.setattr(reel_broll, "from_commons", lambda *a, **k: [])
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [
        {"n": 1, "what": "guest_photo", "photo": him},                                         # not the guest's photo
        {"n": 1, "what": "words", "hook": "this is far too many words for it", "accent": "many"},     # breaks the rule
        {"n": 1, "what": "left_picture", "show": "a yeti", "search": "yeti", "who": ""},       # nothing found
        {"n": 1, "what": "colours", "colours": "pink"}, {"n": 9, "what": "arrow", "on": False}, "nonsense"],
        "cannot": ["Himeesh can't smile on this one: there is no smiling photo"]}))
    cc.ask_for_changes(pictured, "do all sorts of things", 1, background=False)
    c = cc.get(pictured)
    for a, b in zip(before, c["options"]):
        _same_except(a, b)
    assert c["status"] == "ready" and c["message"].startswith("Nothing was changed. Not done: ")
    for part in ("no smiling photo", "No photo of Dean Graziosi fits", "at most 6", "a yeti"):
        assert part in c["message"], c["message"]


def test_a_request_about_one_cover_never_touches_another(cc, pictured, monkeypatch):
    before = cc.get(pictured)["options"]
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [{"n": 1, "what": "colours", "colours": "black-red"},
                                                          {"n": 2, "what": "colours", "colours": "black-red"}]}))
    cc.ask_for_changes(pictured, "black and red words", 2, background=False)
    c = cc.get(pictured)
    _same_except(before[0], c["options"][0])
    _same_except(before[1], c["options"][1], "colours", "youtube_draft")


def test_a_change_that_fails_leaves_the_covers_as_they_were(cc, pictured, monkeypatch):
    cc.pick(pictured, 1)
    before = cc.get(pictured)

    def broken(folder, text):
        raise cc.CoverProblem("Claude isn't signed in.")
    monkeypatch.setattr(cc, "_ask", broken)
    cc.ask_for_changes(pictured, "make it more serious", background=False)
    c = cc.get(pictured)
    assert c["status"] == "picked" and cc.is_saved(c, c["options"][0]) and c["options"] == before["options"] and not c.get("editing")
    assert "wasn't finished" in c["message"] and "signed in" in c["message"]


def test_the_console_closed_in_the_middle_of_a_change(cc, pictured):
    st = cc.load()
    cc._clip(st, pictured).update(status="working", editing={"status": "picked", "message": ""})
    cc.save(st)
    cc.recover()
    c = cc.get(pictured)
    assert c["status"] == "picked" and not c.get("editing") and "Ask for it again" in c["message"] and len(c["options"]) == 3


def test_new_covers_only_when_they_are_asked_for(cc, pictured, monkeypatch):
    fake = Says(cc, {"changes": [], "new_covers": True, "cannot": []})
    fake.plans = [_plan(cc, hooks=("Is it over?", "The last call", "He knew it"))]
    monkeypatch.setattr(cc, "_ask", fake)
    cc.ask_for_changes(pictured, "give me three completely new ideas", background=False)
    c = cc.get(pictured)
    assert c["status"] == "ready" and [o["hook"] for o in c["options"]] == ["Is it over?", "The last call", "He knew it"]
    assert c["changes"] == ["give me three completely new ideas"] and not c.get("editing")


def test_a_cover_from_before_the_prompt_can_take_a_bottom_picture(cc, pictured, monkeypatch):
    """Covers made before 2026-12-22 have one scene picture and no left or right."""
    st = cc.load()
    o = cc._opt(cc._clip(st, pictured), 1)
    for f in ("left", "right", "arrow", "colours", "story", "wanted"):
        o.pop(f, None)
    cc.save(st)
    cc.draw_option(pictured, 1)
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [{"n": 1, "what": "left_picture", "show": "a bridge", "search": "bridge", "who": ""}]}))
    cc.ask_for_changes(pictured, "put a bridge at the bottom left", 1, background=False)
    c = cc.get(pictured)
    assert c["options"][0]["left"]["show"] == "a bridge" and c["options"][0]["right"] is None
    assert c["message"] == "Changed on cover 1: the left picture. Everything else is as it was."


def test_colours_and_arrow_from_the_page(cc, pictured):
    from app import clip_covers_edits as edits
    before = cc.get(pictured)["options"][0]
    c = edits.set_look(pictured, 1, colours="black-white")
    _same_except(before, c["options"][0], "colours", "youtube_draft")
    c = edits.set_look(pictured, 1, arrow=False)
    assert c["options"][0]["arrow"] is False and c["options"][0]["colours"] == "black-white"
    with pytest.raises(cc.CoverProblem):
        edits.set_look(pictured, 1, colours="neon")


def test_the_pages_new_buttons(cc, pictured, monkeypatch, tmp_path):
    monkeypatch.setenv("PB_RUNS_DIR", str(tmp_path / "runs"))
    from fastapi.testclient import TestClient
    from app.main import app
    api = TestClient(app)
    base = f"/api/clip-covers/{pictured}/1"
    d = api.get("/api/clip-covers").json()
    assert set(d["word_colours"]) == {"white-red", "black-red", "black-white"} and d["photos"]["Himeesh"]
    assert d["clips"][0]["options"][0]["left_found"] >= 2
    small = api.get("/api/clip-covers/file", params={"path": d["photos"]["Himeesh"][0]["file"], "small": 1})
    assert small.status_code == 200 and max(Image.open(io.BytesIO(small.content)).size) <= 360
    buf = io.BytesIO()
    Image.new("RGB", (900, 700), (9, 9, 200)).save(buf, "PNG")
    r = api.post(f"{base}/support-file", params={"side": "left", "name": "mine.png"}, content=buf.getvalue())
    assert r.status_code == 200 and r.json()["options"][0]["left"]["source"] == "own"
    assert api.post(f"{base}/support-file", params={"side": "left"}, content=b"zzz").status_code == 400
    assert api.post(f"{base}/support", json={"side": "right"}).status_code == 200
    assert api.post(f"{base}/look", json={"colours": "black-red"}).json()["options"][0]["colours"] == "black-red"
    assert api.post(f"{base}/look", json={"arrow": False}).json()["options"][0]["arrow"] is False
    assert api.post(f"{base}/photo-file", params={"who": "guest"}, content=b"zzz").status_code == 400
    assert api.get("/api/clip-covers/file", params={"path": "../../etc/passwd", "small": 1}).status_code == 404
    # a request in words, through the page: it runs in the background
    monkeypatch.setattr(cc, "_ask", Says(cc, {"changes": [{"n": 1, "what": "arrow", "on": True}]}))
    assert api.post(f"/api/clip-covers/{pictured}/changes", json={"text": "put the arrow back", "n": 1}).json()["status"] == "working"
    for _ in range(200):
        if cc.get(pictured)["status"] != "working":
            break
        time.sleep(0.05)
    assert cc.get(pictured)["options"][0]["arrow"] is True and cc.get(pictured)["status"] == "ready"


# ------------------------------------------------------------------ the theme of Shashank's four examples (2026-12-23)

def test_the_theme_has_a_place_for_everything(cc):
    """"We need to build our thumbnails in this theme": close faces, words, a stroke, two tilted prints, all clear of each other."""
    from app import clip_covers_youtube as yt
    left, right = yt.card_boxes(2)
    w = yt.WORDS
    assert 0.44 < yt.FACE_H / yt.H < 0.50 and yt.FACE_TOP > 0.34 * yt.FACE_H                # close, and the hair still inside
    for x0, y0, x1, y1 in (left, right, *yt.card_boxes(1)):
        assert y0 >= w["y1"] + yt.UNDER - 14 and y1 <= 708 and x0 > 340 and x1 < 960         # under the words, inside the frame
    assert yt.PRINTS["left"][4] > 5 and yt.PRINTS["right"][4] < -5                          # they lean away from each other
    assert right[0] - left[2] < 30 and right[3] - right[1] > left[3] - left[1]              # close together, the "after" larger
    assert yt.SPOTS["guest"] - yt.FACE_W * yt.FACE_H / 2 > 60 and yt.CX_LIMIT["guest"] - yt.FACE_W * yt.FACE_H / 2 > 40     # whole faces


def test_the_red_box_takes_turns_and_can_be_moved(cc, ready):
    from app import clip_covers_edits as edits, clip_covers_youtube as yt
    assert [yt.box_for("My parents just survived", "survived", n) for n in (1, 2, 3)] == ["first", "main", "first"]
    assert yt.box_for("Who decides for me?", "decides", 1) == "main"                        # the payoff isn't last
    assert yt.box_for("Why?", "Why?", 1) == yt.box_for("A star", "star", 3) == "main"       # no first line to put it on
    assert all(o["box"] in yt.BOXES for o in cc.get(ready)["options"])
    im = {}
    for boxed in yt.BOXES:
        im[boxed] = Image.new("RGB", (1280, 720), (30, 30, 32))
        yt._headline(im[boxed], "My parents just survived", "survived", "white-red", 1.0, boxed)
    red = {b: [y for y in range(20, 380) if sum(1 for x in range(330, 990, 4) if im[b].getpixel((x, y)) == yt.DEEP_RED) > 20] for b in im}
    assert max(red["first"]) < min(red["main"]) + 40 and len(red["main"]) > len(red["first"])
    c = edits.set_look(ready, 1, box="main")
    assert c["options"][0]["box"] == "main" and c["options"][0]["hook"] == "World War 3?"
    with pytest.raises(cc.CoverProblem, match="main word or the first line"):
        edits.set_look(ready, 1, box="everywhere")


def test_dark_hair_may_run_behind_the_words_but_a_hand_may_not(cc, monkeypatch):
    """Taapsee's curls reach far under the words. That reads well; a raised hand between the letters doesn't."""
    from app import clip_covers_youtube as yt

    def person(colour):
        a = Image.new("L", (1920, 1080), 0)
        d = ImageDraw.Draw(a)
        d.ellipse((480, 180, 760, 560), fill=255)
        d.rectangle((700, 200, 1250, 480), fill=255)                       # reaches far to the middle, beside the face
        pre = Image.new("RGB", a.size, (0, 0, 0))
        pre.paste((170, 130, 110), (480, 180, 760, 560))
        pre.paste(colour, (761, 200, 1250, 480))
        return {"pre": pre, "a": a, "room": None}
    (cc.photos_dir() / "Himeesh" / "h.jpg").write_bytes(b"x")
    st = {"photos": {"k": {"person": "Taapsee", "file": "People Photos/Himeesh/h.jpg", "facing": "picture-right",
                           "face": (500 / 1920, 200 / 1080, 240 / 1920, 320 / 1080)}}}
    for colour, arm in (((48, 34, 28), False), ((196, 150, 128), True)):
        monkeypatch.setattr(yt, "layers", lambda src, colour=colour: person(colour))
        p = yt._place(st, "k", "guest")
        assert p["arm"] is arm and p["cx"] >= yt.CX_LIMIT["guest"], colour


def test_a_print_is_cropped_around_the_face_in_it(cc, monkeypatch, tmp_path):
    from app import clip_covers_youtube as yt
    im = Image.new("RGB", (2400, 900), (20, 20, 20))
    ImageDraw.Draw(im).rectangle((1700, 200, 1900, 440), fill=(250, 200, 170))
    im.save(tmp_path / "award.png")
    w, h = yt.print_size()
    monkeypatch.setattr(cc, "_face_landmarks", lambda im: None)
    assert max(yt.card_crop(tmp_path / "award.png", w, h).convert("L").getdata()) < 60          # the middle: nobody there
    monkeypatch.setattr(cc, "_face_landmarks", lambda im: (1700 / 2400, 200 / 900, 200 / 2400, 240 / 900))
    crop = yt.card_crop(tmp_path / "award.png", w, h).convert("L")
    box = crop.point(lambda v: 255 * (v > 128)).getbbox()
    assert crop.size == (w, h) and abs((box[0] + box[2]) / 2 - w / 2) < 6 and box[2] - box[0] > 40


def test_a_famous_guest_is_found_then_and_now_and_the_face_has_to_agree(cc, monkeypatch, tmp_path):
    from app import clip_covers_stills as stills, clip_covers_story as story
    _online(monkeypatch, tmp_path)
    albums = {"Taapsee Pannu": ["Taapsee Pannu by year"],
              "Taapsee Pannu by year": ["Taapsee Pannu in 2013", "Taapsee Pannu in 2016", "Taapsee Pannu in 2022", "Taapsee Pannu in 2024"],
              "Taapsee Pannu in 2013": ["At a screening.jpg"], "Taapsee Pannu in 2016": ["Not needed.jpg"],
              "Taapsee Pannu in 2022": ["At the Grazia awards.jpg", "With a friend.jpg"], "Taapsee Pannu in 2024": ["At a match.jpg"]}
    web = _wikipedia({}, albums=albums)
    monkeypatch.setattr(story, "_web", web)
    got = [x["credit"]["title"] for x in story._Free().of_person("Taapsee Pannu", "Taapsee Pannu at the awards")]
    assert got[0] == "At the Grazia awards (album: Taapsee Pannu in 2022)" and "At a screening (album: Taapsee Pannu in 2013)" in got
    assert len(got) == 4 and len(web.asked) == 5                         # the first year and the last two, not every one
    # someone else's face never goes on the guest's thumbnail, whatever the title says
    seen = []
    monkeypatch.setattr(stills, "shows", lambda name: lambda f: seen.append(f) or len(seen) != 2)
    cc._ask = fake = FakeClaude(cc, [])
    want = {"id": "1-right-aa", "show": "Taapsee Pannu at the awards", "articles": [], "search": [], "who": "Taapsee Pannu", "from": ""}
    found = story.look([want], cc.root() / "work" / "t", ("Taapsee Pannu", "Himeesh"))["1-right-aa"]
    assert len(seen) == 4 and len(found) == 3 and "sponsors' wall" in fake.asked[0]
    # nobody it doesn't know by face is turned away
    monkeypatch.undo()
    monkeypatch.setenv("PB_WORKSPACE", str(tmp_path / "ws"))
    assert stills.shows("Somebody New") is None


def test_the_editor_can_ask_for_the_box_in_words(cc, ready):
    from app import clip_covers_edits as edits
    cc._ask = fake = Says(cc, {"changes": [{"n": 1, "what": "box", "on": "first"}], "new_covers": False, "cannot": []})
    was = cc.get(ready)["options"]
    edits.start(ready, "put the red box on the first line", 1, background=False)
    now = cc.get(ready)["options"]
    assert now[0]["box"] == "first" and "main (the main word)" in fake.asked[0]
    assert [{k: v for k, v in o.items() if k not in ("box", "youtube_draft", "draft", "checks")} for o in now] == \
           [{k: v for k, v in o.items() if k not in ("box", "youtube_draft", "draft", "checks")} for o in was]


def test_a_draft_and_its_4k_show_the_same_crop(cc, monkeypatch, tmp_path):
    from PIL import ImageStat
    from app import clip_covers_youtube as yt
    im = Image.new("RGB", (600, 880), (40, 60, 90))
    d = ImageDraw.Draw(im)
    for y in range(0, 880, 40):
        d.rectangle((0, y, 600, y + 14), fill=(200, 180, 90))
    d.ellipse((250, 90, 350, 220), fill=(230, 190, 160))
    im.save(tmp_path / "full length.png")
    monkeypatch.setattr(cc, "_face_landmarks", lambda im: (250 / 600, 90 / 880, 100 / 600, 130 / 880))
    w, h = yt.print_size()
    small, large = yt.card_crop(tmp_path / "full length.png", w, h), yt.card_crop(tmp_path / "full length.png", 3 * w, 3 * h)
    assert max(ImageStat.Stat(ImageChops.difference(small, large.resize((w, h), Image.LANCZOS))).mean) < 4
    plain = cc._fit(im, w, h, (0.5, 0.35))
    skin = lambda x: sum(1 for p in x.getdata() if p[0] > 220 and p[2] > 140)  # noqa: E731
    assert skin(small) > 1.4 * skin(plain)                    # someone small in their photo comes closer


def test_covers_made_before_an_update_are_drawn_again_once(cc, ready, monkeypatch):
    drawn = []
    monkeypatch.setattr(cc, "draw_option", lambda cid, n: drawn.append(n))
    cc._refresh_drafts()
    assert drawn == []                                        # these were made with this version
    st = cc.load()
    st["drawn"] = cc.DRAW_VERSION - 1
    for o in st["clips"][0]["options"]:
        del o["box"]
    cc.save(st)
    cc._refresh_drafts()
    cc._refresh_drafts()
    assert drawn == [1, 2, 3] and cc.load()["drawn"] == cc.DRAW_VERSION
    assert {o["box"] for o in cc.get(ready)["options"]} <= {"main", "first"}
