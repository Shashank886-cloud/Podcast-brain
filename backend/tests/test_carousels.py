"""The Carousel Engine (app/carousels.py): a link in, every topic with its directions, carousels by guest. Shashank, 2026-12-30.

Claude, the pictures and the transcript are canned here; the YouTube window has its own test with a stand-in page (test_carousels_youtube.py)."""
import json
import re
import zipfile
import io

import pytest
from PIL import Image, ImageDraw

SAID = ["Salary aati hai aur hum kharch kar dete hain", "bach gaye toh invest karenge", "lekin bachte hain hi nahi", "uska ek hissa pehle din nikaal do", "pehle hi din uska das percent",
        "kharche ki aadatein nahi paalni", "ye humein bachpan se sikhaya jaata hai", "main business family se hoon", "hisaab roz likhna hai", "udhaar lekar kuch mat kharido"]


def topic(name="Invest first", **kw):
    return {"kind": "point", "name": name, "point": "Take the money out first.", "start": "0:10", "end": "0:40", "score": 9, "why": "Everybody runs out.",
            "quote": {"who": "guest", "words": "Uska ek hissa pehle din nikaal do.", "english": "Take out one part on day one.", "from": SAID[3]},
            "angles": [{"name": "Mindset", "hook": ["You work hard.", "So why aren't you rich?"], "why": "x"}, {"name": "Fear", "hook": ["Where did it all go?"], "why": "x"}], **kw}


def listed(items=(8, 9, 3), n=3):
    return topic("Family money rules", kind="list", care="Ask the guest whether the word is fine.", items=[{"text": f"Rule {i}", "at": "0:20", "from": SAID[i] if i < len(SAID) else "never said by anyone at all"} for i in items],
                 angles=[{"name": "Who they are", "hook": [f"{n} family money secrets"], "why": "x"}])


def slide(text="Your money leaves first.", **kw):
    return {"lead": "", "lines": [{"text": text, "yellow": True}], "key": False, "quote": None, "story": "His father took his own part on the first day of every month.", "show": "none", "stills": {}, "pieces": [{"thing": "head", "amount": 0.5, "label": "Day 1", "change": "out"}],
            "others": [{"name": "Fear", "lines": [{"text": "Where did it go?", "yellow": True}]}], **kw}


def deck(first="You work hard.", **kw):
    q = topic()["quote"]
    return {"visual": "a head", "slides": [slide(first, show="both"), slide("It is gone by day 30.", show="guest"), slide("Pay yourself first.", key=True, quote=q), slide("Start with 10%.", show="host"),
                                           slide("Save this post.")], "directions": [{"name": "Self-worth", "hook": "You pay everyone. Except you.", "why": "x"}], **kw}


@pytest.fixture()
def ce(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "Podcast Brain").mkdir(parents=True)
    for k, v in {"PB_WORKSPACE": ws, "PB_SETTINGS": tmp_path / "s.json", "PB_TOOLS": tmp_path / "t.json"}.items():
        monkeypatch.setenv(k, str(v))
    from app import carousels, carousels_pictures, carousels_youtube, clip_covers, clip_covers_learning
    carousels.stranger = {"first": "You earn and it goes.", "obvious": "", "unclear": {}}
    answers, asked = [], []

    def ask(folder, text, minutes=60):
        asked.append(text)
        if text.startswith("Look at overview.jpg"):
            return '{"good": true}'
        if text.startswith("You are a stranger"):
            assert not list(folder.iterdir())            # only the words: nothing to look the story up in
            return json.dumps(carousels.stranger)
        if text.startswith("Look at") and "pictures of one person" in text:
            return json.dumps({"weak": carousels.weak})
        if text.startswith("You decide which topics"):
            ids = [t["id"] for t in json.loads((folder / "topics.json").read_text("utf-8"))]
            return json.dumps({"topics": [{"id": i, **(carousels.fits or {"fits": False, "why": "It is only an opinion."})} for i in ids]})
        assert answers, "No answer ready for: " + text[:200]
        return "```json\n" + json.dumps(answers.pop(0)) + "\n```"
    monkeypatch.setattr(clip_covers, "_ask", ask)
    monkeypatch.setattr(clip_covers_learning, "maybe", lambda *a, **k: None)
    said = [{"start": 4.0 * i, "end": 4.0 * i + 4, "text": t} for i, t in enumerate(SAID)]

    class Window:
        lost = False

        def __init__(self, vid, profile, say=None):
            self.info = {"title": "Money talk", "channel": "The show", "seconds": 40}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def transcript(self):
            return said

        def still(self, *a):
            return True

        def burst(self, *a):
            return []

    def find(frames, grab, d, **kw):
        out = {"known": ""}
        for who, turns in (("host", (-0.4, 0.4)), ("guest", (-0.4, 0.4))):
            out[who] = []
            for k, turn in enumerate(turns):
                im = Image.new("RGBA", (900, 700), (0, 0, 0, 0))
                ImageDraw.Draw(im).ellipse((350, 80, 550, 330), fill=(180, 140, 120, 255))
                ImageDraw.Draw(im).rectangle((250, 330, 650, 700), fill=(40, 60, 90, 255))
                im.save(d / f"{who[0]}{k}.png")
                im.convert("RGB").save(d / f"{who[0]}{k}.jpg")
                out[who].append({"id": f"{who[0]}{k}", "t": k, "file": f"{who[0]}{k}.jpg", "cut": f"{who[0]}{k}.png", "size": [1920, 1080], "face": [0.39, 0.12, 0.22, 0.35], "turn": turn})
        return out
    monkeypatch.setattr(carousels_youtube, "Window", Window)
    monkeypatch.setattr(carousels_youtube, "try_out", lambda profile: None)
    monkeypatch.setattr(carousels_pictures, "from_window", lambda *a: [])
    monkeypatch.setattr(carousels_pictures, "find", find)
    carousels._queue.clear()
    carousels._worker.update(thread=None, at=None)
    monkeypatch.setattr(carousels, "fits", None, raising=False)
    monkeypatch.setattr(carousels, "weak", {}, raising=False)
    carousels.answers, carousels.asked, carousels.said = answers, asked, said
    from app import carousels_setup
    carousels_setup.allow()
    return carousels


LINK = "https://www.youtube.com/watch?v=abcdefghijk"


def read(ce, *topics, **kw):
    ce.answers.append({"topics": list(topics) or [topic()]})
    return ce.add(LINK, guest=kw.pop("guest", "Dr. X"), background=False, **kw)["sources"][0]


def made(ce, first="You work hard.", **kw):
    s = read(ce)
    ce.answers.append(deck(first))
    return ce.make(s["id"], s["topics"][0]["id"], background=False, **kw)["guests"][0]["carousels"][0]


