"""Stills of Himeesh and the guest from the clip itself (app/clip_covers_stills.py). Shashank, 2026-12-22: "can't it take
screenshots from the uploaded clips?" and "this is himeesh, make sure the bot remembers his face".

Pretend people (made-up signatures and clothes) in a small generated video; no real face is in these tests, nor in the
code: the repository is public, and what the bot remembers stays in the workspace. Same tiny workspace and canned Claude as
test_clip_covers.py."""
import json
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pytest

from test_clip_covers import FakeClaude, _photo, _plan, cc  # noqa: F401 - cc is a fixture


@pytest.fixture()
def cs(cc, monkeypatch):
    from app import clip_covers_stills
    monkeypatch.setattr(cc, "_face_box_haar", lambda im: (0.4, 0.15, 0.22, 0.3))      # no face is in these generated pictures: say one is
    assert clip_covers_stills.works()        # both models ship with the code
    return clip_covers_stills


def _rng(*what):
    return np.random.default_rng(zlib.crc32(repr(what).encode()))


def _unit(v):
    return (v / np.linalg.norm(v)).astype(np.float32)


def face(who: str, t: float, wears: str = "", **more) -> dict:
    """One face in the clip: the same person's signatures are about 0.8 alike, two people's about 0."""
    return {"sig": _unit(_unit(_rng(who).normal(size=128)) + 0.5 * _unit(_rng(who, t).normal(size=128))),
            "wear": _unit(_unit(_rng(wears or f"{who}'s shirt").uniform(size=64) ** 12) + 0.2 * _unit(_rng(who, t, 1).uniform(size=64))),
            "look": _rng(who, t, 2).normal(size=103) / 10, "fh": 0.5, "turn": 0.2, "sharp": 100.0, "cut": False, "alone": True,
            "box": [0.3, 0.2, 0.3, 0.4], "t": float(t), "wide": True, **more}


def talk(host: str = "Himeesh", guest: str = "Dean Graziosi", n: int = 20) -> list[dict]:
    """A conversation: the two take turns on screen."""
    return [face(host if i % 2 else guest, i * 1.5) for i in range(2 * n)]


@pytest.fixture(scope="session")
def video(tmp_path_factory) -> Path:
    f = tmp_path_factory.mktemp("clip") / "talk.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=10:duration=62", "-g", "10",
                    "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


class Bot(FakeClaude):
    """Canned Claude that plans with whatever photos there are by then, and knows (or doesn't) the guest's name."""

    def __init__(self, cc, name=""):
        super().__init__(cc, [])
        self.name = name

    def __call__(self, folder, text):
        if text.startswith("Who is the guest"):
            self.asked.append(text)
            return json.dumps({"guest": self.name})
        if "You plan the covers" in text:
            p = _plan(self.cc)
            p["guest"] = json.loads((folder / "photos.json").read_text(encoding="utf-8"))[p["options"][0]["guest_photo"]]["person"] \
                if p["options"][0]["guest_photo"] else ""
            self.plans = [p]
        return super().__call__(folder, text)


def _plan(cc):          # noqa: F811 - like test_clip_covers._plan, for a guest who may have any name
    st = cc.load()
    guest = next((x["name"] for x in cc.people() if not x["host"]), "")
    him, them = cc.ordered_photos("Himeesh", "serious", st, "host"), cc.ordered_photos(guest, "serious", st, "guest")
    pic = {"show": "a city at night", "articles": ["City"], "search": ["city"], "who": "", "from": "x"}
    return {"mood": "serious", "pillar": "other", "why": "why", "line": "line", "guest": guest,
            "backdrop": {"famous": [], "scene": "", "scene_search": ""},
            "options": [{"layout": "duo", "hook": h, "accent": h.split()[-1], "host_photo": (him or [""])[0], "guest_photo": (them or [""])[0],
                         "why": "x", "story": "beginning to result", "left_picture": pic, "right_picture": pic} for h in ("He lost it", "Nobody saw this", "What happened next")]}


def _add(cc, video: Path, name: str) -> str:
    f = cc.inbox() / f"{name}.mp4"
    f.write_bytes(video.read_bytes() + name.encode())       # each clip its own content
    cc.check_inbox()
    return next(c["id"] for c in cc.load()["clips"] if c["name"] == name)


