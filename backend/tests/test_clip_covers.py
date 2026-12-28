"""Clip covers (app/clip_covers.py): reel covers and YouTube thumbnails for the clips. Shashank, 2026-12-15: at most 4 words
that make people curious, expressions that match the mood, generic scenes may be AI-made, famous real people only
from the show's own folders, and one look across the page. The designer's master prompt for the YouTube thumbnail
(2026-12-22) has its own tests in test_clip_covers_youtube.py.

These tests use a tiny workspace of their own (never a copy of the real one), the stand-in transcriber and canned
answers in place of Claude."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

HERE = Path(__file__).parent


_CUT: dict = {}


def _once(matte):
    """The same few pretend photos are in every test: the real cut-out model looks at each only once per test run."""
    def go(im):
        k = (im.mode, im.size, hashlib.sha1(im.tobytes()).hexdigest())
        if k not in _CUT:
            _CUT[k] = matte(im)
        return _CUT[k].copy() if _CUT[k] is not None else None
    return go


def _nobody(folder, text):
    raise AssertionError("This test asks Claude something and has no answer ready: " + text[:200])


@pytest.fixture()
def cc(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "Podcast Brain").mkdir(parents=True)
    monkeypatch.setenv("PB_WORKSPACE", str(ws))
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PB_TOOLS", str(tmp_path / "tools.json"))
    monkeypatch.setenv("PB_TRANSCRIBE_WORKER", str(HERE / "fake_whisper.py"))
    monkeypatch.setenv("PB_TRANSCRIBE_ENGINE", "faster")
    from app import clip_covers, clip_covers_names, clip_covers_stills, clip_covers_story, reel_broll
    monkeypatch.setattr(clip_covers_stills, "_look", lambda *a: [])        # those clips aren't real videos (test_clip_covers_stills.py)
    monkeypatch.setattr(reel_broll, "from_commons", lambda *a, **k: [])   # never online in tests
    monkeypatch.setattr(clip_covers_story, "_web", lambda url: {})
    monkeypatch.setattr(clip_covers_names, "_web", lambda url: {})
    monkeypatch.setattr(clip_covers_story, "PAUSE", 0)
    monkeypatch.setattr(clip_covers, "_matte", _once(clip_covers._matte))
    monkeypatch.setattr(clip_covers, "_ask", _nobody)                      # and Claude is never really asked
    monkeypatch.setattr(clip_covers, "_face_box_haar", lambda im: HEAD if abs(im.width / im.height - 0.75) < 0.01 else None)
    clip_covers._running.clear()
    return clip_covers


HEAD = (0.367, 0.1875, 0.267, 0.25)     # where _photo draws the head, which is no face for the real face finder


def _photo(path: Path, colour=(180, 140, 120)):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (600, 800), (40, 40, 50))
    d = ImageDraw.Draw(im)
    d.ellipse((220, 150, 380, 350), fill=colour)          # a head
    d.rectangle((150, 360, 450, 800), fill=(30, 60, 90))  # shoulders
    im.save(path)


def _clip(cc, name="Dean on money fears.mp4"):
    f = cc.inbox() / name
    f.write_bytes(b"not really a video " + name.encode())
    return f


def _people(cc):
    _photo(cc.photos_dir() / "Himeesh" / "h1.jpg")
    _photo(cc.photos_dir() / "Himeesh" / "h2.jpg", (200, 160, 140))
    _photo(cc.photos_dir() / "Dean Graziosi" / "d1.jpg", (170, 130, 110))
    _photo(cc.photos_dir() / "Dean Graziosi" / "d2.jpg", (160, 120, 100))
    _photo(cc.photos_dir() / "Vladimir Putin" / "p1.jpg", (150, 150, 150))


class FakeClaude:
    """Answers in place of Claude: tags for the photos, then the cover plan (or a broken plan first)."""

    def __init__(self, cc, plans):
        self.cc, self.plans, self.asked = cc, list(plans), []

    def __call__(self, folder: Path, text: str) -> str:
        self.asked.append(text)
        if "tagging photos" in text:
            keys = [Path(x.split(" ")[1]).stem for x in text.splitlines() if x.startswith("- photos/")]
            exprs = ["serious", "thoughtful"]
            return "```json\n" + json.dumps({"photos": [{"key": k, "expression": exprs[i % 2], "angle": "front", "facing": "picture-left",
                                                         "gaze": "camera", "usable": True, "note": "ok"} for i, k in enumerate(keys)]}) + "\n```"
        if "with your thumb already moving" in text:                       # clip_covers_glance: is each picture clear at one look?
            ns = [int(x.split(".")[0]) for x in text.splitlines() if x.split(".")[0].isdigit() and "Picture: " in x]
            hazy = getattr(self, "hazy", ())
            line = {n: next(x for x in text.splitlines() if x.startswith(f"{n}. ")) for n in ns}
            return json.dumps({"thumbnails": [{"n": n, "why": "No idea", "link": "clever" if any(h in line[n] for h in hazy) else "shown"} for n in ns]})
        if "a picture that viewers don't get" in text:
            return json.dumps({"thumbnails": [{"n": n, "full": self.better} for n in range(1, 7)]})
        if "You are an ordinary viewer" in text:
            return json.dumps({"thumbnails": self.guesses.pop(0) if getattr(self, "guesses", None) else
                               [{"file": p.name, "about": "The threat of a nuclear war", "sure": 4, "unclear": ""} for p in sorted(folder.iterdir())]})
        if "A viewer who knows nothing" in text:
            return json.dumps({"thumbnails": self.verdicts.pop(0) if getattr(self, "verdicts", None) else [{"n": n, "got": True} for n in (1, 2, 3)]})
        if "You check pictures" in text:
            files = next(x for x in text.splitlines() if x.startswith("Files: "))[7:].split(", ")
            self.checked = getattr(self, "checked", []) + files
            no = files if getattr(self, "reject_all", False) else getattr(self, "reject", ())
            return json.dumps({"approved": [f for f in files if f not in no], "other": getattr(self, "other", {})})
        return "```json\n" + json.dumps(self.plans.pop(0)) + "\n```"


def _plan(cc, hooks=("World War 3?", "Putin's real plan", "Nobody saw this")):
    st = cc.load()
    dean = cc.ordered_photos("Dean Graziosi", "serious", st, "guest")   # a serious clip gets serious faces
    him = cc.ordered_photos("Himeesh", "serious", st, "host")
    return {"mood": "serious", "subject": {"is": "the threat of a nuclear war", "known": "Putin", "why": "fear"}, "pillar": "other", "why": "Nuclear threat talk.", "line": "वो न्यूक्लियर यूज़ कर सकते हैं", "guest": "Dean Graziosi",
            "backdrop": {"famous": ["Vladimir Putin"], "scene": "a nuclear mushroom cloud over a dark city", "scene_search": "nuclear explosion"},
            "options": [{"moment": {"time": when, "until": "", "what": "x"}, "guest_face": "serious", "host_face": "thoughtful",
                         "layout": lay, "hook": h, "accent": h.split()[-1], "host_photo": him[0] if lay != "solo" else "",
                         "guest_photo": dean[0], "why": "fear", "story": "beginning to result",
                         "left_picture": {"show": "an empty city street at night", "articles": ["Street"],
                                          "search": ["empty street"], "who": "", "from": "x"},
                         "right_picture": {"show": "a closed bunker door", "articles": ["Bunker"],
                                           "search": ["bunker door"], "who": "", "from": "x"}}
                        for lay, h, when in zip(("duo", "solo", "scene"), hooks, ("0:00", "0:04", "0:20"))]}


_MADE: dict = {}      # workspaces with finished covers, one per kind, made once per test run


def prepared(cc, tmp_path, tmp_path_factory, kind: str, make) -> str:
    """A clip with finished covers. make(cc) makes them for real the first time (cut-outs, drawing and all); each test then
    starts from its own copy of that workspace, so tests stay independent without cutting out the same photos again."""
    ws = tmp_path / "ws"
    if kind not in _MADE:
        cid = make(cc)
        keep = tmp_path_factory.mktemp("made") / "ws"
        shutil.copytree(ws, keep)
        _MADE[kind] = (cid, keep, str(ws))
        return cid
    cid, keep, was = _MADE[kind]
    shutil.rmtree(ws)
    shutil.copytree(keep, ws)
    f = cc._state_path()
    f.write_text(f.read_text(encoding="utf-8").replace(was, str(ws)), encoding="utf-8")
    return cid


# ------------------------------------------------------------------ the words

def test_seven_words_at_most_in_simple_english(cc):
    """Shashank's text master prompt, 2026-12-28: 3 to 5 words, up to 7 when it is clearer, and Hindi only where it is felt more."""
    assert cc.hook_problem("World War 3?") is None
    assert cc.hook_problem("Where did it go?") is None
    assert cc.hook_problem("The main log lies") is None      # English words that look like Hindi ones are fine
    assert "Hinglish" in cc.hook_problem("Paisa kahan gaya?")
    assert cc.hook_problem("PAISA IS NOT FREEDOM") is None
    assert "Hinglish" in cc.hook_problem("Ek hi life hai")
    assert "at most 7" in cc.hook_problem("This is far too many words for it")
    assert "English" in cc.hook_problem("पैसा कहाँ गया")
    assert cc.hook_problem("  ") == "The words are empty."
    # punctuation alone isn't a word
    assert cc.hook_problem("Stop — saving money") is None