def test_nothing_opens_youtube_before_somebody_allowed_it(ce):
    from app import carousels_setup
    carousels_setup.allow(False)
    with pytest.raises(ce.CarouselProblem, match="allowed"):
        ce.add(LINK, background=False)
    assert not next(s for s in carousels_setup.status()["steps"] if s["id"] == "youtube")["ok"]


def test_topics_come_with_directions_and_nothing_is_made_yet(ce):
    s = read(ce)
    assert [a["name"] for a in s["topics"][0]["angles"]] == ["Mindset", "Fear"] and s["topics"][0]["quote"]["words"]
    assert ce.status()["guests"] == [] and s["status"] == "ready"
    assert "none is recommended as an explainer" in s["message"]


def test_a_quote_nobody_said_never_gets_through(ce):
    bad = topic("Made up")
    bad["quote"] = {**bad["quote"], "from": "crypto will make you a billionaire tomorrow morning"}
    s = read(ce, topic(), topic("Also real"), bad)
    assert [t["name"] for t in s["topics"]] == ["Invest first", "Also real"]


def test_a_list_counts_only_what_was_really_said(ce):
    """"5 money secrets": an item that isn't in the video goes, and the number on slide 1 goes down with it."""
    t = next(t for t in read(ce, topic(), listed((8, 9, 3, 99), 4))["topics"] if t["kind"] == "list")
    assert len(t["items"]) == 3 and t["angles"][0]["hook"] == ["3 family money secrets"] and t["care"]


def test_a_list_gets_one_numbered_slide_for_each_item(ce):
    s = read(ce, listed())
    d = deck("3 money secrets")
    d["slides"] = [d["slides"][0]] + [slide(f"Rule number {k}.", lead=str(k), key=k == 2, show="host" if k == 1 else "none") for k in (1, 2, 3)] + [slide("Save this post.")]
    wrong = {**d, "slides": d["slides"][:3] + d["slides"][4:]}
    ce.answers += [wrong, d]
    c = ce.make(s["id"], s["topics"][0]["id"], background=False)["guests"][0]["carousels"][0]
    assert [x["lead"] for x in c["slides"][:-1]] == ["", "1", "2", "3", ""] and c["slides"][-1]["end"] and "leads 1 to 3" in " ".join(ce.asked)


def test_a_whole_podcast_is_read_in_parts_and_then_compared(ce, monkeypatch):
    monkeypatch.setattr(ce, "PART_S", 10)
    monkeypatch.setattr(ce, "OVERLAP_S", 2)
    def ask(folder, text):
        ce.asked.append(text)
        got = [listed()] if text.startswith("You find LIST") else [topic("Invest first", score=6)] if text.startswith("Several readers") else None
        if got is None:                                       # a reader quotes from its own part
            t, line = topic(f"T{len(ce.asked)}"), (folder / re.search(r"part_\d+\.txt", text)[0]).read_text("utf-8").splitlines()[1].split("] ")[1]
            got = [{**t, "quote": {**t["quote"], "from": line}}]
        return "```json\n" + json.dumps({"topics": got}) + "\n```"
    monkeypatch.setattr(ce.cc, "_ask", ask)
    s = ce.add(LINK, size="whole", background=False)["sources"][0]
    assert {t["name"] for t in s["topics"]} == {"Invest first", "Family money rules"}
    assert sum(a.startswith("You find the topics") for a in ce.asked) >= 3


def test_a_carousel_is_kept_by_guest_in_a_folder_of_its_own(ce):
    c = made(ce)
    d = ce.saved_dir() / "Dr. X" / "Invest first"
    assert c["status"] == "ready", c["message"]
    assert sorted(p.name for p in d.iterdir()) == [f"Slide {k}.png" for k in range(1, 7)]
    assert Image.open(d / "Slide 1.png").size == (1080, 1350)
    s = ce.load()["sources"][0]
    ce.set_guest(s["id"], "Dr. Y")
    assert (ce.saved_dir() / "Dr. Y" / "Invest first" / "Slide 5.png").exists() and not (ce.saved_dir() / "Dr. X").exists()


def test_two_on_a_slide_look_at_each_other_and_the_host_is_on_slide_1(ce):
    st = made(ce)["slides"][0]
    assert st["show"] == "both"
    turn = {x["id"]: x["turn"] for v in ce.load()["sources"][0]["stills"].values() for x in v}
    assert turn[st["stills"]["guest"]] * turn[st["stills"]["host"]] < 0


def test_ones_own_direction_reaches_claude(ce):
    made(ce, direction="include mindset")
    assert any("include mindset" in a and a.startswith("You write one") for a in ce.asked)


def test_edit_text_types_words_and_goes_back(ce):
    c = made(ce)
    ce.type_words(c["id"], 2, lines=[{"text": "Gone by day 20.", "yellow": True}])
    now = ce.status()["guests"][0]["carousels"][0]
    assert now["slides"][1]["lines"][0]["text"] == "Gone by day 20." and len(now["versions"]) == 2
    back = ce.go_to(c["id"], 1)["guests"][0]["carousels"][0]
    assert back["slides"][1]["lines"][0]["text"] == "It is gone by day 30."
    with pytest.raises(ce.CarouselProblem, match="English"):
        ce.type_words(c["id"], 2, lines=[{"text": "पैसा"}])


def test_steering_the_whole_carousel_is_read_first_and_drawn_only_after_a_yes(ce):
    c = made(ce)
    ce.answers.append(deck("Your mind spends first.", note="All of it follows mindset now."))
    now = ce.steer(c["id"], "include mindset", background=False)["guests"][0]["carousels"][0]
    assert now["draft"]["slides"] and now["slides"][0]["lines"][0]["text"] == "You work hard." and len(now["versions"]) == 1
    now = ce.use_draft(c["id"])["guests"][0]["carousels"][0]
    assert now["slides"][0]["lines"][0]["text"] == "Your mind spends first." and not now["draft"]


def test_steering_one_slide_gives_texts_to_pick_from(ce):
    c = made(ce)
    ce.answers.append({"texts": [{"name": "Mindset", "lines": [{"text": "Your mind spent it.", "yellow": True}]}, {"name": "Too long", "lines": [{"text": "x" * 50}]}], "note": ""})
    now = ce.steer(c["id"], "mindset", n=2, background=False)["guests"][0]["carousels"][0]
    assert [t["name"] for t in now["draft"]["texts"]] == ["Mindset"]