@pytest.fixture()
def bot(cc, cs, monkeypatch):
    """The bot with the clip's faces given, everything else real: finding who is who, saving stills, planning, drawing."""
    def go(faces, name=""):
        monkeypatch.setattr(cs, "_look", lambda video, d, eyes: [dict(f) for f in faces])
        fake = Bot(cc, name)
        monkeypatch.setattr(cc, "_ask", fake)
        cc.set_settings(makes="youtube")
        return fake
    return go


# ------------------------------------------------------------------ who is who

def test_the_host_is_found_by_his_remembered_face(cc, cs):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    poster = [face("Poster", i, fh=0.15) for i in range(4)]
    mine, theirs, known = cs._who(cs._groups(talk() + poster))
    assert len(mine) == 20 and len(theirs) == 20 and known == ""
    assert max(float(f["sig"] @ _unit(_rng("Dean Graziosi").normal(size=128))) for f in mine) < 0.4
    # someone who was in an earlier clip is recognised too
    cs.remember("Dean Graziosi", [face("Dean Graziosi", 900 + i)["sig"] for i in range(6)], clip="earlier")
    assert cs._who(cs._groups(talk()))[2] == "Dean Graziosi"
    # nobody else in the clip: no guest, and the poster doesn't become one
    mine, theirs, _ = cs._who(cs._groups([face("Himeesh", i) for i in range(9)] + poster[:2]))
    assert len(mine) == 9 and theirs == []


def test_a_face_it_is_not_sure_about_is_used_for_nobody(cc, cs):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    him, other = (_unit(_rng(x).normal(size=128)) for x in ("Himeesh", "Somebody"))
    unsure = [face("Himeesh", 200 + i) | {"sig": _unit(0.47 * him + 0.88 * other + 0.05 * _rng(i).normal(size=128) / 11)} for i in range(5)]
    assert 0.4 < cs._like(unsure, cs._memory()["Himeesh"]) < 0.5
    mine, theirs, _ = cs._who(cs._groups(talk() + unsure))
    assert len(mine) == 20 and len(theirs) == 20 and all(f["t"] < 200 for f in mine + theirs)


def test_a_promo_at_the_end_or_in_the_middle_is_left_out(cc, cs):
    faces = talk()
    him, dean = faces[1::2], faces[0::2]
    after = [face("Himeesh", 80 + i) for i in range(30)]                     # longer than his part in the talk, same shirt
    middle = [face("Himeesh", 20.2 + i / 10, wears="a black T-shirt") for i in range(5)]
    kept = cs._in_the_talk(sorted(him + after + middle, key=lambda f: f["t"]), dean)
    assert [f["t"] for f in kept] == [f["t"] for f in him]


def test_the_stills_are_large_sharp_whole_and_different(cc, cs):
    good = [face("Himeesh", i * 2) for i in range(30)]
    small = [face("Himeesh", i * 2, fh=0.1) for i in range(5)]
    assert len(cs._best(small, 720)) == 5                                    # soft, but better than none
    bad = [face("Himeesh", 100, cut=True), face("Himeesh", 101, sharp=20.0), face("Himeesh", 102, fh=0.05), face("Himeesh", 103, alone=False)]
    same = [face("Himeesh", 0.4 + i / 10) for i in range(8)]                 # the same second again and again
    got = cs._best(good + bad + same, 1080)
    assert len(got) == cs.WANT and all(f["t"] < 100 for f in got) and got == sorted(got, key=lambda f: f["t"])
    assert min(b["t"] - a["t"] for a, b in zip(got, got[1:])) >= 1.5
    assert cs._best([face("Himeesh", 1, cut=True)], 1080) == []


# ------------------------------------------------------------------ remembering

def test_what_it_remembers_is_numbers_in_the_workspace(cc, cs):
    first = face("Himeesh", 1)["sig"]
    cs.remember("Himeesh", [first, first, face("Himeesh", 2)["sig"]])
    k = json.loads((cc.root() / "Faces" / "Himeesh.json").read_text())
    assert len(k["confirmed"]) == 2 and len(k["confirmed"][0]) == 128 and k["seen"] == {}      # the same look isn't kept twice
    for i in range(12):
        cs.remember("Himeesh", [face("Himeesh", 50 + i)["sig"]], clip=f"clip {i}")
    k = cs._known("Himeesh")
    assert len(k["confirmed"]) == 2 and len(k["seen"]) == cs.CLIPS and "clip 11" in k["seen"]  # its own finds never push those out
    (cc.root() / "Faces" / "Himeesh.json").write_text("broken")
    assert cs._memory() == {}
    # nothing about a face is in the code: the repository is public
    assert not [p for p in Path(cs.__file__).parent.rglob("*") if p.suffix in (".json", ".npy", ".npz") and "face" in p.name.lower()]