def test_the_payoff_goes_on_the_second_line(cc):
    assert cc.accent_split("Fury reveals his plan", "") == ("Fury reveals", "his plan")
    assert cc.accent_split("World War 3?", "3?") == ("World War", "3?")
    assert cc.accent_split("Stop saving money", "saving money") == ("Stop", "saving money")
    assert cc.accent_split("He lost everything", "nonsense") == ("He lost", "everything")
    assert cc.accent_split("Why?", "Why?") == ("", "Why?")


# ------------------------------------------------------------------ clips and the whole job

def test_new_clips_are_listed_once(cc):
    _clip(cc)
    assert cc.check_inbox()["added"] == 1
    assert cc.check_inbox()["added"] == 0
    (cc.inbox() / "notes.txt").write_text("not a clip")
    assert cc.check_inbox()["added"] == 0
    c = cc.load()["clips"][0]
    assert c["status"] == "new" and c["name"] == "Dean on money fears"


def test_make_covers_end_to_end(cc, monkeypatch):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    fake.plans = [None]
    # the plan needs the photo keys, which exist once photos are scanned
    fake.plans = [_plan(cc)]
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert c["transcript"] and "फाइनली" in c["transcript"][0]["text"]
    assert c["guest"] == "Dean Graziosi" and c["plan"]["mood"] == "serious"
    # every photo was looked at once, with its expression
    assert all(v.get("expression") for v in cc.load()["photos"].values())
    # Putin comes from the show's own folder, not AI and not a stand-in
    famous = c["backdrop"]["famous"][0]
    assert famous["name"] == "Vladimir Putin" and famous["pictures"][0]["source"] == "folder"
    assert not famous["pictures"][0]["stand_in"]
    # no AI tool is on and Commons is off in tests: no scene picture, no crash
    assert c["backdrop"]["scene"] == []
    assert len(c["options"]) == 3 and all(o["draft"] for o in c["options"])
    for o in c["options"]:
        im = Image.open(cc.root() / o["draft"])
        assert im.size == (540, 960)
    # Claude was given the playbook, the transcript and the photo tags
    plan_folder = cc.root() / "work" / cid / "plan"
    assert (plan_folder / "cover_guide.md").read_text().startswith("# Clip cover playbook")
    assert "फाइनली" in (plan_folder / "transcript.txt").read_text()
    tags = json.loads((plan_folder / "photos.json").read_text())
    assert {t["person"] for t in tags.values()} >= {"Himeesh", "Dean Graziosi"}


def test_a_plan_that_breaks_the_word_rule_goes_back_then_the_hook_alone_then_fails(cc, monkeypatch):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    bad = _plan(cc, hooks=("This hook has far too many words in it", "Fine", "Also fine"))
    worse = {"options": [{"n": 1, "hook": "Still far too many words here in it", "accent": "words"}]}
    fake = FakeClaude(cc, [bad, bad, worse, worse])
    monkeypatch.setattr(cc, "_ask", fake)
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "failed" and "cover rules" in c["message"]
    assert any("Fix them" in t and "at most 7" in t for t in fake.asked) and not fake.plans

    fixed = _plan(cc)
    fake.plans = [bad, fixed]
    cc.make(cid, background=False)
    assert cc.get(cid)["status"] == "ready"