def test_it_learns_from_the_choices(ce):
    c = made(ce)
    s = ce.load()["sources"][0]
    ce.drop_topic(s["id"], s["topics"][0]["id"])
    ce.as_zip(c["id"])
    from app import clip_covers_learning as learning
    said = " ".join(x["what"] for x in learning.load(ce.book())["choices"])
    assert "Picked the topic" in said and "Said no to the topic" in said and "Downloaded" in said
    assert not learning.load()["choices"]                         # and Clip covers keeps its own list


def test_download_and_delete(ce):
    c = made(ce)
    data, name = ce.as_zip(c["id"])
    assert name == "Invest first.zip" and len(zipfile.ZipFile(io.BytesIO(data)).namelist()) == 6             # and the one with the logo
    with pytest.raises(ce.CarouselProblem, match="Delete those first"):
        ce.remove(c["source"])
    ce.remove(c["id"])
    assert not (ce.saved_dir() / "Dr. X").exists()


def test_a_failed_video_says_why_and_can_be_tried_again(ce):
    s = ce.add(LINK, background=False)["sources"][0] if ce.answers.append({"topics": []}) is None else None
    assert s["status"] == "failed" and "no topic" in s["message"]
    ce.answers.append({"topics": [topic()]})
    assert ce.again(s["id"], background=False)["sources"][0]["status"] == "ready"


def test_what_was_running_when_it_closed_can_be_started_again(ce):
    s = read(ce)
    ce._update(s["id"], status="working")
    ce.recover()
    assert ce.get(s["id"])["status"] == "ready" and "closed" in ce.get(s["id"])["message"]


def test_a_carousel_counts_as_made_only_when_it_is(ce):
    s = read(ce)
    ce._queue.append(("x", None))                        # something else is running
    try:
        with ce._lock:
            st = ce.load()
            st["carousels"].insert(0, {"id": "c1", "source": s["id"], "topic": s["topics"][0]["id"], "title": "x", "angle": None, "direction": "", "made_at": "2026-12-30T10:00:00", "status": "waiting",
                                       "message": "", "versions": [], "shown": 0, "ways": [], "draft": None, "folder": ""})
            ce.save(st)
        assert ce.status()["sources"][0]["carousels"] == 0
    finally:
        ce._queue.clear()


def test_a_video_that_stopped_loading_keeps_its_topics(ce, monkeypatch):
    from app import carousels_pictures, carousels_youtube
    good = carousels_pictures.find
    monkeypatch.setattr(carousels_pictures, "find", lambda *a, **k: {"known": "", "host": [], "guest": []})
    monkeypatch.setattr(carousels_youtube.Window, "lost", True)
    s = read(ce)
    assert s["topics"] and s["trouble"] and "getting stuck" in s["message"]
    monkeypatch.setattr(carousels_pictures, "find", good)
    monkeypatch.setattr(carousels_youtube.Window, "lost", False)
    s = ce.again(s["id"], background=False)["sources"][0]
    assert s["stills"]["guest"] and s["status"] == "ready" and not s["trouble"]


def test_new_pictures_replace_soft_ones_and_the_carousel_still_opens(ce):
    c = made(ce)
    s = ce.load()["sources"][0]
    assert ce._seen(s)
    old = s["stills"]["guest"][0]
    old["size"] = [854, 480]
    assert not ce._seen(s)                               # taken in 480p: not good enough any more
    before = ce._work(s["id"]) / old["file"]
    before.write_bytes(b"old")
    ce.again(s["id"], pictures_too=True, background=False)
    s = ce.load()["sources"][0]
    assert ce._seen(s) and before.read_bytes() != b"old" and s["topics"]
    st = ce.type_words(c["id"], 2, lines=[{"text": "Other words here.", "yellow": True}])
    assert st["guests"][0]["carousels"][0]["slides"]


def test_a_soft_still_is_enlarged(tmp_path):
    from PIL import Image
    from app import carousels_pictures as cp
    f = tmp_path / "a.jpg"
    Image.new("RGB", (854, 480), (90, 60, 40)).save(f)
    assert cp.sharp(f) == 480 and max(Image.open(f).size) == 1920 and cp.sharp(f) == 0


def test_a_moving_person_is_not_a_picture(tmp_path, monkeypatch):
    """Head and hands: the instant at which they hold still is taken, and nobody who never does."""
    from app import carousels_pictures as cp
    monkeypatch.setattr(cp, "_face", lambda im, box: 80.0)

    def shot(moving):
        def burst(t, d):
            out, x = [], 250.0
            for k in range(32):
                at, f = t - 1.6 + 0.1 * k, d / f"near-{k:03d}.jpg"
                x += 90 if moving(at) and k % 6 < 3 else -90 if moving(at) else 0
                im = Image.new("RGB", (960, 540), (40, 40, 60))
                ImageDraw.Draw(im).rectangle((x, 280, x + 150, 530), fill=(210, 170, 140))
                im.save(f)
                out.append((at, f))
            return out
        return burst
    f = {"t": 10.0, "box": [0.4, 0.2, 0.15, 0.3]}
    assert abs(cp._still_moment(f, shot(lambda t: False), tmp_path) - 10) < 0.06
    assert cp._still_moment(f, shot(lambda t: t < 10.4), tmp_path) >= 10.4
    assert cp._still_moment(f, shot(lambda t: True), tmp_path) is None and not list(tmp_path.glob("near-*"))
    seen = iter(range(99))
    monkeypatch.setattr(cp, "_face", lambda im, box: 80.0 if next(seen) >= 25 else 30.0)      # the eyes are open only at the end
    assert cp._still_moment(f, shot(lambda t: False), tmp_path) >= 10.9
    monkeypatch.setattr(cp, "_face", lambda im, box: None)
    assert cp._still_moment(f, shot(lambda t: False), tmp_path) is None      # another person by now


def test_a_file_gives_a_burst_too(tmp_path):
    import shutil
    import subprocess
    from app import carousels_pictures as cp
    if not shutil.which("ffmpeg"):
        pytest.skip("needs FFmpeg")
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:d=6:r=25", str(v)], check=True)
    got = cp.burst_of(v)(3.0, tmp_path)
    assert 30 <= len(got) <= 33 and abs(got[0][0] - 1.4) < 0.01


def test_a_soft_face_among_sharp_ones_is_left_out(tmp_path):
    from app import carousels_pictures as cp
    some = [{"id": str(k), "crisp": c, "file": f"{k}.jpg", "cut": f"{k}.png"} for k, c in enumerate((300, 280, 90, 310))]
    assert [x["id"] for x in cp._clear(some, tmp_path)] == ["0", "1", "3"]