def test_photos_someone_files_under_a_name_teach_the_face(cc, cs):
    _photo(cc.photos_dir() / "Himeesh" / "h1.jpg")
    _photo(cc.photos_dir() / "Himeesh" / cc.STILLS / "clip at 0m01s.jpg", (1, 2, 3))
    looked = []

    class Eyes:
        def faces(self, im):
            looked.append(im.size)
            return [face("Himeesh", len(looked))]
    cs._learn_from_photos(Eyes())
    cs._learn_from_photos(Eyes())
    assert len(looked) == 1 and len(cs._known("Himeesh")["confirmed"]) == 1       # once, and never from its own stills


# ------------------------------------------------------------------ through the bot

def test_covers_without_adding_a_single_photo(cc, cs, bot, video, monkeypatch):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    fake = bot(talk() + [face("Himeesh", 61.5, wears="a black T-shirt")], name="Dean Graziosi")
    cid = _add(cc, video, "Money fears part 1")
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert c["guest"] == "Dean Graziosi" and c["stills"]["host"] == cs.WANT and c["stills"]["guest"] == cs.WANT
    people = {p["name"]: p for p in cc.people()}
    assert people["Himeesh"]["stills"] == cs.WANT and people["Himeesh"]["photos"] == 0
    files = sorted((cc.photos_dir() / "Himeesh" / cc.STILLS).iterdir())
    assert len(files) == cs.WANT and files[0].name.startswith("Money fears part 1 at 0m")
    st = cc.load()
    for o in c["options"]:
        assert st["photos"][o["host_photo"]]["still"]["clip"] == c["sha"] and st["photos"][o["guest_photo"]]["person"] == "Dean Graziosi"
    assert len({o["host_photo"] for o in c["options"]}) == 3                      # three covers, three different moments
    told = json.loads((cc.root() / "work" / cid / "plan" / "photos.json").read_text(encoding="utf-8"))
    assert {v["from"] for v in told.values()} == {"this clip"}
    # making new covers takes no stills again; the next clip recognises the guest without asking for a name
    monkeypatch.setattr(cs, "_look", lambda *a: pytest.fail("the clip was gone through twice"))
    cc.make(cid, background=False)
    assert cc.get(cid)["status"] == "ready"
    fake = bot(talk(n=12))
    two = _add(cc, video, "Part 2")
    cc.make(two, background=False)
    assert cc.get(two)["guest"] == "Dean Graziosi" and not any(x.startswith("Who is the guest") for x in fake.asked)
    told = json.loads((cc.root() / "work" / two / "plan" / "photos.json").read_text(encoding="utf-8"))
    assert {v["from"] for v in told.values()} == {"this clip", "another clip with this guest"}


def test_a_still_never_goes_with_another_guest_and_own_photos_come_first(cc, cs, bot, video):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    bot(talk(), name="Dean Graziosi")
    one = _add(cc, video, "Dean 1")
    cc.make(one, background=False)
    bot(talk(guest="Ritu Agarwal", n=12), name="Ritu Agarwal")
    two = _add(cc, video, "Ritu 1")
    cc.make(two, background=False)
    st, a, b = cc.load(), cc.get(one), cc.get(two)
    his = cc.ordered_photos("Himeesh", "serious", st, "host", b)
    assert his and all(st["photos"][k]["still"]["guest"] == "Ritu Agarwal" for k in his)     # other clothes, another studio
    assert {st["photos"][k]["still"]["clip"] for k in cc.ordered_photos("Himeesh", "serious", st, "host", a)} == {a["sha"]}
    assert "Dean Graziosi" not in {v["person"] for v in cc.photo_tags(("Himeesh", "Ritu Agarwal"), b).values()}
    # a photo someone added is offered everywhere, before the stills that fit as well
    _photo(cc.photos_dir() / "Himeesh" / "studio portrait.jpg")
    cc.scan_photos()
    with cc._lock:
        st = cc.load()
        own = next(k for k, v in st["photos"].items() if not v.get("still"))
        for v in st["photos"].values():
            v.update(expression="serious", facing="picture-left", gaze="off camera left", talking=False, usable=True, face=[0.3, 0.2, 0.3, 0.4],
                     face_px=500, head_cut=False)
        cc.save(st)
    assert [cc.ordered_photos("Himeesh", "serious", st, "host", x)[0] for x in (a, b)] == [own, own]