def test_a_famous_person_with_no_photo_of_ours_gets_a_marked_stand_in(cc, monkeypatch, tmp_path):
    from app import reel_broll
    src = tmp_path / "commons.jpg"
    _photo(src)
    monkeypatch.setattr(reel_broll, "from_commons", lambda q, want="video", fetch=None: [
        {"source": "commons", "url": "https://example.org/x.jpg", "type": "image", "credit": {"title": "x", "author": "y", "license": "CC BY 4.0"}}])
    monkeypatch.setattr(reel_broll, "_download", lambda url, dest: dest.write_bytes(src.read_bytes()))
    plan = {"backdrop": {"famous": ["Elon Musk"], "scene": "", "scene_search": ""}}
    cc._ask = fake = FakeClaude(cc, [])
    bd = cc.find_backdrop(plan, cc.root() / "work" / "t")
    assert "a clear photo of Elon Musk" in fake.asked[-1]
    f = bd["famous"][0]
    assert f["pictures"] and all(p["stand_in"] and p["source"] == "commons" for p in f["pictures"])
    assert f["folder"].endswith("People Photos/Elon Musk")


def test_generic_scenes_use_the_ai_picture_tool_when_it_is_on(cc, monkeypatch, tmp_path):
    from app import tools
    tools.update("imagen", {"key": "test-key-1234567890"})
    tools.update("imagen", {"on": True})
    calls = []
    png = tmp_path / "ai.png"
    Image.new("RGB", (1152, 2048), (20, 30, 40)).save(png)
    import base64

    def http(method, url, headers, body):
        calls.append((url, body))
        return {"predictions": [{"bytesBase64Encoded": base64.b64encode(png.read_bytes()).decode()}]}
    real = tools.make_image
    monkeypatch.setattr(tools, "make_image", lambda tid, prompt, dest, aspect="9:16": real(tid, prompt, dest, aspect, http=http))
    plan = {"backdrop": {"famous": [], "scene": "a storm over a dark city", "scene_search": "storm city"}}
    cc._ask = fake = FakeClaude(cc, [])
    bd = cc.find_backdrop(plan, cc.root() / "work" / "t")
    assert fake.checked == ["scene-ai-0.png"]      # even AI pictures are looked at
    assert bd["scene"] and bd["scene"][0]["source"] == "ai"
    url, body = calls[0]
    assert "imagen" in url and "no recognisable real person" in body["instances"][0]["prompt"]
    assert body["parameters"]["personGeneration"] == "dont_allow"
    assert tools.one("imagen")["spent"] == pytest.approx(0.04)
    # past the monthly limit nothing more is made (and nothing is charged)
    tools.update("imagen", {"monthly_limit": 0.05})
    assert real("imagen", "another storm", tmp_path / "x.png", http=http) is None


# ------------------------------------------------------------------ editing and picking

@pytest.fixture()
def ready(cc, monkeypatch, tmp_path, tmp_path_factory):
    def make(cc):
        _people(cc)
        _clip(cc)
        cc.check_inbox()
        cc.scan_photos()
        monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_plan(cc)]))
        cid = cc.load()["clips"][0]["id"]
        cc.make(cid, background=False)
        assert cc.get(cid)["status"] == "ready"
        return cid
    cid = prepared(cc, tmp_path, tmp_path_factory, "ready", make)
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, []))
    return cid


def test_swaps_words_and_layout(cc, ready):
    o = cc.get(ready)["options"][0]
    c = cc.swap_photo(ready, 1, "guest")
    assert c["options"][0]["guest_photo"] != o["guest_photo"]
    assert cc.swap_photo(ready, 1, "guest")["options"][0]["guest_photo"] == o["guest_photo"]   # two photos: back round
    with pytest.raises(cc.CoverProblem, match="at most 7"):
        cc.set_words(ready, 1, "one two three four five six seven ten")
    with pytest.raises(cc.CoverProblem, match="Hinglish"):
        cc.set_words(ready, 1, "Kya hoga ab?", "ab?")
    c = cc.set_words(ready, 1, "What happens now?", "now?")
    assert c["options"][0]["hook"] == "What happens now?"
    assert c["options"][0]["draft"] != o["draft"]
    c = cc.set_layout(ready, 2, "duo")
    assert c["options"][1]["layout"] == "duo" and c["options"][1]["host_photo"]
    # Putin can be switched off and back on
    c = cc.swap_backdrop(ready, 1, "famous-0")
    assert c["options"][0]["famous"] == [None]
    assert cc.swap_backdrop(ready, 1, "famous-0")["options"][0]["famous"] == [0]
    with pytest.raises(cc.CoverProblem):
        cc.swap_backdrop(ready, 1, "scene")   # there is no scene picture for this clip


def test_a_cover_is_saved_in_4k_as_a_reel_cover_and_a_thumbnail(cc, ready):
    c = cc.pick(ready, 2)
    assert c["status"] == "picked" and [cc.is_saved(c, o) for o in c["options"]] == [False, True, False]
    f, yt = (cc.root() / c["options"][1]["saved"]["files"][k] for k in ("instagram", "youtube"))
    # every saved cover is 4K (Shashank, 2026-12-16), and the thumbnail stays under YouTube's 2 MB limit
    assert f.parent.name == "Final Covers" and Image.open(f).size == (2160, 3840)
    assert f.name == "Dean on money fears - Reel cover 2 - Putin's real plan (4K).jpg"
    assert Image.open(yt).size == (3840, 2160) and yt.name == "Dean on money fears - YouTube thumbnail 2 - Putin's real plan (4K).jpg"
    assert yt.stat().st_size < 2_000_000
    # Putin came from our own folder: no credits file is needed
    assert not list(f.parent.glob("*credits.txt"))