def test_a_new_try_goes_on_with_the_pictures_it_has(tmp_path):
    from app import carousels_pictures as cp

    class W:
        info, lost, asked = {"seconds": 600}, False, 0

        def still(self, t, f, tall):
            self.asked += 1
            self.lost = self.asked > 5
            if not self.lost:
                f.write_bytes(b"x" * 3000)
            return not self.lost
    w = W()
    assert len(cp.from_window(w, tmp_path, "clip", lambda k, n: None)) == 5
    w.lost, w.asked = False, -1000
    assert len(cp.from_window(w, tmp_path, "clip", lambda k, n: None)) == 44 and w.asked == -1000 + 39


def test_the_same_face_alone_and_not_in_a_split_screen(monkeypatch):
    import cv2
    import numpy as np
    from app import carousels_pictures as cp
    im = Image.new("RGB", (960, 540), (120, 120, 120))
    ImageDraw.Draw(im).ellipse((420, 180, 432, 192), fill=(0, 0, 0))

    def row(x, h=200.0):
        return [x, 100, 150, h, x + 45, 186, x + 105, 186, x + 75, 220, x + 50, 250, x + 100, 250, 0.9]
    for rows, there in (([row(380)], True), ([row(380), row(30, 50.0)], True), ([row(380), row(700)], False), ([row(700)], False), (None, False)):
        class Finder:
            def detect(self, a, rows=rows):
                return 1, None if rows is None else np.array(rows, np.float32)
        monkeypatch.setattr(cv2.FaceDetectorYN, "create", lambda *a: Finder())
        assert (cp._face(im, (380 / 960, 100 / 540, 150 / 960, 200 / 540)) is not None) == there


def test_a_shortened_quote_shows_where_it_was_cut():
    from app import carousels as c
    src = "he would say I love your plan but, um, we we don't do that here, you know, ever"
    assert c._marked("He would say we don't do that here ever", src) == "He would say… we don't do that here ever"
    assert c._marked("He would say… we don't do that here", src) == "He would say… we don't do that here"
    assert c._marked("He would say, we don't do that here", src) == "He would say… we don't do that here"
    assert c._marked("I love your plan but we don't do that", src) == "I love your plan but we don't do that"
    assert c._marked("paise pehle bachao", "पैसे पहले बचाओ") == "paise pehle bachao"


def test_a_quote_in_english_is_not_translated_into_itself():
    from app import carousels as c
    said = [{"start": 0.0, "end": 4.0, "text": "money is a tool, not a goal"}]
    q, why = c._quote({"who": "guest", "words": "Money is a tool, not a goal.", "english": "Money is a tool, not a goal", "from": "money is a tool, not a goal"}, said)
    assert not why and q["english"] == ""
    q, why = c._quote({"who": "guest", "words": "money is a tool", "english": "", "from": "money is a tool"}, said)
    assert q["words"] == "Money is a tool."


# ------------------------------------------------------------------ explainers

def fits(*steps, **kw):
    return {"fits": True, "why": "It shows why the money is gone.", "steps": [{"text": f"Step {i}", "from": i if isinstance(i, str) else SAID[i]} for i in steps or (0, 1, 2)], "do": {"text": "Take it out first", "from": SAID[3]},
            "cover": [{"text": "You earn every month.", "yellow": False}, {"text": "Here's why it's gone.", "yellow": True}],
            "inside": {"lines": [{"text": "First you spend."}], "body": ["What is left is *what you save*."]}, **kw}


def told(heading="First you spend.", **kw):
    return {"lines": [{"text": heading, "yellow": False}], "body": ["The salary comes and *you spend it*.", "Nothing is left."], "block": None, "show": "guest", "stills": {}, "pieces": [],
            "proof": [{"who": "guest", "from": SAID[0], "english": "The salary comes and we spend it."}], "others": [{"name": "Fear", "lines": [{"text": "Where did it go?"}]}], **kw}


def story(**kw):
    return {"visual": "x", "slides": [told("You earn every month.", body=[], proof=[], show="both"), told(), told("Then nothing is left.", show="host"),
                                       told("It gets smaller.", show="none", pieces=[{"thing": "coins", "amount": 0.9, "label": "Now"}, {"thing": "coins", "amount": 0.2, "label": "Later"}]),
                                       told("So turn it around.", body=[], block={"kind": "list", "items": ["Take ten percent", "Do it on day one"]}),
                                       told("Which one is you?", body=[], block={"kind": "compare", "left": {"big": "Day 1", "small": "money out first"}, "right": {"big": "Day 30", "small": "nothing left"}}),
                                       told("Save this for payday.", proof=[], body=["Ask yourself:"], block={"kind": "ask", "text": "Did I pay myself first?"})],
            "directions": [{"name": "Fear", "hook": "Where did it all go?", "why": "x"}], "note": "", **kw}


def explained(ce):
    ce.fits = fits()
    s = read(ce)
    ce.answers.append(story())
    return ce.make(s["id"], s["topics"][0]["id"], explained=True, background=False)["guests"][0]["carousels"][0]


def test_an_explainer_is_recommended_only_when_the_steps_are_really_said(ce):
    ce.fits = fits()
    a, b = read(ce, topic(), listed())["topics"]
    assert a["explain"]["fits"] and Image.open(ce.file_path(a["mockup"])).size == (1100, 675)
    assert b["explain"]["fits"]                                                  # a list is judged like the others: five lessons can be one
    said = ce.said
    assert not ce.check_explainable(fits(0, 1, "nobody ever said this sentence in the video at all"), said)["fits"]
    assert not ce.check_explainable(fits(0, 0, 0), said)["fits"]                  # one thing said three times is no chain
    assert not ce.check_explainable({**fits(), "do": None}, said)["fits"]
    assert not ce.check_explainable({"fits": "yes"}, said)["fits"]


def test_a_topic_from_before_can_be_checked_later(ce):
    s = read(ce)
    with ce._lock:
        st = ce.load()
        del st["sources"][0]["topics"][0]["explain"]
        ce.save(st)
    ce.fits = fits()
    s = ce.find_explainers(s["id"], background=False)["sources"][0]
    assert s["topics"][0]["explain"]["fits"] and s["topics"][0]["mockup"] and s["message"].startswith("1 topic would")
    ce.fits = None
    s = ce.find_explainers(s["id"], afresh=True, background=False)["sources"][0]
    assert not s["topics"][0]["explain"]["fits"] and "mockup" not in s["topics"][0]


def test_an_explainer_is_written_drawn_and_shows_what_was_really_said(ce):
    c = explained(ce)
    assert c["status"] == "ready" and not c["trouble"], c["message"]
    assert c["title"] == "Invest first, explained" and c["angle"]["hook"][0] == "You earn every month." and not c["weak"]
    assert len(c["slides"]) == 8 and c["slides"][-1]["end"] and all(x["proof"] for x in c["slides"][1:6])
    assert c["slides"][3]["show"] == "none" and c["slides"][0]["show"] == "both"
    assert Image.open(ce.saved_dir() / "Dr. X" / "Invest first, explained" / "Slide 5.png").size == (1080, 1350)