def test_stills_are_taken_also_when_the_team_gave_photos(cc, cs, bot, video):
    """Shashank, 2026-12-29: "That does not mean that the bot does not take screenshots from the uploaded clips it will still do that"."""
    for i in range(14):
        _photo(cc.photos_dir() / "Himeesh" / f"h{i}.jpg", (60 + 14 * i, 90, 80))
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    bot(talk(), name="Dean Graziosi")
    cid = _add(cc, video, "Dean 1")
    cc.make(cid, background=False)
    assert cc.get(cid)["stills"]["host"] == cs.WANT and cc.get(cid)["stills"]["guest"] == cs.WANT


def test_it_asks_once_who_the_host_is_on_a_new_computer(cc, cs, bot, video):
    bot(talk(), name="Dean Graziosi")
    one, two = _add(cc, video, "Dean 1"), _add(cc, video, "Dean 2")
    cc.make_all_new(background=False)
    c = cc.get(one)
    assert c["status"] == "asking" and "Which one is Himeesh?" in c["message"] and len(c["faces"]) == 2
    assert all((cc.root() / f).is_file() for f in c["faces"]) and cc.get(two)["status"] == "asking"
    with pytest.raises(cc.CoverProblem):
        cs.this_is_host(one, 7, background=False)
    cs.this_is_host(two, None, background=False)                                             # "Himeesh isn't in this clip"
    assert cc.get(two)["status"] == "ready" and cc.get(two)["stills"]["host"] == 0 and cs._known("Himeesh")["confirmed"] == []
    two = _add(cc, video, "Dean 3")
    cc.make(two, background=False)
    assert cc.get(two)["status"] == "asking"
    who = json.loads((cc.root() / "work" / one / "stills" / "who.json").read_text())
    him = _unit(_rng("Himeesh").normal(size=128))
    i = next(i for i, sigs in enumerate(who) if float(np.array(sigs[0]) @ him) > 0.5)
    cs.this_is_host(one, i, background=False)
    assert cc.get(one)["status"] == cc.get(two)["status"] == "ready"                         # one click for both clips
    assert cc.get(one)["guest"] == "Dean Graziosi" and len(cs._known("Himeesh")["confirmed"]) >= 10
    with pytest.raises(cc.CoverProblem):
        cs.this_is_host(one, 0, background=False)


def test_a_guest_whose_name_is_not_in_the_clip(cc, cs, bot, video):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    bot(talk(), name="")
    cid = _add(cc, video, "clip 0042")
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready" and c["guest"] == "Guest of clip 0042" and "type it under Guest" in c["message"]
    assert cc.shown_guest(c) == "" and next(p for p in cc.people() if not p["host"])["unknown"]      # never "Ft. Guest of…"
    before = [(o["guest_photo"], o["host_photo"], o["hook"]) for o in c["options"]]
    with pytest.raises(cc.CoverProblem):
        cc.set_guest(cid, "himeesh")
    with pytest.raises(cc.CoverProblem):
        cc.set_guest(cid, " / ")
    c = cc.set_guest(cid, "  Dean   Graziosi ")
    assert c["guest"] == "Dean Graziosi" and [(o["guest_photo"], o["host_photo"], o["hook"]) for o in c["options"]] == before
    assert not (cc.photos_dir() / "Guest of clip 0042").exists() and not cs._file("Guest of clip 0042").exists()
    assert len(list((cc.photos_dir() / "Dean Graziosi" / cc.STILLS).iterdir())) == cs.WANT
    st = cc.load()
    assert {v["still"]["guest"] for v in st["photos"].values()} == {"Dean Graziosi"} and all((cc.root() / v["file"]).is_file() for v in st["photos"].values())
    # the name was given by a person, so the next clip knows them
    assert len(cs._known("Dean Graziosi")["confirmed"]) >= 8
    assert cs._who(cs._groups(talk(n=8)))[2] == "Dean Graziosi"
    assert cc.set_guest(cid, "dean graziosi")["guest"] == "Dean Graziosi"                             # no second folder