def test_all_three_can_be_saved_and_downloaded(cc, ready, monkeypatch):
    """Shashank, 2026-12-23: "i am only able to pick one thumbnail at a time but i need to download all three". They shared one file
    name, so the second one replaced the first."""
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from app.main import app
    for k in cc.K4_SCALE:
        monkeypatch.setitem(cc.K4_SCALE, k, 0.25)                # small and quick: the size has its own test
    drawn, real = [], cc.render
    monkeypatch.setattr(cc, "render", lambda c, o, *a, **k: drawn.append((o["n"], k.get("fmt"))) or real(c, o, *a, **k))
    web = TestClient(app)
    url = f"/api/clip-covers/{ready}"
    assert web.get(f"{url}/download").status_code == 400                                       # nothing saved yet
    for n in (1, 3):                                                                           # one after the other: both stay
        assert web.post(f"{url}/{n}/pick").status_code == 200
    thumbs = lambda: sorted(p.name for p in cc.final_dir().glob("*YouTube thumbnail*.jpg"))    # noqa: E731
    assert [x.split(" - ")[1] for x in thumbs()] == ["YouTube thumbnail 1", "YouTube thumbnail 3"]
    drawn.clear()
    c = web.post(f"{url}/save-all").json()
    assert {n for n, _ in drawn} == {2} and len(thumbs()) == 3                                 # only the one that was missing
    assert "All three covers are saved in 4K" in c["message"] and all(o["is_saved"] for o in web.get("/api/clip-covers").json()["clips"][0]["options"])
    r = web.get(f"{url}/download")
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert r.headers["content-type"] == "application/zip" and "Dean%20on%20money%20fears%20-%20covers%20%284K%29.zip" in r.headers["content-disposition"]
    assert len(names) == 6 and set(thumbs()) < set(names)
    # for YouTube only, one cover is one picture, not a zip
    cc.set_makes(ready, "youtube")
    web.post(f"{url}/2/pick")
    r = web.get(f"{url}/download?n=2")
    assert r.headers["content-type"] == "image/jpeg" and "thumbnail%202" in r.headers["content-disposition"] and r.content[:2] == b"\xff\xd8"
    # a cover that changed after it was saved isn't handed out in its old look
    cc.set_words(ready, 2, "A new headline", "headline")
    assert not cc.is_saved(cc.get(ready), cc.get(ready)["options"][1]) and web.get(f"{url}/download?n=2").status_code == 400


def test_the_guest_can_be_changed(cc, ready):
    _photo(cc.photos_dir() / "Ritu Agarwal" / "r1.jpg")
    cc.scan_photos()
    c = cc.set_guest(ready, "Ritu Agarwal")
    assert c["guest"] == "Ritu Agarwal"
    assert all(cc.load()["photos"][o["guest_photo"]]["person"] == "Ritu Agarwal" for o in c["options"])
    with pytest.raises(cc.CoverProblem):
        cc.set_guest(ready, "Nobody")            # a typing slip never takes the guest off finished covers
    assert cc.get(ready)["guest"] == "Ritu Agarwal" and not (cc.photos_dir() / "Nobody").exists()
    _clip(cc, "new one.mp4")
    cc.check_inbox()
    new = next(c["id"] for c in cc.load()["clips"] if c["name"] == "new one")
    assert cc.set_guest(new, "Someone New")["guest"] == "Someone New"        # before the covers: who the stills will show


def test_every_topic_and_layout_draws(cc, ready):
    c = cc.get(ready)
    st = cc.load()
    for pillar in cc.PILLARS:
        for lay in cc.LAYOUTS:
            o = dict(c["options"][0], layout=lay)
            im = cc.render(dict(c, pillar=pillar), o, 1.0, st)
            assert im.size == (1080, 1920)
    assert set(cc.style_samples()) == set(cc.PILLARS)


def test_the_old_default_name_becomes_the_full_name(cc):
    st = cc.load()
    st["settings"]["brand"] = "HIMEESH"
    cc.save(st)
    assert cc.load()["settings"]["brand"] == "HIMEESH MADAAN"


def _has_colour(im, rgb, tol=12):
    small = im.convert("RGB").resize((270, 480))
    return any(all(abs(a - b) <= tol for a, b in zip(px, rgb)) for px in small.get_flattened_data())


def test_the_book_look_and_the_topic_colour(cc, ready):
    """The book's yellow band and Himeesh's name are on every cover; the highlight box takes the topic's colour."""
    c = cc.get(ready)
    st = cc.load()
    assert st["settings"]["style"] == "Blueprint" and st["settings"]["brand"] == "HIMEESH MADAAN"
    o = c["options"][0]
    money = cc.render(dict(c, pillar="money"), o, 1.0, st)
    love = cc.render(dict(c, pillar="relationships"), o, 1.0, st)
    yellow = cc.STYLES["Blueprint"]["band"]
    for im in (money, love):
        assert im.getpixel((540, 1560)) == yellow            # the band
    box = lambda p: cc.highlight(cc.PILLARS[p]["colour"])[0]       # noqa: E731 - the highlight box behind the main words
    assert _has_colour(money, box("money")) and not _has_colour(money, box("relationships"))
    assert _has_colour(love, box("relationships"))


def test_claude_picks_the_topic_and_the_editor_can_change_it(cc, ready):
    c = cc.get(ready)
    assert c["pillar"] == "other" and "the topic: everything else" in c["message"]
    first = c["options"][0]["draft"]
    c = cc.set_pillar(ready, "mindset")
    assert c["pillar"] == "mindset" and c["options"][0]["draft"] != first
    with pytest.raises(cc.CoverProblem):
        cc.set_pillar(ready, "sports")


def test_settings(cc, tmp_path):
    with pytest.raises(cc.CoverProblem):
        cc.set_settings(inbox_path=str(tmp_path / "missing"))
    d = tmp_path / "Drive Clips"
    d.mkdir()
    assert cc.set_settings(inbox_path=str(d))["inbox"] == str(d)
    with pytest.raises(cc.CoverProblem):
        cc.set_settings(style="Neon")
    assert cc.set_settings(brand="Him-eesh Madaan")["settings"]["brand"] == "Him-eesh Madaan"