def test_an_explainer_says_nothing_without_proof(ce):
    ce.fits = fits()
    s = read(ce)
    bad = story()
    bad["slides"][2]["proof"] = [{"who": "guest", "from": "studies show that ninety percent of people never save"}]
    ce.answers += [bad, bad, bad]
    c = ce.make(s["id"], s["topics"][0]["id"], explained=True, background=False)["guests"][0]["carousels"][0]
    assert c["status"] == "failed" and not c["slides"] and "isn't in the transcript" in " ".join(ce.asked)


def test_turning_a_carousel_into_an_explainer_keeps_the_original(ce):
    c = made(ce)
    ce.answers.append(story())
    new, old = ce.explain(c["id"], background=False)["guests"][0]["carousels"]
    assert old["id"] == c["id"] and old["slides"] == c["slides"] and old["fit"] == {"fits": False, "why": "It is only an opinion."}
    assert new["explainer"] and new["slides"] and new["weak"] == "It is only an opinion."          # and it says why it may be weak
    with pytest.raises(ce.CarouselProblem, match="already"):
        ce.explain(new["id"])


def test_the_sentences_of_an_explainer_can_be_typed(ce):
    c = explained(ce)
    ce.type_words(c["id"], 2, lines=[{"text": "You spend first.", "yellow": False}], body=["It is *gone* by day ten."])
    ce.type_words(c["id"], 5, lines=[{"text": "Do this.", "yellow": True}], body=[], block=["Ten percent", "Every month", "Before rent"])
    x = ce.status()["guests"][0]["carousels"][0]["slides"]
    assert x[1]["body"] == ["It is *gone* by day ten."] and not x[1]["lines"][0]["yellow"] and x[1]["proof"]
    assert x[4]["block"]["items"] == ["Ten percent", "Every month", "Before rent"]
    with pytest.raises(ce.CarouselProblem, match="words"):
        ce.type_words(c["id"], 2, lines=[{"text": "Too much."}], body=["word " * 45])
    ce.answers.append(story(note="Fear now."))
    assert ce.steer(c["id"], "fear", background=False)["guests"][0]["carousels"][0]["draft"]["slides"][1]["body"]


def test_short_starred_words_stay_in_one_box_and_nothing_leaves_the_slide():
    from app import carousels_explainer as ex
    lines = ex._set("You upgrade your life and *spend everything you earn*.", 46, "SemiBold")
    assert lines[-1][0] == ("spend everything you earn.", "box", False)
    long = ex._set("Money put into learning or a business can compound: what it earns *starts earning too*.", 46, "SemiBold")
    assert not any(on == "box" for ln in long for _, on, _ in ln) and any(on == "ink" for ln in long for _, on, _ in ln)      # a box would leave half a line empty
    assert ex.starred([{"text": "still not wealthy.", "yellow": True}]) == ["*still not wealthy*."]


def test_after_a_cut_the_other_person_is_never_filed_under_the_first(tmp_path, monkeypatch):
    """The camera changes just after the moment that was picked, and the other one sits in the same place."""
    import numpy as np
    from app import carousels_pictures as cp
    me, you = np.array([1.0, 0.0]), np.array([0.0, 1.0])

    class Eyes:
        def faces(self, im):
            return [{"box": [0.4, 0.2, 0.15, 0.3], "sig": you if im.getpixel((0, 0))[0] > 128 else me}]
    box, a, b = [0.4, 0.2, 0.15, 0.3], Image.new("RGB", (960, 540), (10, 10, 10)), Image.new("RGB", (960, 540), (240, 240, 240))
    mine, yours = [{"sig": me}], [{"sig": you}]
    assert cp._is(Eyes(), a, box, mine, yours) and not cp._is(Eyes(), b, box, mine, yours) and cp._is(Eyes(), b, box, yours, mine)
    monkeypatch.setattr(cp, "_face", lambda im, box: 90.0 if im.convert("L").getpixel((0, 0)) > 128 else 60.0)      # wider eyes, but after the cut

    def burst(t, d):
        out = []
        for k in range(32):
            at, f = t - 1.6 + 0.1 * k, d / f"near-{k:03d}.jpg"
            (b if at > t + 0.5 else a).save(f)
            out.append((at, f))
        return out
    assert cp._still_moment({"t": 10.0, "box": box}, burst, tmp_path) < 10.5


def test_a_story_with_a_lesson_is_recommended_and_written_around_the_lesson(ce):
    """Shashank: "we don't have to be storytellers, we have to be value givers"."""
    assert not ce.check_explainable(fits(kind="lesson", lesson=""), ce.said)["fits"]             # a story alone is not enough
    ce.fits = fits(kind="lesson", who="host", lesson="What you do on day one decides day thirty.")
    s = read(ce)
    assert s["topics"][0]["explain"]["lesson"].startswith("What you do")
    ce.answers.append(story())
    c = ce.make(s["id"], s["topics"][0]["id"], explained=True, background=False)["guests"][0]["carousels"][0]
    wrote = next(a for a in ce.asked if a.startswith("You write one EXPLAINER"))
    assert c["slides"] and "built around a LESSON: What you do on day one" in wrote and "moment by moment" in wrote and f"what happened to {ce.cc.host()}" in wrote


def test_several_lessons_make_one_explainer_with_a_slide_each(ce):
    """"five lessons you can take away from this ... but lessons are our priority"."""
    ce.fits = fits(8, 9, 3, kind="lessons", lesson="Money listens to habits.", cover=[{"text": "5 money lessons", "yellow": True}])
    s = read(ce, listed())
    e = s["topics"][0]["explain"]
    assert e["kind"] == "lessons" and e["cover"][0]["text"] == "3 money lessons"                 # three are really there, not five
    deck3 = story(slides=[told("3 money lessons", body=[], proof=[], show="both"), told("1. Write it down."), told("2. Buy nothing on credit.", show="host"), told("3. Take it out first."), told("Save this.", proof=[])])
    ce.answers += [{**deck3, "slides": deck3["slides"][:3] + deck3["slides"][4:]}, deck3]
    tid = next(t["id"] for t in s["topics"] if t["kind"] == "list")
    c = ce.make(s["id"], tid, explained=True, background=False)["guests"][0]["carousels"][0]
    assert c["status"] == "ready" and len(c["slides"]) == 6, c["message"]
    assert "holds 3 LESSONS" in " ".join(ce.asked) and "start with their numbers" in " ".join(ce.asked)


