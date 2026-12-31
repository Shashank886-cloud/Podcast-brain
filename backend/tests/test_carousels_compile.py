"""Compilations (app/carousels_compile.py): one carousel from several podcasts. Shashank, 2026-12-31. Claude, YouTube and the pictures are canned, as in test_carousels.py."""
import io
import json

import pytest
from PIL import Image

from test_carousels import LINK, SAID, ce, read  # noqa: F401  (ce is the fixture)

A, B, C = (f"https://www.youtube.com/watch?v={x * 11}" for x in "ABC")


def moment(i=3, **kw):
    return {"learning": f"Lesson {i}", "at": f"0:{4 * i:02d}", "why": "useful", "score": 9 - i % 5, "quote": {"who": "guest", "words": "Uska ek hissa pehle din nikaal do.", "english": "Take one part out on day one.", "from": SAID[i]}, **kw}


def lines(text, yellow=True):
    return [{"text": text, "yellow": yellow}]


def jpg(size=(1280, 720), colour=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture()
def co(ce, monkeypatch):  # noqa: F811
    from app import carousels_compile as co, clip_covers
    canned, asked = clip_covers._ask, []
    co.found = [moment(3), moment(5)]                    # what every podcast gives
    co.cover, co.pick = "", lambda ids: ids

    def ask(folder, text, **kw):
        asked.append(text)
        if text.startswith("You look for the best moments"):
            found = co.found(folder) if callable(co.found) else co.found
            return json.dumps(found if isinstance(found, dict) else {"guest": "Dr. Found", "moments": found, "note": ""})
        if text.startswith("Several readers each looked"):
            return json.dumps({"title": "Best of December", "pick": co.pick([m["id"] for m in json.loads((folder / "moments.json").read_text("utf-8"))]), "note": ""})
        if text.startswith("You write one Instagram carousel") and "COMPILATION" in text:
            ids = [m["id"] for m in json.loads((folder / "moments.json").read_text("utf-8"))]
            first = co.cover or f"{len(ids)} things to do today"
            return json.dumps({"cover": {"lines": lines(first), "others": [{"name": "Fear", "lines": lines("What if you don't?")}]}, "slides": [{"id": i, "lines": lines("Pay yourself first.", False), "story": "On the day his salary came he put a part aside.", "picture": "g1"} for i in ids],
                               "save": {"lines": lines("Save this for Monday.")}, "directions": [{"name": "Family", "hook": "For your kids", "why": "x"}], "note": ""})
        return canned(folder, text, **kw)
    monkeypatch.setattr(clip_covers, "_ask", ask)
    monkeypatch.setattr(co, "fetch_thumbnail", lambda vid: jpg())
    co.asked, co.ce = asked, ce
    return co


def started(co, links=(A, B), **kw):
    return co.add([{"link": x} for x in links], background=False, **kw)["compilations"][0]


def made(co, **kw):
    k = started(co, **kw)
    return co.make(k["id"], [m["id"] for m in k["moments"] if m["on"]], background=False)["compilations"][0]["carousels"][0]


def test_moments_come_first_and_nothing_is_designed_before_the_team_ticked(co):
    k = started(co, brief="top learnings of December")
    assert k["status"] == "ready" and not k["carousels"] and len(k["moments"]) == 4 and k["title"] == "Best of December"
    assert all(p["guest"] == "Dr. Found" and p["read"] for p in k["podcasts"])      # the name was worked out, nobody had to type it
    assert sum("top learnings of December" in a for a in co.asked) == 3      # both readers, and the one who picks
    assert co.ce.status()["sources"] == []               # the main page stays as it was
    with pytest.raises(co.ce.CarouselProblem, match="Tick 3 to 10"):
        co.make(k["id"], [k["moments"][0]["id"]], background=False)


def test_a_finished_one_names_everybody_and_keeps_their_real_words(co):
    c = made(co)
    assert c["status"] == "ready", c["message"]
    s = c["slides"]
    assert [x.get("role") for x in s] == ["cover", *["moment"] * 4, "save", None] and s[-1]["end"] and c["compile"]
    assert all(x["name"] == "Dr. Found" and x["quote"]["words"].startswith("Uska ek hissa") and x["pics"] for x in s[1:5])
    assert Image.open(co.ce.file_path(s[1]["file"])).size == (1080, 1350)
    assert (co.ce.saved_dir() / "Compilations" / "Best of December" / "Slide 7.png").exists()
    assert co.ce.status()["guests"] == [] and len(co.ce.as_zip(c["id"])[0]) > 10000


def test_what_nobody_said_never_gets_through(co):
    co.found = [moment(3), moment(5), moment(2, quote={"who": "guest", "words": "Never said", "english": "", "from": "nobody ever said this sentence at all here"})]
    k = started(co)
    assert len(k["moments"]) == 4


def test_slide_1_must_say_the_real_number(co):
    co.cover = "9 things to do today"
    k = started(co)
    c = co.make(k["id"], [m["id"] for m in k["moments"]], background=False)["compilations"][0]["carousels"][0]
    assert c["status"] == "failed" and "number 4" in c["message"]


def test_a_podcast_that_is_on_the_page_already_is_not_read_again(co, monkeypatch):
    read(co.ce, guest="Dr. X")
    opened, real = [], co.ce.youtube.Window
    monkeypatch.setattr(co.ce.youtube, "Window", lambda vid, *a, **k: opened.append(vid) or real(vid, *a, **k))
    k = started(co, (LINK, B))
    assert opened == ["B" * 11] and k["podcasts"][0]["guest"] == "Dr. X"
    with pytest.raises(co.ce.CarouselProblem, match="used in a compilation"):
        co.ce.remove(co.ce.status()["sources"][0]["id"])


def test_a_video_read_for_a_compilation_can_have_its_own_topics_later(co):
    started(co)
    assert read_after(co)["topics"]


def read_after(co):
    from test_carousels import topic
    co.ce.answers.append({"topics": [topic()]})
    s = co.ce.add(A, guest="Dr. New", background=False)["sources"]
    assert len(s) == 1 and s[0]["guest"] == "Dr. New" and s[0]["status"] == "ready"
    return s[0]


def test_thumbnails_need_no_pictures_from_the_video(co, monkeypatch):
    monkeypatch.setattr(co.ce.pictures, "from_window", lambda *a: pytest.fail("no pictures are needed"))
    c = made(co, look="thumb")
    assert c["status"] == "ready" and len(c["slides"][0]["pics"]) == 2 and all(p.startswith("f") for x in c["slides"][:-1] for p in x["pics"])


def test_thumbnails_stay_thumbnails_when_there_are_photos_too(co):
    read(co.ce, guest="Dr. X")
    k = started(co, (LINK, B), look="thumb")
    c = co.make(k["id"], [m["id"] for m in k["moments"]], background=False)["compilations"][0]["carousels"][0]
    assert all(p.startswith("f") for x in c["slides"][:5] for p in x["pics"])      # slide 1 and all four moments


def test_no_thumbnail_slips_in_among_guest_photos(co):
    co.found = [moment(i) for i in (2, 3, 4, 5)]
    k = started(co)
    c = co.make(k["id"], [m["id"] for m in k["moments"]], background=False)["compilations"][0]["carousels"][0]
    assert not any(p.startswith("f") for x in c["slides"][:-1] for p in x["pics"])      # two photos each, five places


def test_a_podcast_without_a_thumbnail_asks_for_a_picture(co, monkeypatch):
    monkeypatch.setattr(co, "fetch_thumbnail", lambda vid: None if vid[0] == "B" else jpg())
    k = started(co, look="thumb")
    ids = [m["id"] for m in k["moments"]]
    with pytest.raises(co.ce.CarouselProblem, match="Add a picture"):
        co.make(k["id"], ids, background=False)
    with pytest.raises(co.ce.CarouselProblem, match="isn't a picture"):
        co.upload(k["id"], k["podcasts"][1]["id"], b"no picture")
    new = co.upload(k["id"], k["podcasts"][1]["id"], jpg())["picture"]
    c = co.make(k["id"], ids, background=False)["compilations"][0]["carousels"][0]
    assert new in c["slides"][0]["pics"]


def test_one_podcast_that_fails_does_not_stop_the_others(co, monkeypatch):
    real = co.ce._read_youtube

    def broken(sid, d):
        if co.ce.get(sid)["video"][0] == "B":
            raise co.ce.youtube.YouTubeProblem("It is private.")
        real(sid, d)
    monkeypatch.setattr(co.ce, "_read_youtube", broken)
    k = started(co, (A, B, C))
    assert k["status"] == "ready" and [p["trouble"] for p in k["podcasts"]] == ["", "It is private.", ""] and len(k["moments"]) == 4
    monkeypatch.setattr(co.ce, "_read_youtube", real)
    before = [m["id"] for m in k["moments"]]
    k = co.again(k["id"], background=False)["compilations"][0]
    assert len(k["moments"]) == 6 and set(before) < {m["id"] for m in k["moments"]}      # only the missing one was looked at


def test_another_wish_looks_again_without_reading_again(co, monkeypatch):
    k = started(co)
    monkeypatch.setattr(co.ce, "_read_youtube", lambda *a: pytest.fail("they are read already"))
    co.found = [moment(4), moment(6)]
    k2 = co.again(k["id"], "about money", background=False)["compilations"][0]
    assert k2["brief"] == "about money" and {m["learning"] for m in k2["moments"]} == {"Lesson 4", "Lesson 6"}


def test_the_hosts_face_is_asked_once_and_the_work_goes_on(co, monkeypatch):
    real, seen = co.ce.pictures.find, []
    remembered = []

    def find(frames, grab, d, **kw):
        if not remembered:
            (d / "who.json").write_text(json.dumps([[[0.1]], [[0.2]]]))
            Image.new("RGB", (50, 50)).save(d / "who-0.jpg")
            raise co.faces.AskWho([{"file": d / "who-0.jpg"}])
        seen.append(d)
        return real(frames, grab, d, **kw)
    monkeypatch.setattr(co.ce.pictures, "find", find)
    monkeypatch.setattr(co.faces, "remember", lambda who, sigs: remembered.append(who))
    k = started(co)
    assert k["status"] == "asking" and k["faces"]
    k = co.this_is_host(k["id"], 0, background=False)["compilations"][0]
    assert k["status"] == "ready" and len(remembered) == 1 and len(seen) == 2


def test_edits_versions_and_steering_are_those_of_every_carousel(co):
    c = made(co)
    ce = co.ce  # noqa: F811
    ce.type_words(c["id"], 2, lines=lines("Your own words."))
    ce.steer(c["id"], "for parents", background=False)
    draft = ce.get(c["id"])["draft"]
    assert draft["slides"] and "for parents" in co.asked[-1]
    pics = [x["pics"] for x in ce._shown(ce.get(c["id"]))["slides"]]
    ce.use_draft(c["id"], True)
    assert [x["pics"] for x in ce._shown(ce.get(c["id"]))["slides"]] == pics      # each moment keeps its picture
    thumb = next(p["id"] for p in co.status()["compilations"][0]["podcasts"][1]["pictures"] if p["kind"] == "thumb")
    first = pics[0][0]
    co.use_picture(c["id"], 1, thumb, first)
    now = ce._shown(ce.get(c["id"]))["slides"][0]["pics"]
    assert thumb in now and first not in now and len(now) == len(pics[0])
    ce.go_to(c["id"], 1)
    k = co.status()["compilations"][0]
    co.set_guest(k["id"], k["podcasts"][0]["id"], "Ritu Singh")
    names = {x["name"] for x in ce._shown(ce.get(c["id"]))["slides"] if x["role"] == "moment"}
    assert names == {"Ritu Singh", "Dr. Found"}


def test_deleting_takes_the_videos_read_for_it_along(co):
    c = made(co)
    k = c["source"]
    with pytest.raises(co.ce.CarouselProblem, match="Delete those first"):
        co.ce.remove(k)
    co.ce.remove(c["id"])
    co.ce.remove(k)
    st = co.ce.load()
    assert not st["compilations"] and not st["sources"] and not st["carousels"]


@pytest.mark.parametrize("links,why", [([A], "at least two"), ([A, A], "at least two"), ([A, "https://example.com/x"], "example.com")])
def test_wrong_links_are_said_before_anything_starts(co, links, why):
    with pytest.raises(co.ce.CarouselProblem, match=why):
        co.add(links, background=False)
    assert not co.ce.load()["sources"]


def test_a_drive_folder_brings_all_its_podcasts(co, monkeypatch):
    from app import clip_drive
    monkeypatch.setattr(clip_drive, "list_folder", lambda fid: [("f" * 20, "Ep 1.mp4"), ("g" * 20, "Ep 2.mp4")])
    monkeypatch.setattr(co.ce, "_enter", lambda *a, **k: None)
    k = co.add(["https://drive.google.com/drive/folders/abcdefghijklmnop"], look="thumb")["compilations"][0]
    assert [p["title"] for p in k["podcasts"]] == ["Ep 1", "Ep 2"]


def test_the_podcasts_picture_never_stands_under_the_hosts_name_alone(co, monkeypatch):
    drawn, caps = [], co.cd._Strip.caps
    k = started(co, look="thumb")
    m = k["moments"][0]
    assert m["quote"]["who"] == "guest"
    co.said_by(k["id"], m["id"], "host")                 # Claude took one for the other: the team puts it right
    monkeypatch.setattr(co.cd._Strip, "caps", lambda self, t, *a, **kw: drawn.append(t) or caps(self, t, *a, **kw))
    c = co.make(k["id"], [x["id"] for x in k["moments"]], background=False)["compilations"][0]["carousels"][0]
    assert c["status"] == "ready", c["message"]
    assert sum("WITH DR. FOUND" in t.upper() for t in drawn) >= 1 and any(t.upper() == "DR. FOUND" for t in drawn)


def test_full_stops_are_the_same_on_every_slide(co):
    say = lambda t, role: co._ended(lines(t), role)[0]["text"]  # noqa: E731
    assert [say("6 things to do.", "cover"), say("Behind? Try 6 things", "cover"), say("Give it time", "moment"), say("Why wait?", "save")] == ["6 things to do", "Behind? Try 6 things.", "Give it time.", "Why wait?"]


def test_the_frame_is_around_a_thumbnail_not_on_it(co):
    im = Image.new("RGB", (1280, 720), (200, 30, 30))
    im.paste((30, 200, 30), (0, 712, 1280, 720))         # words right at the bottom edge
    f = co.ce.root() / "t.jpg"
    f.parent.mkdir(parents=True, exist_ok=True)
    im.save(f, quality=95)
    p = co._Page([{}], {}, {"host": "H", "guest": ""})
    p.picture(0, {"file": f}, (100, 100, 740, 460))
    r, g, _ = p.im.getpixel((400, 460 - 7))
    assert g > r


def test_a_guest_without_words_is_not_on_slide_1(co):
    k = started(co)
    ids, sid = [m["id"] for m in k["moments"]], k["podcasts"][0]["id"]

    def on_it():
        c = co.make(k["id"], ids, background=False)["compilations"][0]["carousels"][0]
        assert c["status"] == "ready", c["message"]
        return len(c["slides"][0]["pics"])
    before = on_it()
    for m in k["moments"]:
        if m["sid"] == sid:
            co.said_by(k["id"], m["id"], "host")
    assert on_it() == before - 1


def test_the_year_end_look_has_both_people_and_the_thumbnail(co):
    k = started(co, look="trio")
    c = co.make(k["id"], [m["id"] for m in k["moments"]], background=False)["compilations"][0]["carousels"][0]
    assert c["status"] == "ready", c["message"]
    whole = co.ce.load()
    who = {x["id"]: w for s in whole["sources"] for w, some in s["stills"].items() for x in some}
    for x in c["slides"][1:5]:
        assert [who.get(p, "flat") for p in x["pics"]] == ["guest", "host", "flat"]      # from the left, the thumbnail in front
        assert x["pics"][2] in {f["id"] for s in whole["sources"] if s["id"] == x["sid"] for f in s["flat"]}
    assert all(p.startswith("f") for p in c["slides"][0]["pics"]) and len(c["slides"][0]["pics"]) == 2
    stills = co._all(whole["sources"])
    assert {stills[p]["who"] for p in c["slides"][1]["pics"][:2]} == {"guest", "host"}


def test_ten_thumbnails_on_slide_1_stay_on_slide_1(co, tmp_path):
    f = tmp_path / "t.jpg"
    f.write_bytes(jpg())
    x = {"role": "cover", "lead": "", "lines": lines("10 lines"), "key": False, "pics": list("abcdefghij"), "quote": None, "name": "", "sid": ""}
    p = co._Page([x, {**x, "role": "save", "pics": []}], {i: {"id": i, "file": f} for i in x["pics"]}, {"host": "H", "guest": ""})
    before = p.im.crop((co.cd.W, 0, 2 * co.cd.W, co.cd.H)).tobytes()
    p.cover(x)
    assert p.im.crop((co.cd.W, 0, 2 * co.cd.W, co.cd.H)).tobytes() == before
    assert p.im.convert("RGB").getpixel((540, co.TOP + 80)) == p.im.convert("RGB").getpixel((540, co.TOP + 90))      # a picture is there


def test_a_year_end_heading_may_be_a_little_longer(co):
    c = {"picked": [{"id": "m1", "sid": "s1", "at": 1, "quote": {"who": "guest", "words": "x", "english": "x"}}]}
    said = [{"text": t, "yellow": i == 2} for i, t in enumerate(("You don't need a safer", "year. You need to stop", "being afraid to fall."))]
    raw = {"cover": {"lines": lines("1 line for you")}, "slides": [{"id": "m1", "lines": said, "story": "His family is rich. He refused to go home."}], "save": {"lines": lines("Save this.")}}
    assert not co.check(raw, c, [{"id": "s1", "guest": "X"}])[1]
    raw["save"]["lines"] = said
    assert any("12 words" in b for b in co.check(raw, c, [{"id": "s1", "guest": "X"}])[1])


def test_a_hand_cut_off_by_the_thumbnail_does_not_float(co, tmp_path):
    import numpy as np
    from PIL import ImageDraw
    im = Image.new("RGBA", (1000, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((300, 100, 500, 350), fill=(200, 150, 120, 255))            # head, body and, only joined to them low down, a raised hand
    d.rectangle((250, 340, 550, 800), fill=(200, 150, 120, 255))
    d.rectangle((250, 650, 900, 800), fill=(200, 150, 120, 255))
    d.rectangle((800, 300, 900, 800), fill=(200, 150, 120, 255))
    d.rectangle((540, 360, 810, 420), fill=(200, 150, 120, 70))           # and a faint leftover between them
    d.rectangle((510, 200, 560, 204), fill=(200, 150, 120, 120))          # thin glasses, faint, a piece of them on its own
    d.rectangle((548, 200, 560, 230), fill=(200, 150, 120, 255))
    im.save(tmp_path / "a.png")
    x = {"role": "save", "lead": "", "lines": [], "key": False, "pics": [], "quote": None, "name": "", "sid": ""}
    still = {"cut": tmp_path / "a.png", "face": [0.32, 0.18, 0.16, 0.25]}

    def hand(front):
        p = co._Page([x], {}, {"host": "H", "guest": ""})
        p.beside(0, still, 400, 325, 250, 900, front)
        rim = np.asarray(p.im.convert("RGB").crop((500, 250, 580, 370))).max(axis=2)
        assert (rim > 120).sum() > 200 and ((rim > 60) & (rim < 125)).sum() > 60
        return max(p.im.convert("RGB").getpixel((850, 460))), max(p.im.convert("RGB").getpixel((400, 325)))
    assert min(hand((0, 0, 0, 0))) > 120                                  # nothing in front: all of it stays
    got = hand((560, 500, 1000, 900))
    assert got[0] < 60 and got[1] > 120


def test_who_looks_to_the_middle_comes_first(co):
    s = {"stills": {"guest": [{"id": "a", "turn": -0.4}, {"id": "b", "turn": 0.0}, {"id": "c", "turn": 0.4}], "host": [{"id": "d", "turn": 0.4}, {"id": "e", "turn": -0.4}]}}
    assert co._facing(s, "guest") == ["c", "b", "a"] and co._facing(s, "host") == ["e", "d"]


def test_no_sheet_is_missed_in_the_year_end_look(co):
    k = started(co, look="trio")
    co.make(k["id"], [m["id"] for m in k["moments"]], background=False)
    assert "nothing to report about that" in next(t for t in co.asked if "COMPILATION" in t)