def test_one_headline_that_is_too_long_never_ends_the_job(cc, monkeypatch):
    """Claude gave the same hook twice, one word too long (Sharry Mann, clip 7): only that headline is asked for again."""
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    fake = FakeClaude(cc, [])
    monkeypatch.setattr(cc, "_ask", fake)
    long = ("Pizza dough became a very big hit song?", "Putin's real plan", "Nobody saw this")
    fake.plans = [_plan(cc, long), _plan(cc, long), {"options": [{"n": 1, "hook": "Still far too many words here in it", "accent": "x"}]},
                  {"options": [{"n": 1, "hook": "A hit from dough", "accent": "dough"}, {"n": 2, "hook": "Not asked for", "accent": "Not"}]}]
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "ready", c["message"]
    assert [o["hook"] for o in c["options"]] == ["A hit from dough", "Putin's real plan", "Nobody saw this"]
    assert c["options"][0]["accent"] == "dough" and "8 words" in next(x for x in fake.asked if "break a rule" in x)


def test_no_download_is_asked_for_when_the_portrait_model_is_there(cc, monkeypatch, tmp_path):
    assert cc.MATTE_MODEL.exists() and cc.status()["cutouts"]["status"] == "on"       # it ships with the code
    monkeypatch.setattr(cc, "MATTE_MODEL", tmp_path / "gone.onnx")
    monkeypatch.setattr(cc, "seg_model", lambda: None)
    assert cc.status()["cutouts"]["status"] == "off"                                  # only then the page offers one


def test_a_normal_install_brings_everything_the_covers_need():
    """On an Apple-chip Mac nothing else installs onnxruntime (the transcriber there is another one), and without it the
    cut-outs quietly stop working."""
    wanted = (Path(__file__).parents[1] / "requirements.txt").read_text(encoding="utf-8")
    assert all(x in wanted for x in ("pillow==", "opencv-python-headless==", "onnxruntime=="))


def test_cutouts_keep_the_person_not_the_sofa(cc):
    mask = Image.new("L", (1000, 800), 255)          # the model kept everything, sofa included
    out = cc._keep_person(mask, (0.45, 0.2, 0.1, 0.15))  # face centred at x=500, 100 wide
    assert out.getpixel((500, 500)) == 255           # the body
    assert out.getpixel((900, 500)) == 0             # the sofa four face-widths away
    assert out.getpixel((500, 20)) == 0              # nothing above the head
    assert cc._keep_person(mask, None) is mask


def test_a_working_clip_left_by_a_closed_console_can_start_again(cc):
    _clip(cc)
    cc.check_inbox()
    st = cc.load()
    st["clips"][0]["status"] = "working"
    cc.save(st)
    cc.recover()
    c = cc.load()["clips"][0]
    assert c["status"] == "failed" and "Make covers again" in c["message"]


def test_routes(cc, monkeypatch, tmp_path):
    monkeypatch.setenv("PB_RUNS_DIR", str(tmp_path / "runs"))
    from fastapi.testclient import TestClient
    from app.main import app
    api = TestClient(app)
    _clip(cc)
    assert api.post("/api/clip-covers/check").json()["added"] == 1
    d = api.get("/api/clip-covers").json()
    assert d["max_words"] == 7 and set(d["styles"]) == {"Blueprint"}
    assert set(d["pillars"]) == {"relationships", "money", "mindset", "other"}
    cid = d["clips"][0]["id"]
    r = api.post(f"/api/clip-covers/{cid}/1/words", json={"hook": "a b c d e"})
    assert r.status_code == 400
    assert api.post(f"/api/clip-covers/{cid}/pillar", json={"pillar": "sports"}).status_code == 400
    assert api.get("/api/clip-covers/file", params={"path": "../../etc/passwd"}).status_code == 404


def test_stock_pictures_are_checked_and_rejects_never_reach_a_cover(cc, tmp_path):
    """A search can return anything, so Claude looks at every stock picture first; a rejected one is deleted."""
    d = cc.root() / "work" / "vet"
    d.mkdir(parents=True)
    items = []
    for n in ("a.jpg", "b.jpg", "c.jpg"):
        _photo(d / n)
        items.append({"file": cc._rel(d / n), "source": "commons"})
    fake = FakeClaude(cc, [])
    fake.reject = {"b.jpg"}
    cc._ask = fake
    kept = cc._vet(d, items, "an empty cinema hall")
    assert [Path(x["file"]).name for x in kept] == ["a.jpg", "c.jpg"]
    assert not (d / "b.jpg").exists() and (d / "a.jpg").exists()
    assert "an empty cinema hall" in fake.asked[-1] and "no political rallies" in fake.asked[-1]


def test_if_the_picture_check_cannot_run_nothing_is_used(cc):
    d = cc.root() / "work" / "vet2"
    d.mkdir(parents=True)
    _photo(d / "a.jpg")

    def broken(folder, text):
        raise cc.CoverProblem("Claude isn't reachable.")
    cc._ask = broken
    assert cc._vet(d, [{"file": cc._rel(d / "a.jpg"), "source": "commons"}], "a sunrise") == []
    assert not (d / "a.jpg").exists()


def test_every_option_has_a_youtube_thumbnail_and_the_text_checklist(cc, ready):
    for o in cc.get(ready)["options"]:
        assert Image.open(cc.root() / o["youtube_draft"]).size == (1280, 720)     # quick to draw, so sharp on the page
        for fmt in cc.FORMATS:
            assert set(o["checks"][fmt]) == ({"leading", "alignment", "contrast", "hierarchy", "tracking", "mobile"}
                                             | ({"spacing", "faces", "pictures"} if fmt == "youtube" else set()))
            assert all(v["ok"] for k, v in o["checks"][fmt].items() if k != "pictures"), o["checks"][fmt]      # nothing is found offline


def test_the_guest_is_left_himeesh_right_and_their_faces_the_same_size(cc):
    for spots in (cc.LAYOUT_SPOTS["duo"], cc.LAYOUT_SPOTS["scene"], cc.LAYOUT_SPOTS_PLAIN["duo"]):
        g, h = spots["guest"], spots["host"]
        assert g[0] < h[0]                      # guest on the left
        assert g[1] == h[1] and g[2] == h[2]    # same face line, same face size