def test_a_recommended_lesson_stands_first(ce):
    s = read(ce, topic("A"), topic("B"), topic("C"))
    with ce._lock:
        st = ce.load()
        for t, e in zip(st["sources"][0]["topics"], ({"fits": False, "why": "x"}, {"fits": True, "why": "x", "lesson": "", "cover": []}, {"fits": True, "why": "x", "lesson": "Be kind.", "cover": []})):
            t["explain"] = e
        ce.save(st)
    assert [t["name"] for t in ce.status()["sources"][0]["topics"]] == ["C", "B", "A"]


def test_a_turn_in_the_story_opens_the_explainer(ce):
    """The punchline running backwards: a surprise first, the conclusion at the very end."""
    turn = {"surprise": "Want more money? Earn less.", "ending": "Don't earn less. Act like you do."}
    assert ce.check_explainable(fits(turn=turn), ce.said)["turn"] == turn
    assert ce.check_explainable(fits(turn={"surprise": "Only this"}), ce.said)["turn"] is None
    ce.fits = fits(turn=turn)
    s = read(ce)
    ce.answers.append(story())
    assert ce.make(s["id"], s["topics"][0]["id"], explained=True, background=False)["guests"][0]["carousels"][0]["status"] == "ready"
    assert "PUNCHLINE BACKWARDS" in " ".join(ce.asked) and turn["ending"] in " ".join(ce.asked)


def test_an_explainer_slide_is_crisp(ce):
    s = read(ce)
    long = story()
    long["slides"][1]["body"] = ["This is one of those sentences that goes on and on until nobody on a phone wants to read it."]
    assert any("cluttered" in b for b in ce.check_explainer(long, s, ce.said)[1])
    bare = story()
    bare["slides"][1]["body"] = []
    assert not ce.check_explainer(bare, s, ce.said)[1]             # a heading that says it all may stand alone


@pytest.mark.parametrize("tall", [0.2, 0.36, 0.6, 0.8])
def test_the_hair_of_a_head_that_stands_out_is_never_cut(ce, tmp_path, tall):
    """"the hair ... is cut. That cut is looking very ugly." Hair is as tall as it is, not a fixed share of the face."""
    from app import carousels_explainer as ex
    fx, fy, fw, fh = 760, 420, 400, 380
    man = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(man)
    d.ellipse((fx - 60, round(fy - tall * fh), fx + fw + 60, fy + fh), fill=(255, 0, 255, 255))
    d.rectangle((500, fy + fh - 40, 1420, 1080), fill=(0, 0, 255, 255))
    Image.new("RGB", (1920, 1080), (0, 90, 0)).save(tmp_path / "a.jpg")
    man.save(tmp_path / "a.png")
    still = {"id": "g1", "file": tmp_path / "a.jpg", "cut": tmp_path / "a.png", "face": [fx / 1920, fy / 1080, fw / 1920, fh / 1080], "turn": 0}
    page = ex._Page([{"lines": [{"text": "x"}]}], {"g1": still}, {"host": "A"})
    page.photo(0, still, (72, 225, 1008, 690), 95)
    top = page.im.crop((72, 100, 1008, 220))                  # what stands out above the frame
    px = top.load()
    rows = [sum(px[x, y][0] > 200 and px[x, y][2] > 200 and px[x, y][1] < 80 for x in range(top.width)) for y in range(top.height)]
    first = next((n for n in rows if n), 0)
    assert 0 < first < 0.6 * max(rows)                         # round on top, not a straight edge


def test_a_punjabi_quote_is_translated(ce):
    """Shashank: "Hindi is fine ... any other regional language, it should be either translated to Hindi in Roman script or in English"."""
    q = {"who": "guest", "from": SAID[0], "english": "The salary comes and we spend it."}
    assert "Punjabi" in ce._quote({**q, "words": "Mainu lagda nahi si"}, ce.said, None)[1]
    assert ce._quote({**q, "words": "Mujhe nahi lagta tha"}, ce.said, None)[0]


def test_closed_eyes_are_never_chosen_by_the_engine(ce):
    """Claude looks at each picture once; the weak ones stay on the page for whoever wants them."""
    c = explained(ce)
    s = ce.get(c["source"])
    assert all(x["weak"] == "" for v in s["stills"].values() for x in v) and sum("pictures of one person" in a for a in ce.asked) == 1      # looked at once
    some = {"guest": [{"id": "g1", "weak": "eyes closed"}, {"id": "g2"}, {"id": "g3", "weak": ""}], "host": [{"id": "h1", "weak": "looks down"}, {"id": "h2"}]}
    from app import carousels_pictures as p
    got = p.usable(some)
    assert [x["id"] for x in got["guest"]] == ["g2", "g3"] and len(got["host"]) == 2       # one alone is too few: then all of them


def test_a_stranger_reads_only_the_words(ce):
    """Shashank: "making it crisp does not mean you completely make it ununderstandable" and, of a clear line, "it's very obvious"."""
    from app import carousels_explainer as ex
    ce.stranger = {"first": "Something is close.", "obvious": "Everybody knows it.", "unclear": {"2": "What is 10 minutes away?", "99": "x"}}
    explained(ce)
    read_ = [a for a in ce.asked if a.startswith("You are a stranger")]
    look = next(a for a in ce.asked if a.startswith("Look at overview.jpg"))
    assert len(read_) == 1 and "You earn every month." in read_[0] and SAID[0] not in read_[0]
    assert "Slide 2: What is 10 minutes away?" in look and "Everybody knows it." in look and "Slide 99" not in look
    knew = ex.stumbled({"first": "x", "thought": "Yes, I know.", "feels": "knew", "unclear": {}}, [])
    assert "Yes, I know." in knew and "How can that be possible" in knew
    assert "swipe" not in ex.stumbled({"first": "x", "feels": "curious", "obvious": "x"}, [])               # facts are stated straight, no surprise needed
    assert "did not make them swipe" not in ex.stumbled({"first": "x", "feels": "surprised", "obvious": "x"}, [])
    assert ex.stumbled({"first": "", "unclear": {}}, []) == "" == ex.stumbled(None, [])


def designs(*things, n=5, **kw):
    one = lambda t: {"name": t.title(), "why": f"The {t} grows with every step.", "visual": t, "slides": {str(k): [{"thing": t, "amount": k / n, "label": f"Day {k}"}] for k in range(1, n + 1)}}  # noqa: E731
    return {"now": "The head shows the thought.", "now_best": False, "designs": [one(t) for t in things], "note": "", **kw}