def test_a_clip_without_a_clear_face_still_gets_covers(cc, cs, bot, video, monkeypatch):
    _photo(cc.photos_dir() / "Himeesh" / "h1.jpg")
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    bot([])
    cid = _add(cc, video, "voice only")
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert "wasn't seen clearly" in c["message"] and c["guest"] == ""

    def broken(*a):
        raise cc.CoverProblem("The clip's video can't be read.")
    monkeypatch.setattr(cs, "_look", broken)
    two = _add(cc, video, "broken")
    cc.make(two, background=False)
    assert cc.get(two)["status"] == "ready" and "No stills could be taken" in cc.get(two)["message"]


# ------------------------------------------------------------------ reading the video

def test_frames_come_with_their_times(cc, cs, video, tmp_path):
    (tmp_path / "k").mkdir()
    keys = cs._pull(video, tmp_path / "k", 0, True)
    assert [round(t, 1) for t, _ in keys[:4]] == [0.0, 1.0, 2.0, 3.0] and len(keys) == 62
    every = cs._pull(video, tmp_path / "k", 2.5, False)
    assert [round(t, 1) for t, _ in every[:3]] == [0.0, 2.5, 5.0] and len(every) == 25 == len(list((tmp_path / "k").glob("f*.jpg")))
    assert cs._height(video) == 360
    assert cs._grab(video, 12.0, tmp_path / "a.jpg") and cs._grab(video, 13.0, tmp_path / "b.jpg")
    assert (tmp_path / "a.jpg").read_bytes() != (tmp_path / "b.jpg").read_bytes()


def test_the_models_find_no_face_where_there_is_none(cc, cs, video, tmp_path):
    assert cs._look(video, tmp_path / "x", cs._Eyes()) == []


# ------------------------------------------------------------------ a still that is in the way

def test_a_stretched_arm_is_noticed_and_a_hand_at_the_chin_is_not(cc, cs, monkeypatch):
    from PIL import Image, ImageDraw
    from app import clip_covers_youtube as yt

    def person(*hand):
        a = Image.new("L", (1920, 1080), 0)
        d = ImageDraw.Draw(a)
        d.ellipse((500, 200, 740, 520), fill=255)              # the head
        d.polygon([(560, 500), (680, 500), (900, 700), (900, 1080), (340, 1080), (340, 700)], fill=255)
        if hand:
            d.rectangle(hand, fill=255)
        return {"pre": Image.merge("RGBA", (a, a, a, a)), "a": a, "room": None}
    _photo(cc.photos_dir() / "Himeesh" / "h.jpg")
    st = {"photos": {"k": {"person": "Dean", "file": "People Photos/Himeesh/h.jpg", "face": (500 / 1920, 200 / 1080, 240 / 1920, 320 / 1080),
                           "facing": "picture-right"}}}
    for hand, arm in (((), False), ((700, 420, 780, 560), False), ((900, 440, 1150, 520), True)):
        monkeypatch.setattr(yt, "layers", lambda src, hand=hand: person(*hand))
        assert yt._place(st, "k", "guest")["arm"] is arm, hand
        st["photos"]["k"]["facing"] = "picture-left"                             # mirrored, and on the other side, it is the same
        assert yt._place(st, "k", "host")["arm"] is False or hand[:1] == (900,)
        st["photos"]["k"]["facing"] = "picture-right"


def test_a_still_in_the_way_gives_way_to_the_next_best(cc, cs, bot, video, monkeypatch):
    cs.remember("Himeesh", [face("Himeesh", 900 + i)["sig"] for i in range(6)])
    bot(talk(), name="Dean Graziosi")
    cid = _add(cc, video, "Dean 1")
    cc.make(cid, background=False)
    before = cc.get(cid)["options"]
    bad = {before[1]["guest_photo"]}
    drawn = []

    def draw(cid, n):
        drawn.append(n)
        with cc._lock:
            st = cc.load()
            o = cc._opt(cc._clip(st, cid), n)
            hit = o["guest_photo"] in bad
            o["checks"]["youtube"]["spacing"] = {"ok": not hit, "note": "", "who": ["guest"] if hit else []}
            cc.save(st)
    monkeypatch.setattr(cc, "draw_option", draw)
    draw(cid, 2)
    drawn.clear()
    cc._fit_photos(cid)
    after = cc.get(cid)["options"]
    assert drawn == [2] and after[1]["guest_photo"] not in bad | {before[0]["guest_photo"], before[2]["guest_photo"]}
    assert [o["host_photo"] for o in after] == [o["host_photo"] for o in before] and after[0]["guest_photo"] == before[0]["guest_photo"]
    # when none of them fits, the one Claude chose stays, and the check says so
    bad |= {k for k, v in cc.load()["photos"].items() if v["person"] == "Dean Graziosi"}
    draw(cid, 2)
    was = cc.get(cid)["options"][1]["guest_photo"]
    cc._fit_photos(cid)
    assert cc.get(cid)["options"][1]["guest_photo"] == was and cc.get(cid)["options"][1]["checks"]["youtube"]["spacing"]["who"] == ["guest"]