def test_low_contrast_behind_the_words_is_darkened_until_it_passes(cc):
    pal = cc.palette("Blueprint", "mindset")
    canvas = Image.new("RGB", (1080, 1920), (235, 235, 235))     # a white shirt behind the words
    rep = cc._draw_words(canvas, "NOT ONE", "RELAXED MEMORY", pal, cx=540, bottom=1500, maxw=920, big2=200, big1=96,
                         s=1.0, fmt="instagram")
    assert rep["contrast"]["ok"] and "darkened" in rep["contrast"]["note"]
    assert rep["hierarchy"]["ok"] and rep["alignment"]["ok"] and rep["leading"]["ok"]


def test_the_mobile_test_fails_words_too_small_for_a_phone(cc):
    rep = cc._mobile({"_caps": (20, 40)}, "instagram", 1080, 300)   # 40 px capitals shrink to 4 px on the grid
    assert not rep["mobile"]["ok"] and "profile grid" in rep["mobile"]["note"]


def test_the_two_look_at_each_other(cc):
    """The guest stands on the left and must look right, Himeesh on the right and must look left; a photo looking the
    other way is mirrored, one looking straight out is left alone."""
    st = {"photos": {"a": {"facing": "picture-left"}, "b": {"facing": "picture-right"}, "c": {"facing": "straight"}, "d": {}}}
    assert cc._faces_away(st, "a", toward="right")          # guest looking left, away from Himeesh: mirrored
    assert not cc._faces_away(st, "b", toward="right")      # guest already looking at Himeesh
    assert not cc._faces_away(st, "a", toward="left")       # Himeesh looking left, at the guest
    assert cc._faces_away(st, "b", toward="left")
    assert not cc._faces_away(st, "c", toward="left") and not cc._faces_away(st, "d", toward="right")


def test_photos_are_tagged_again_when_their_facing_is_missing(cc, ready):
    st = cc.load()
    k = next(iter(st["photos"]))
    st["photos"][k].pop("facing", None)
    cc.save(st)
    fake = FakeClaude(cc, [])
    cc._ask = fake
    assert cc.tag_photos(cc.root() / "work" / "t") == 1
    assert cc.load()["photos"][k]["facing"] == "picture-left"
    assert "OF THE PICTURE" in fake.asked[-1] and "plainly a different person" in fake.asked[-1]



def test_photos_feel_like_a_conversation(cc):
    """Shashank: "must feel like they are talking; reaction according to the emotion". The guest is mid-sentence,
    Himeesh listens, both are turned side-on with level eyes, and a smile never goes on an emotional clip."""
    st = {"photos": {
        "smile": {"person": "H", "expression": "smiling", "talking": False, "facing": "picture-left", "gaze": "off camera left", "face": [0, 0, 1, 1], "file": "a"},
        "talks": {"person": "H", "expression": "sad", "talking": True, "facing": "picture-left", "gaze": "off camera left", "face": [0, 0, 1, 1], "file": "b"},
        "front": {"person": "H", "expression": "sad", "talking": False, "facing": "straight", "gaze": "camera", "face": [0, 0, 1, 1], "file": "c"},
        "down": {"person": "H", "expression": "sad", "talking": False, "facing": "picture-left", "gaze": "down", "face": [0, 0, 1, 1], "file": "d"},
        "best": {"person": "H", "expression": "sad", "talking": False, "facing": "picture-left", "gaze": "off camera left", "face": [0, 0, 1, 1], "file": "e"},
    }}
    order = cc.ordered_photos("H", "emotional", st, "host")
    assert order[0] == "best" and order[-1] == "smile"
    assert cc.ordered_photos("H", "emotional", st, "guest")[0] == "talks"


def test_a_smile_on_an_emotional_clip_is_sent_back(cc):
    st = {"photos": {"hs": {"person": cc.host(), "expression": "smiling"}, "hq": {"person": cc.host(), "expression": "sad"}}}
    plan = {"mood": "emotional", "pillar": "mindset", "guest": "",
            "options": [{"layout": "duo", "hook": "I lost my 20s", "accent": "20s", "host_photo": "hs"}]}
    assert any("wrong emotion" in x for x in cc.check_plan(plan, st))
    plan["options"][0]["host_photo"] = "hq"
    assert not any("wrong emotion" in x for x in cc.check_plan(plan, st))


def test_a_decade_keeps_its_small_s(cc):
    assert cc._caps_text("my 20s") == "MY 20s" and cc._caps_text("lost it") == "LOST IT"


def test_a_chair_the_wall_colour_is_keyed_but_not_clothes(cc):
    """The studio chair (the wall's green with little colour) is taken out of the cut-out even well inside it; the face
    is never touched; and a guest dressed in the wall's colour keeps their clothes (only the edge is keyed then)."""
    import numpy as np
    wall, chair, skin = (20, 70, 62), (80, 98, 90), (200, 150, 120)
    im = Image.new("RGB", (400, 300), wall)
    d = ImageDraw.Draw(im)
    d.rectangle((100, 60, 300, 300), fill=skin)        # the person
    d.rectangle((60, 150, 140, 300), fill=chair)       # a chair beside them, inside the cut-out
    mask = Image.new("L", (400, 300), 0)
    ImageDraw.Draw(mask).rectangle((100, 60, 300, 300), fill=255)     # the model kept the person...
    ImageDraw.Draw(mask).rectangle((60, 150, 140, 300), fill=255)     # ...and the chair
    face = (0.35, 0.22, 0.2, 0.2)
    out = np.asarray(cc._key_wall(im, mask, face))
    assert out[250, 75] < 60 and out[250, 220] > 200 and out[100, 200] > 200
    green_suit = Image.new("RGB", (400, 300), wall)
    ImageDraw.Draw(green_suit).rectangle((100, 60, 300, 300), fill=chair)
    out = np.asarray(cc._key_wall(green_suit, mask, face))
    assert out[250, 200] > 200                         # most of the person: clothes, kept