def test_edit_design_offers_designs_and_changes_only_the_drawing(ce):
    c = made(ce)
    ce.answers.append(designs("plant", "steps", "glass", "battery"))
    now = ce.design(c["id"], background=False)["guests"][0]["carousels"][0]
    got = now["designs"]
    assert [o["name"] for o in got["options"]] == ["Plant", "Steps", "Glass", "Battery"] and all(len(o["files"]) == 3 and ce.file_path(o["files"][0]) for o in got["options"])
    assert got["now"]["why"] and len(now["versions"]) == 1 and now["slides"][0]["pieces"][0]["thing"] == "head"     # only shown so far
    now = ce.use_design(c["id"], 1)["guests"][0]["carousels"][0]
    assert all(x["pieces"][0]["thing"] == "steps" for x in now["slides"][:-1]) and now["designs"]["options"][1]["used"] and not now["designs"]["now"]
    same = lambda x: [(s["lines"], s.get("quote"), s["show"], s.get("stills")) for s in x["slides"]]  # noqa: E731
    assert same(now) == same(c) and now["versions"][-1]["why"] == "Design: Steps"
    assert ce.go_to(c["id"], 1)["guests"][0]["carousels"][0]["slides"][0]["pieces"][0]["thing"] == "head"
    from app import clip_covers_learning as learning
    assert "Changed the design from head to Steps" in " ".join(x["what"] for x in learning.load(ce.book())["choices"])


def test_a_design_direction_reaches_claude_and_a_bad_design_is_put_right(ce):
    c = made(ce)
    broken = designs("steps", "plant")
    broken["designs"][0]["slides"].pop("3")
    broken["designs"][1]["slides"]["2"] = [{"thing": "rocket", "amount": 1}]
    ce.answers += [broken, designs("steps", note="The colours stay as they are.")]
    now = ce.design(c["id"], "show it as a mountain, in blue", background=False)["guests"][0]["carousels"][0]["designs"]
    assert "show it as a mountain, in blue" in ce.asked[-2] and "3 has none" in ce.asked[-1] and "rocket" in ce.asked[-1]
    assert [o["name"] for o in now["options"]] == ["Steps"] and now["note"] == "The colours stay as they are."


def test_the_same_drawing_is_not_a_new_design(ce):
    c = made(ce)
    ce.answers += [designs("head", "plant", "plant")] * 2
    assert [o["name"] for o in ce.design(c["id"], background=False)["guests"][0]["carousels"][0]["designs"]["options"]] == ["Plant"]


def test_no_design_leaves_everything_as_it_was(ce):
    c = made(ce)
    ce.answers += [{"designs": []}] * 2
    now = ce.design(c["id"], background=False)["guests"][0]["carousels"][0]
    assert now["status"] == "ready" and now["trouble"] and "no design" in now["message"] and "designs" not in now
    with pytest.raises(ce.CarouselProblem, match="isn't there"):
        ce.use_design(c["id"], 0)


def test_new_words_everywhere_make_the_old_designs_go(ce):
    c = made(ce)
    ce.answers.append(designs("plant"))
    ce.design(c["id"], background=False)
    ce.type_words(c["id"], 2, lines=[{"text": "Gone by day 20.", "yellow": True}])
    assert ce.status()["guests"][0]["carousels"][0]["designs"]                     # one slide's words: they still fit
    other = deck("Your mind spends first.")
    for k, x in enumerate(other["slides"][1:]):
        x["lines"][0]["text"] = f"Other words {k}."
    ce.answers.append(other)
    ce.steer(c["id"], "mindset", background=False)
    assert "designs" not in ce.use_draft(c["id"])["guests"][0]["carousels"][0]


def test_a_design_on_an_explainer_takes_the_place_of_a_person_and_gives_it_back(ce):
    explained(ce)
    slides = [{"lines": [], "key": False, "show": w, "stills": {}, "pieces": p} for w, p in (("both", []), ("none", [{"thing": "coins"}]), ("guest", []), ("host", []), ("guest", []))]
    new = ce._redesigned(slides, {"3": [{"thing": "plant", "amount": 1}]}, ce.load()["sources"][0], True)
    assert [x["show"] for x in new] == ["both", "guest", "none", "host", "guest"] and new[1]["stills"]["guest"]
    raw = {"designs": [{"name": "Plant", "why": "It grows.", "slides": {"3": [{"thing": "plant", "amount": 1}]}}]}
    assert len(ce.check_designs(raw, slides, True, False)[0]) == 1
    assert not ce.check_designs({"designs": [{**raw["designs"][0], "slides": {}}]}, slides, True, False)[0]


def test_claude_looks_at_what_it_drew_itself(ce):
    c = made(ce)
    own = designs("drawing")
    for ps in own["designs"][0]["slides"].values():
        ps[0]["shapes"] = [{"kind": "text", "text": "20 CR", "points": [[50, 60]], "size": 60}]
    better = [{"thing": "drawing", "amount": 1, "shapes": [{"kind": "text", "text": "20 CR", "points": [[50, 60]], "size": 14}]}]
    ce.answers += [own, {"good": False, "fix": {"1": {"4": better, "9": better}, "7": {"1": better}}}]
    ce.design(c["id"], background=False)
    got = ce.get(c["id"])["designs"]["options"][0]["slides"]
    assert "design-1.jpg" in ce.asked[-1] and got["4"] == better and got["3"][0]["shapes"][0]["size"] == 60 and len(got) == 5


def test_a_thought_rises_from_the_head_of_whoever_is_there(ce, tmp_path):
    from app import carousels_draw as d
    read(ce)
    s = ce.load()["sources"][0]
    cloud = lambda **k: [{"thing": "thought", "amount": 0, "text": "₹", **k}]  # noqa: E731
    slides = [slide(show="both", stills={"host": "h0", "guest": "g1"}, pieces=cloud()), slide(show="guest", stills={"guest": "g1"}, pieces=cloud()), slide(show="host", stills={"host": "h0"}, pieces=cloud()),
              slide(key=True, pieces=cloud(amount=1)), slide(show="none", pieces=cloud())]
    d.draw(slides, ce._stills(s), {"host": "H", "guest": "G"}, tmp_path)

    def yellow(n, box):
        return sum(1 for p in Image.open(tmp_path / f"slide_{n}.png").convert("RGB").crop(box).get_flattened_data() if abs(p[0] - 240) + abs(p[1] - 192) + abs(p[2] - 47) < 30)
    assert yellow(2, (560, 130, 1040, 440)) > 3000 > yellow(2, (560, 520, 1040, 760))         # beside the head, not down where the other drawings stand
    assert yellow(3, (40, 130, 520, 440)) > 3000 and yellow(1, (380, 110, 700, 330)) > 2000
    assert d.drawable({"thing": "thought", "text": "far too long"}) and d.drawable({"thing": "thought"}) and not d.drawable({"thing": "thought", "text": "50 CR"})