# ------------------------------------------------------------------ stills from the very moments the covers are about

def test_stills_come_from_the_very_moments(cc, cs, video, monkeypatch):
    """The podcast team's head, 2026-12-24: the expressions look random, so someone has to check them by hand."""
    import shutil
    shutil.copyfile(video, cc.inbox() / "talk.mp4")
    c = cc.check_inbox()["clips"][0]
    cc._update(c["id"], guest="Dean Graziosi", transcript=[{"start": 0, "end": 60, "text": "x"}])
    for name in ("Himeesh", "Dean Graziosi"):
        cs.remember(name, [face(name, -i)["sig"] for i in range(1, 8)])
    asked = []

    def between(video, d, a, b, eyes):
        asked.append((a, b))
        out = []
        for i, t in enumerate(np.arange(a, b, 0.25)):
            out += [face("Dean Graziosi", t, turn=0.4 if i % 3 else 0.02), face("Himeesh", t, turn=-0.4), face("a passer-by", t, turn=0.4)]
        return out
    monkeypatch.setattr(cs, "_between", between)
    n = cs.at_moments(c["id"], cc.root() / "work" / c["id"], [{"start": 10.0, "end": 16.0, "what": ""}, None, {"start": 40.0, "end": 130.0, "what": ""}])
    st = cc.load()["photos"].values()
    assert n == len(st) and 8 <= n <= 4 * cs.MOMENT and {v["person"] for v in st} == {"Himeesh", "Dean Graziosi"}
    times = [v["still"]["t"] for v in st]
    assert all(9 <= t <= 19 or 39 <= t <= 40 + cs.LONGEST + 3 for t in times) and any(t < 20 for t in times) and any(t > 38 for t in times)
    assert len(asked) == 2 and all((v["still"]["t"] - asked[v["still"]["t"] > 30][0]) / 0.25 % 3 != 0 for v in st if v["person"] == "Dean Graziosi")      # never the ones at the camera
    # two covers about nearly the same stretch: it is looked through once
    asked.clear()
    cs.at_moments(c["id"], cc.root() / "work" / c["id"], [{"start": 10.0, "end": 16.0, "what": ""}, {"start": 14.0, "end": 20.0, "what": ""}])
    assert len(asked) == 1


def test_a_moment_nobody_can_be_seen_in_is_no_problem(cc, cs, video, monkeypatch):
    import shutil
    shutil.copyfile(video, cc.inbox() / "talk.mp4")
    c = cc.check_inbox()["clips"][0]
    m = [{"start": 10.0, "end": 12.0, "what": ""}]
    assert cs.at_moments(c["id"], cc.root() / "work" / c["id"], m) == 0            # nobody is remembered yet
    cs.remember("Himeesh", [face("Himeesh", 1)["sig"]])
    assert cs.at_moments(c["id"], cc.root() / "work" / c["id"], m) == 0            # and nobody is in this video
    assert cs.at_moments(c["id"], cc.root() / "work" / c["id"], [None]) == 0


def test_frames_of_one_stretch_come_with_the_clips_own_times(cc, cs, video, tmp_path):
    got = cs._pull(video, tmp_path, 0.25, False, 30.0, 3.0)
    times = [t for t, _ in got]
    assert len(got) == pytest.approx(11, abs=2) and times[0] == pytest.approx(30, abs=0.15) and times[-1] == pytest.approx(32.8, abs=0.3)
    # the still taken at that time is that very frame
    from PIL import Image, ImageChops, ImageStat
    t, small = got[5]
    assert cs._grab(video, t, tmp_path / "one.jpg")
    with Image.open(tmp_path / "one.jpg") as a, Image.open(small) as b:
        same = ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB").resize(a.size))).mean
    cs._grab(video, t + 1, tmp_path / "other.jpg")
    with Image.open(tmp_path / "other.jpg") as a, Image.open(small) as b:
        other = ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB").resize(a.size))).mean
    assert max(same) < 6 and max(other) > 1.2 * max(same)