def test_flows_star_is_no_reason_to_turn_a_reel_picture_down(cc, monkeypatch, tmp_path):
    """Clip 7, 2026-12-28: six good pictures were turned down for the star Google Flow puts in the corner, and the reel covers stayed black."""
    asked = []
    monkeypatch.setattr(cc, "_ask", lambda d, prompt, *a, **k: asked.append(prompt) or '{"approved": ["a.png"]}')
    d = cc.root() / "work"
    d.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 20)).save(d / "a.png")
    for source in ("ai", "commons"):
        assert cc._vet(d, [{"file": cc._rel(d / "a.png"), "source": source}], "a bird")
    assert "four-pointed star" in asked[0] and "four-pointed star" not in asked[1]
    pic = Image.new("RGB", (2688, 1512), "black")
    pic.paste("white", (2380, 1200, 2500, 1320))                         # where the star is
    assert cc._fit(pic, 1080, 1229, (0.5, 0.35)).getextrema() == ((0, 0),) * 3        # and it isn't on the cover
    c = {"makes": "reel", "guest": "", "options": [], "plan": {"backdrop": {"scene": "a bird"}}, "backdrop": {"scene": [], "looked": ["instagram"]}}
    assert "plain black" in cc._missing(c)


def test_a_mixed_warm_and_teal_backdrop_is_not_keyed(cc):
    """Sharry Mann's studio: warm bookshelves and teal in about equal parts. Their 'average' is an olive near a beige
    shirt, and keying it cut holes in his shirt. Only one clear green/teal backdrop is keyed."""
    import numpy as np
    shelves, teal, shirt = (150, 105, 60), (25, 75, 80), (170, 153, 135)
    im = Image.new("RGB", (400, 300), teal)
    ImageDraw.Draw(im).rectangle((0, 0, 200, 300), fill=shelves)
    ImageDraw.Draw(im).rectangle((140, 60, 260, 300), fill=shirt)
    mask = Image.new("L", (400, 300), 0)
    ImageDraw.Draw(mask).rectangle((140, 60, 260, 300), fill=255)
    out = np.asarray(cc._key_wall(im, mask, (0.4, 0.22, 0.2, 0.2)))
    assert out[250, 200] > 200
    assert cc._wall_hue(np.array([30.0] * 50 + [185.0] * 50)) is None      # half warm, half teal: no single wall
    assert 150 <= cc._wall_hue(np.array([160.0] * 70 + [30.0] * 30)) <= 170   # Taapsee's teal wall: keyed


def test_the_portrait_matte_drops_stray_patches(cc):
    import numpy as np
    m = Image.new("L", (400, 300), 0)
    d = ImageDraw.Draw(m)
    d.ellipse((150, 50, 250, 300), fill=255)           # the person
    d.rectangle((10, 250, 40, 290), fill=255)          # a stray patch away from them
    d.rectangle((300, 10, 399, 40), fill=20)           # faint haze
    a = np.asarray(cc._clean_matte(m, (0.4, 0.2, 0.2, 0.2)))
    assert a[150, 200] > 240 and a[270, 25] < 10 and a[25, 350] == 0


def test_the_font_is_chosen_and_every_choice_draws(cc):
    """Shashank: font options to choose from, each with an example. The choice is saved, a bad one is refused, and each
    font draws a cover that passes the checklist."""
    assert cc.load()["settings"]["typeface"] == cc.DEFAULT_TYPEFACE
    cc.set_settings(typeface="manrope")
    assert cc.load()["settings"]["typeface"] == "manrope"
    with pytest.raises(cc.CoverProblem):
        cc.set_settings(typeface="comic-sans")
    assert set(cc.status()["typefaces"]) == set(cc.TYPEFACES)


def test_the_main_words_pop_on_their_highlight(cc):
    for pillar in cc.PILLARS:
        box, words = cc.highlight(cc.PILLARS[pillar]["colour"])
        assert cc._ratio(cc._lum(box), cc._lum(words)) >= cc.MIN_CONTRAST
    box, words = cc.highlight(cc.PILLARS["other"]["colour"])        # the book's yellow: black words
    assert words == (10, 10, 11)


def test_three_picture_ideas_each_tied_to_a_quote(cc):
    """Shashank (2026-12-15): "it should be relevant to the context". Claude gives three ideas, each quoting the words
    it comes from; each new picture takes the next idea; the guide no longer tells Claude to skip personal stories."""
    guide = (Path(cc.__file__).parent / "clip_covers_guide.md").read_text()
    assert "Nearly every clip gets one" in guide and "no hourglass" in guide
    assert "Many clips need no picture" not in guide
    assert '"from"' in cc.PLAN_PROMPT and "no hourglass" in cc.PLAN_PROMPT
    plan = {"backdrop": {"scene_ideas": [{"picture": f"idea {i}", "from": "words"} for i in range(3)],
                         "scene": "idea 0", "scene_search": "", "famous": []}}
    seen = []
    import app.tools as t
    orig = t.switched_on, t.make_image, t.one
    try:
        t.switched_on = lambda use: ["cloudflare"]
        t.make_image = lambda tid, prompt, dest, aspect, http=None: seen.append(prompt) or None
        for start in range(3):
            cc._scene_pictures(plan, cc.root() / "work" / "x", start=start, fetch=lambda *a: [])
    finally:
        t.switched_on, t.make_image, t.one = orig
    assert seen == ["idea 0", "idea 1", "idea 2"]


def test_every_option_has_its_own_photos_and_picture(cc):
    """Shashank (2026-12-15): "every cover option should use different images of Himeesh and the Guest", and each
    option gets a different picture idea. Repeats Claude asks for are swapped for the best unused photo."""
    him = cc.host()
    st = {"photos": {**{f"h{i}": {"person": him, "file": f"h{i}.jpg", "expression": "thoughtful"} for i in range(3)},
                     **{f"g{i}": {"person": "Guest", "file": f"g{i}.jpg", "expression": "serious"} for i in range(3)}}}
    bd = {"scene": [{"file": f"s{i}.jpg", "source": "ai"} for i in range(3)], "famous": []}
    plan = {"mood": "serious"}
    asks = [{"layout": "duo", "host_photo": "h0", "guest_photo": "g0"},
            {"layout": "solo", "host_photo": "", "guest_photo": "g0"},
            {"layout": "duo", "host_photo": "h0", "guest_photo": "g1"}]
    used = {"host": set(), "guest": set()}
    opts = [cc._option_from(o, i + 1, bd, plan, {"guest": "Guest", "sha": "x"}, st, used) for i, o in enumerate(asks)]
    assert len({o["host_photo"] for o in opts}) == 3 and len({o["guest_photo"] for o in opts}) == 3
    assert opts[0]["host_photo"] == "h0" and opts[0]["guest_photo"] == "g0"     # Claude's first choices are kept
    assert [o["scene"] for o in opts] == [0, 1, 2]
    assert "DIFFERENT host_photo" in cc.PLAN_PROMPT