def test_the_first_design_starts_from_a_new_picture(ce):
    made(ce)
    text = next(t for t in ce.asked if t.startswith("You write one Instagram carousel"))
    assert "NEW IDEA made for this topic" in text and "visual oxymoron" in text and "a glass filled to amount" in text         # and the ready-made things stay
    assert "newest other carousels" not in text


def test_a_picture_does_not_come_back_in_the_next_carousel(ce):
    s = read(ce)
    ce.answers.append(deck("You work hard."))
    ce.make(s["id"], s["topics"][0]["id"], background=False)
    first = ce.load()["carousels"][0]
    assert "a head" in ce._used_pictures("another") and ce._used_pictures(first["id"]) == ""         # its own picture may stay


def test_whoever_tells_it_comes_back_when_a_drawing_goes(ce):
    explained(ce)
    s = ce.load()["sources"][0]
    use = [p["id"] for p in s["stills"]["host"]]
    slides = [{"lines": [], "key": False, "show": w, "stills": {}, "pieces": p, "proof": f} for w, p, f in
              (("both", [], []), ("guest", [], []), ("none", [{"thing": "coins"}], [{"who": "host"}]), ("none", [{"thing": "coins"}], []), ("host", [], []))]
    slides[4]["stills"] = {"host": use[0]}
    new = ce._redesigned(slides, {"2": [{"thing": "plant", "amount": 1}]}, s, True)
    assert [x["show"] for x in new] == ["both", "none", "host", "host", "host"]          # by its proof, then by the slide beside it
    assert len(use) < 2 or new[2]["stills"]["host"] != use[0]                             # and not in the picture that slide 5 has
    for x, k in zip(slides, (0, 1, 0, 0, 0)):                                            # all in use: anything but the cover's
        x["stills"] = {"host": use[k % len(use)]}
    slides[1]["show"] = slides[4]["show"] = "host"
    slides[4]["stills"] = {"host": use[-1]}
    assert len(use) != 2 or ce._redesigned(slides, {}, s, True)[2]["stills"]["host"] != use[0]


def test_a_drawing_shows_no_figure_that_nobody_said(ce):
    known = ce._figures("He wants 5,000 crore. Uske paas 50 hazaar the")
    draw = lambda t: [{"thing": "drawing", "shapes": [{"kind": "text", "text": t, "points": [[50, 50]]}]}]  # noqa: E731
    assert "10000" in ce._made_up(draw("10,000"), known) and "nobody" in ce._made_up([{"thing": "steps", "label": "Rs 700"}], known)
    assert not any(ce._made_up(draw(t), known) for t in ("5000 CR", "50,000", "Day 30", "10 min", "?"))
    s, d = read(ce), deck()
    d["slides"][1]["pieces"] = draw("10,000")
    assert any("nobody says 10000" in b for b in ce.check_slides(d, ce.get(s["id"]), [{"text": "x"}])[1])


def test_own_directions_and_recommended_designs_stand_side_by_side(ce):
    c = made(ce)
    ce.answers += [designs("plant", "steps"), designs("glass"), designs("battery")]
    ce.design(c["id"], background=False)
    ce.design(c["id"], "a glass of water", background=False)
    got = ce.status()["guests"][0]["carousels"][0]["designs"]["options"]
    assert [(o["name"], o["direction"]) for o in got] == [("Glass", "a glass of water"), ("Plant", ""), ("Steps", "")] and all(ce.file_path(f) for o in got for f in o["files"])
    ce.design(c["id"], background=False)
    assert [o["name"] for o in ce.status()["guests"][0]["carousels"][0]["designs"]["options"]] == ["Battery", "Glass"]


def test_nothing_shows_through_a_closed_outline(ce):
    from app import carousels_draw as d
    middle = lambda **k: (lambda im, pad: im.getpixel((im.width // 2, pad + 59 * 3))[3])(*(lambda p: (d._drawing(p, 1, "", {"shapes": [{"kind": "shape", "points": [[10, 10], [90, 10], [90, 110], [10, 110]]}], **k}), p.done())[1])(d._Pen(300)))  # noqa: E731
    assert middle() == 255 and middle(clear=True) == 0


def test_a_look_that_takes_too_long_is_given_up(monkeypatch, tmp_path):
    import subprocess
    from app import clip_covers as cc, crossep

    def slow(folder, text, *, limit_s, **_):
        raise subprocess.TimeoutExpired("claude", limit_s)
    monkeypatch.setattr(crossep, "ask", slow)
    with pytest.raises(cc.CoverProblem, match="within 6 minutes"):
        cc._ask(tmp_path, "x", minutes=6)


def test_what_happened_stands_under_the_takeaway(ce, tmp_path):  # noqa: F811
    """Shashank: "We don't put the dialogues there" and, as the rule of thumb, the takeaway big on top, what happened below it."""
    from app import carousels as c, carousels_draw as d
    assert c._story("Takeaway: “pay yourself first”") == "Pay yourself first."
    main = [{"text": "Your money leaves first.", "yellow": True}]
    assert "no story" in c.story_problem("", main) and "repeats" in c.story_problem("Your money leaves first.", main)
    assert "English" in c.story_problem("Pehle apna hissa lo aur bacho.", main) and "too long" in c.story_problem("word " * 21, main)
    assert not c.story_problem("Take your own part before the shops do.", main)
    q = {"who": "guest", "words": "Uska ek hissa pehle din nikaal do.", "english": "Take out one part on day one.", "from": SAID[3]}
    drawn = []
    for i, kw in enumerate(({"quote": q}, {"quote": None}, {"quote": q, "story": "Another line."})):
        d.draw([slide(), slide(**{"story": "The same line.", **kw}), slide()], {}, {"host": "H", "guest": "G"}, tmp_path / str(i), "x")
        drawn.append((tmp_path / str(i) / "slide_2.png").read_bytes())
    assert drawn[0] == drawn[1] != drawn[2]              # the quote is never on the slide, the story is
    old = slide(quote=q)
    del old["story"]                                  # made before the rule: it keeps its quote
    bare = {**old, "quote": None}
    for name, x in (("old", old), ("bare", bare)):
        d.draw([slide(), x, slide()], {}, {"host": "H", "guest": "G"}, tmp_path / name, "x")
    assert (tmp_path / "old" / "slide_2.png").read_bytes() != (tmp_path / "bare" / "slide_2.png").read_bytes()
    said = "Then one day the well known Dr. Adhia went from a big Mercedes to a small old scooter."
    for wide in range(260, 900, 40):
        rows = d._Strip.wrap(said, 40, "SemiBold", wide)
        assert " ".join(rows) == said and not any(r.endswith("Dr.") for r in rows)