def test_only_clear_ai_pictures_reach_a_cover(cc, tmp_path):
    """Shashank (2026-12-15): "it's blurry, we need to make images or environments that are clear". A small AI
    picture (it would be stretched soft) is dropped before the check; the check itself rejects soft or glitchy ones;
    and the picture maker is asked for tack-sharp detail."""
    from app import tools as t
    assert "tack-sharp" in t.PICTURE_STYLE and "Not blurry" in t.PICTURE_STYLE
    assert "CLEAR" in cc.VET_PROMPT and "blurry" in cc.VET_PROMPT
    small, big = tmp_path / "s.jpg", tmp_path / "b.jpg"
    Image.new("RGB", (768, 768), (90, 90, 90)).save(small)
    Image.new("RGB", (1024, 1024), (90, 90, 90)).save(big)
    assert not cc._big_enough(small) and cc._big_enough(big)
    plan = {"backdrop": {"scene_ideas": [{"picture": "a cinema", "from": ""}], "scene": "a cinema",
                         "scene_search": "", "famous": []}}
    orig = t.switched_on, t.make_image, t.one

    def make(tid, prompt, dest, aspect, http=None):
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (768, 768), (90, 90, 90)).save(dest)
        return {"file": dest, "cost": 0.0}
    try:
        t.switched_on, t.make_image = (lambda use: ["pollinations"]), make
        t.one = lambda tid: {"name": "x"}
        got = cc._scene_pictures(plan, cc.root() / "work" / "y", fetch=lambda *a: [], stock=False)
    finally:
        t.switched_on, t.make_image, t.one = orig
    assert got == [] and not list((cc.root() / "work" / "y").glob("scene-ai-*"))



def test_a_hook_too_small_on_a_phone_is_made_shorter(cc, monkeypatch):
    """Sharry Mann clip 9: "Why foreigners never leave?" was unreadable in YouTube search on a phone. Claude rewrites
    such a hook shorter, once; the new one is kept only if it reads on a phone, else the old one stays."""
    bad = {"youtube": {"mobile": {"ok": False, "note": "small line 5 px"}}}
    good = {"youtube": {"mobile": {"ok": True, "note": ""}}}
    clip = {"id": "c1", "plan": {"why": "Foreigners stay in India."}, "options": [
        {"n": 1, "hook": "Why foreigners never leave?", "accent": "leave", "checks": bad},
        {"n": 2, "hook": "Lived close, never went", "accent": "never", "checks": good}]}
    store = {"clips": [clip]}
    monkeypatch.setattr(cc, "load", lambda: store)
    monkeypatch.setattr(cc, "save", lambda st: None)
    monkeypatch.setattr(cc, "get", lambda cid: clip)
    monkeypatch.setattr(cc, "_clip", lambda st, cid: clip)
    monkeypatch.setattr(cc, "_update", lambda cid, **kw: None)
    monkeypatch.setattr(cc, "transcript_text", lambda c: "text")
    drawn = []

    def draw(cid, n):
        o = cc._opt(clip, n)
        o["checks"] = good if len(o["hook"].split()) <= 2 else bad
        drawn.append((n, o["hook"]))
    monkeypatch.setattr(cc, "draw_option", draw)
    asked = []
    monkeypatch.setattr(cc, "_ask", lambda folder, text: asked.append(text) or
                        '```json\n{"options": [{"n": 1, "hook": "They never leave", "accent": "leave"}]}\n```')
    import tempfile
    work = Path(tempfile.mkdtemp())
    cc._fit_phones("c1", work)
    assert "Option 1" in asked[0] and "Option 2" not in asked[0]
    assert clip["options"][0]["hook"] == "Why foreigners never leave?"      # 3 words still too small: old kept
    monkeypatch.setattr(cc, "_ask", lambda folder, text: '{"options": [{"n": 1, "hook": "Never leave?", "accent": "leave"}]}')
    clip["options"][0]["checks"] = bad
    cc._fit_phones("c1", work)
    assert clip["options"][0]["hook"] == "Never leave?" and not cc._fails_phone(clip["options"][0])
    assert clip["options"][1]["hook"] == "Lived close, never went"           # a hook that reads is left alone


def test_a_clip_makes_only_the_format_it_is_for(cc, ready, tmp_path):
    """Shashank, 2026-12-16: a toggle for reel cover or YouTube thumbnail, chosen before uploading. New clips take the
    page's choice; each clip can change it; only that format is drawn, checked and saved."""
    assert cc.get(ready).get("makes") == "both"                        # the default makes both, as before
    cc.set_makes(ready, "youtube")
    o = cc.get(ready)["options"][0]
    assert o["youtube_draft"] and not o["draft"] and set(o["checks"]) == {"youtube"}
    c = cc.pick(ready, 1)
    assert set(c["options"][0]["saved"]["files"]) == {"youtube"}
    assert not list(cc.final_dir().glob("*Reel cover*"))
    cc.set_makes(ready, "reel")
    o = cc.get(ready)["options"][0]
    assert o["draft"] and not o["youtube_draft"] and set(o["checks"]) == {"instagram"}
    with pytest.raises(cc.CoverProblem):
        cc.set_makes(ready, "poster")
    cc.set_settings(makes="reel")                                        # the page's choice for clips added next
    _photo(cc.inbox() / "x.jpg")                                         # not a video: ignored
    import shutil
    src = Path(cc.get(ready)["file"])
    shutil.copy(src, cc.inbox() / "another clip.mp4")
    with open(cc.inbox() / "another clip.mp4", "ab") as f:
        f.write(b"different")
    cc.check_inbox()
    assert cc.load()["clips"][0]["makes"] == "reel"
