"""New words in the editor's direction, what the bot learns from the team, and the team's own photos. Shashank, 2026-12-29."""
import json

import pytest
from PIL import Image

from test_clip_covers import FakeClaude, _clip, _people, _photo, _plan, cc  # noqa: F401 - cc is the fixture

SAID = ("तो फाइनली 2027 इज ऑलमोस्ट हियर।", "मैंने एक चीज नोटिस करी है।")


def _w(text, accent, line=SAID[0], **kw):
    return {"text": text, "accent": accent, "lines": [], "why": "another angle", "from": line, "said": False, "against": "", **kw}


@pytest.fixture()
def made(cc, monkeypatch):  # noqa: F811
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [_plan(cc)]))
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    assert cc.get(cid)["options"], cc.get(cid)["message"]
    return cid


class Says:
    def __init__(self, *answers):
        self.answers, self.asked, self.folders = list(answers), [], []

    def __call__(self, folder, text):
        self.asked.append(text)
        self.folders.append(folder)
        return "```json\n" + json.dumps(self.answers.pop(0)) + "\n```"


# ------------------------------------------------------------------ a direction

def test_a_direction_gives_texts_to_pick_from_and_only_the_words_change(cc, made, monkeypatch):  # noqa: F811
    from app import clip_covers_directions as dr
    from app import clip_covers_learning as le
    le.add("Prefer questions to the viewer")
    fake = Says({"texts": [_w("YOUR MINDSET DECIDES EVERYTHING", "MINDSET"), _w("CHANGE YOUR MINDSET BEFORE 2027", "MINDSET"), _w("IS YOUR MINDSET READY?", "MINDSET"),
                           _w("A MINDSET NOBODY TALKED ABOUT", "MINDSET", "this was never said by anyone here"),
                           _w("SEVEN WORDS ARE TOO MANY FOR MINDSET", "MINDSET")], "cannot": ""})
    monkeypatch.setattr(cc, "_ask", fake)
    before = cc.get(made)
    dr.ask(made, 2, "Use the word mindset here", background=False)
    c = cc.get(made)
    assert "Use the word mindset here" in fake.asked[0] and before["options"][1]["hook"] in fake.asked[0] and "Prefer questions to the viewer" in fake.asked[0]
    assert [x["hook"] for x in c["directed"]["2"]["texts"]] == ["YOUR MINDSET DECIDES EVERYTHING", "CHANGE YOUR MINDSET BEFORE 2027", "IS YOUR MINDSET READY?"]
    assert c["options"] == before["options"] and c["status"] == before["status"] and "3 new texts for cover 2" in c["message"]
    x = c["directed"]["2"]["texts"][2]
    dr.use(made, 2, x["id"])
    o, was = cc.get(made)["options"][1], before["options"][1]
    assert (o["hook"], o["accent"], o["own_words"]) == ("IS YOUR MINDSET READY?", "MINDSET", True)
    assert {k for k in o if o[k] != was.get(k)} <= {"hook", "accent", "lines", "own_words", "from_menu", "said", "against", "draft", "youtube_draft", "checks", "saved"}
    assert o["youtube_draft"] != was["youtube_draft"] and cc.get(made)["options"][0] == before["options"][0]
    what = [n["what"] for n in le.load()["choices"]]
    assert any("Use the word mindset here" in w for w in what) and any('picked "IS YOUR MINDSET READY?"' in w and "passed over" in w for w in what)


def test_a_direction_may_break_a_rule_and_then_says_so(cc, made, monkeypatch):  # noqa: F811
    from app import clip_covers_directions as dr
    long = _w("THIS IS WHAT YOUR MINDSET DOES TO YOU", "MINDSET", against="Longer than 6 words, as you asked.")
    never = _w("आपका माइंडसेट", "माइंडसेट", against="In Hindi letters, as you asked.")
    monkeypatch.setattr(cc, "_ask", Says({"texts": [long, never, _w("MINDSET FIRST", "MINDSET"), _w("FIX YOUR MINDSET", "MINDSET")]}))
    dr.ask(made, 1, "make it eight words", background=False)
    got = cc.get(made)["directed"]["1"]["texts"]
    assert [bool(x["against"]) for x in got] == [True, False, False]
    dr.use(made, 1, got[0]["id"])
    o = cc.status()["clips"][0]["options"]
    assert o[0]["rule_note"] == "Longer than 6 words, as you asked." and not o[1]["rule_note"]
    assert not [p for p in cc.check_plan({**cc.get(made)["plan"], "options": cc.get(made)["options"]}, cc.load()) if "at most" in p]     # it stays when covers are made again
    cc.set_words(made, 1, "Other words now")
    assert not cc.status()["clips"][0]["options"][0]["rule_note"]


def test_nothing_true_in_that_direction_leaves_the_cover_as_it_was(cc, made, monkeypatch):  # noqa: F811
    from app import clip_covers_directions as dr
    before = cc.get(made)
    no = {"texts": [_w("HE WON THE LOTTERY", "LOTTERY", "he won the lottery in march")], "cannot": "Nobody wins a lottery in this clip."}
    monkeypatch.setattr(cc, "_ask", Says(no, no))
    dr.ask(made, 1, "say he won the lottery", background=False)
    c = cc.get(made)
    assert c["options"] == before["options"] and c["status"] == before["status"] and "Nobody wins a lottery" in c["message"]
    with pytest.raises(cc.CoverProblem, match="direction first"):
        dr.ask(made, 1, "  ", background=False)
    with pytest.raises(cc.CoverProblem, match="aren't on the list"):
        dr.use(made, 1, "w1")


# ------------------------------------------------------------------ learning

def test_it_learns_from_choices_and_uses_what_it_saw_twice(cc, monkeypatch):  # noqa: F811
    from app import clip_covers_learning as le
    for i in range(3):
        le.note(f"Changed the words {i}", "clip 1")
    le.note("Changed the words 2", "clip 1")                                                # the same thing twice in a row counts once
    ids = [x["id"] for x in le.load()["choices"]]
    assert len(ids) == 3
    monkeypatch.setattr(cc, "_ask", Says({"preferences": [{"id": "", "text": "Prefer questions", "about": "texts", "evidence": ids[:2]},
                                                          {"id": "", "text": "Avoid the word secret", "about": "texts", "evidence": [ids[2], "made up"]},
                                                          {"id": "", "text": "Rests on nothing", "about": "texts", "evidence": ["nope"]}]}))
    le.learn()
    p = {x["text"]: x for x in le.page()["preferences"]}
    assert set(p) == {"Prefer questions", "Avoid the word secret"} and p["Prefer questions"]["used"] and not p["Avoid the word secret"]["used"]
    assert p["Prefer questions"]["because"] == ["Changed the words 0", "Changed the words 1"] and le.page()["waiting"] == 0
    assert "Prefer questions" in le.for_prompt("texts") and "secret" not in le.for_prompt("texts") and not le.for_prompt("faces")
    le.edit(p["Avoid the word secret"]["id"], on=True)
    assert "secret" in le.for_prompt("texts")
    # seen once more: the same preference, now with better words
    le.note("Changed another", "clip 2")
    new = le.load()["choices"][-1]["id"]
    monkeypatch.setattr(cc, "_ask", Says({"preferences": [{"id": p["Prefer questions"]["id"], "text": "Prefer questions to the viewer", "evidence": [new]}], "drop": [p["Avoid the word secret"]["id"]]}))
    le.learn()
    got = {x["text"]: x["seen"] for x in le.page()["preferences"]}
    assert got == {"Prefer questions to the viewer": 3, "Avoid the word secret": 1}          # switched on by the team: it can't be dropped


def test_the_team_has_the_last_word(cc, monkeypatch):  # noqa: F811
    from app import clip_covers_learning as le
    le.note("A", "clip 1")
    a = le.load()["choices"][0]["id"]
    wrong = {"preferences": [{"id": "", "text": "Always write about brains", "about": "texts", "evidence": [a]}, {"id": "", "text": "Prefer sad faces", "about": "faces", "evidence": [a]}]}
    monkeypatch.setattr(cc, "_ask", Says(wrong))
    le.learn()
    p = {x["text"]: x["id"] for x in le.page()["preferences"]}
    le.edit(p["Always write about brains"], remove=True)
    le.edit(p["Prefer sad faces"], text="Prefer thoughtful faces")
    le.note("B", "clip 1")
    b = le.load()["choices"][-1]["id"]
    fake = Says({"preferences": [{"id": "", "text": "Always write about brains", "about": "texts", "evidence": [b]},
                                 {"id": p["Prefer sad faces"], "text": "Prefer crying faces", "evidence": [b]}], "drop": [p["Prefer sad faces"]]})
    monkeypatch.setattr(cc, "_ask", fake)
    le.learn()
    assert [(x["text"], x["by"], x["used"]) for x in le.page()["preferences"]] == [("Prefer thoughtful faces", "team", True)]
    told = json.loads((fake.folders[0] / "choices.json").read_text(encoding="utf-8"))
    assert told["team"] == ["Prefer thoughtful faces"] and "Always write about brains" in told["deleted"] and [x["what"] for x in told["new"]] == ["B"]
    with pytest.raises(cc.CoverProblem):
        le.add("Prefer thoughtful faces")


def test_a_failed_lesson_loses_nothing(cc, monkeypatch):  # noqa: F811
    from app import clip_covers_learning as le
    le.note("A", "clip 1")
    monkeypatch.setattr(cc, "_ask", lambda *a: (_ for _ in ()).throw(cc.CoverProblem("Claude can't be reached.")))
    le.learn()
    assert le.page()["waiting"] == 1 and "can't be reached" in le.page()["error"] and not le.page()["working"]
    le._now.update(failed_at=0.0, error="")


def test_choices_on_the_page_are_written_down_and_reach_the_plan(cc, made, monkeypatch):  # noqa: F811
    from app import clip_covers_learning as le
    cc.set_words(made, 1, "Fear is a liar", "liar")
    o = cc.get(made)["options"][0]
    key = next(k for k, v in cc.load()["photos"].items() if v["person"] == "Himeesh" and k != o["host_photo"])
    cc.swap_photo(made, 1, "host", key)
    cc.pick(made, 1)
    cc.pick(made, 1)                                                                        # saved already: nothing new
    what = [x["what"] for x in le.load()["choices"]]
    assert len(what) == 3 and 'to "Fear is a liar" by hand' in what[0] and "changed the photo of the host" in what[1] and what[2].startswith("Downloaded the")
    le.add("Prefer short texts")
    fake = FakeClaude(cc, [_plan(cc)])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.make(made, background=False)
    assert any("Prefer short texts" in t for t in fake.asked if t.startswith("You plan the covers"))


# ------------------------------------------------------------------ the team's photos

def _entry(fid, name, folder=False):
    link = f"https://drive.google.com/drive/folders/{fid}" if folder else f"https://drive.google.com/file/d/{fid}/view"
    return (f'<div class="flip-entry" id="entry-{fid}" tabindex="0" role="link"><div class="flip-entry-info"><a href="{link}">'
            f'<div class="flip-entry-title">{name}</div></a></div></div></div>')


@pytest.fixture()
def drive_photos(cc, tmp_path, monkeypatch):  # noqa: F811
    """A shared folder with photos of two people, told apart by their colour instead of their face."""
    monkeypatch.setenv("PB_DOWNLOAD_STAGING", str(tmp_path / "staging"))
    from app import clip_drive, drive
    from app import clip_drive_photos as dp
    from app import clip_covers_stills as cs
    pages = {"TOPfolder0000": _entry("host-photo-1", "h1.jpg") + _entry("guest-photo-1", "g1.jpg") + _entry("nobody-photo1", "wall.jpg") + _entry("raw-photo-0001", "x.CR3")
             + _entry("SUBfolder0000", "Sharry", True), "SUBfolder0000": _entry("guest-photo-2", "g2.png") + _entry("unsure-photo1", "u.jpg")}
    monkeypatch.setattr(clip_drive, "folder_page", lambda f: pages[f])
    colours, fetched = {"host": (200, 40, 40), "guest": (40, 40, 200), "nobody": (0, 200, 0), "unsure": (128, 128, 128)}, []

    def download(job, fid):
        fetched.append(fid)
        part = drive.staging_dir() / f"{fid}.part"
        im = Image.new("RGB", (5000 if fid == "guest-photo-1" else 900, 900), colours[fid.split("-")[0]])
        im.putpixel((0, 0), (len(fetched), 0, 0))
        im.save(part, "PNG" if fid == "guest-photo-2" else "JPEG")
        return part, "from drive.jpg"
    monkeypatch.setattr(drive, "_download", download)

    def at(self, file, inside=""):
        r, g, b = Image.open(file).convert("RGB").getpixel((400, 400))
        if g > 150:
            return "", False, "without a clear face"
        return ("Himeesh", True, "") if r > 150 else (self.guest, abs(r - b) > 50, "")
    monkeypatch.setattr(dp._Look, "at", at)
    monkeypatch.setattr(cs, "works", lambda: False)
    monkeypatch.setattr(cc, "tag_photos", lambda work: 0)
    dp._state.update(status="idle", message="")
    dp.fetched = fetched
    return dp


def test_photos_from_drive_are_filed_by_person_and_only_once(cc, drive_photos):  # noqa: F811
    dp = drive_photos
    with pytest.raises(cc.CoverProblem, match="guest's name"):
        dp.start("https://drive.google.com/drive/folders/TOPfolder0000", " ", background=False)
    dp.start("https://drive.google.com/drive/folders/TOPfolder0000", "Sharry Mann", background=False)
    s = dp.state()
    assert s["status"] == "done", s
    assert "1 of Himeesh" in s["message"] and "3 of Sharry Mann" in s["message"] and "1 needs a check" in s["message"]
    assert "1 without a clear face" in s["message"] and "save them as JPG" in s["message"]
    assert sorted(p.name for p in (cc.photos_dir() / "Sharry Mann").iterdir()) == ["g1.jpg", "g2.png", "u.jpg"]
    assert max(Image.open(cc.photos_dir() / "Sharry Mann" / "g1.jpg").size) == dp.LONGEST
    listed = cc.status()["photos"]
    assert len(listed["Himeesh"]) == 1 and [x["unsure"] for x in listed["Sharry Mann"]] == [False, False, True] and not any(x["still"] for x in listed["Sharry Mann"])
    n = len(dp.fetched)
    dp.start("https://drive.google.com/drive/folders/TOPfolder0000", "sharry mann", background=False)
    assert "Nothing new" in dp.state()["message"] and len(dp.fetched) == n


def test_a_photo_can_be_put_right_or_taken_off(cc, drive_photos):  # noqa: F811
    dp = drive_photos
    dp.start("https://drive.google.com/drive/folders/TOPfolder0000", "Sharry Mann", background=False)
    u = next(x for x in cc.status()["photos"]["Sharry Mann"] if x["unsure"])
    dp.belongs_to(u["key"], "Himeesh")
    listed = cc.status()["photos"]
    assert len(listed["Himeesh"]) == 2 and not any(x["unsure"] for x in listed["Himeesh"]) and len(listed["Sharry Mann"]) == 2
    dp.remove(u["key"])
    assert len(cc.status()["photos"]["Himeesh"]) == 1 and (cc.root() / "Removed Photos" / "Himeesh" / "u.jpg").is_file()


def test_a_photo_on_a_cover_stays(cc, made):  # noqa: F811
    from app import clip_drive_photos as dp
    with pytest.raises(cc.CoverProblem, match="Cover 1 of"):
        dp.remove(cc.get(made)["options"][0]["host_photo"])


def test_the_bot_tells_the_two_apart_by_their_faces(cc, monkeypatch, tmp_path):  # noqa: F811
    import numpy as np
    from app import clip_covers_stills as cs
    from app import clip_drive_photos as dp
    unit = np.eye(4, dtype=np.float32)
    seen = {}

    class Eyes:
        def faces(self, im):
            return seen["now"]
    monkeypatch.setattr(cs, "works", lambda: True)
    monkeypatch.setattr(cs, "_Eyes", Eyes)
    monkeypatch.setattr(cs, "_memory", lambda: {"Himeesh": np.stack([unit[0]] * 5)})
    f = tmp_path / "x.jpg"
    Image.new("RGB", (50, 50)).save(f)
    look = dp._Look("Sharry Mann")

    def face(like, fh=0.4):
        return {"sig": np.array([like, (1 - like * like) ** 0.5, 0, 0], dtype=np.float32), "fh": fh}
    for faces, inside, want in (([face(0.8)], "", ("Himeesh", True)), ([face(0.1)], "", ("Sharry Mann", True)), ([face(0.42)], "", ("Sharry Mann", False)),
                                ([face(0.48)], "", ("Himeesh", False)), ([face(0.45)], "sharry solo", ("Sharry Mann", True)), ([], "", ("", False)),
                                ([face(0.8), face(0.1, 0.35)], "", ("", False)), ([face(0.8), face(0.1, 0.1)], "", ("Himeesh", True))):
        seen["now"] = faces
        assert look.at(f, inside)[:2] == want, (inside, want)


def test_a_given_photo_with_the_right_face_goes_first_and_they_take_turns(cc):  # noqa: F811
    face = {"face": [0.3, 0.2, 0.3, 0.4], "face_px": 500, "head_cut": False, "turn": 0.4, "gaze": "off camera left", "talking": False, "usable": True, "person": "Himeesh"}
    still = {"still": {"clip": "s", "guest": "G", "t": 11.0}}
    st = {"clips": [], "photos": {"a": {**face, "file": "a", "expression": "sad"}, "b": {**face, "file": "b", "expression": "sad"}, "c": {**face, "file": "c", "expression": "smiling"},
                                  "s1": {**face, **still, "file": "s1", "expression": "sad"}, "s2": {**face, **still, "file": "s2", "expression": "thoughtful"}}}
    c, m = {"sha": "s", "guest": "G"}, {"start": 10.0, "end": 14.0}
    pick = lambda want: cc._fresh("Himeesh", "emotional", st, "host", "", set(), c, m, want)  # noqa: E731
    assert pick("sad") == "a" and pick("thoughtful") == "s2"                                # the feeling decides, not where the photo is from
    st["clips"] = [{"options": [{"host_photo": "a"}]}]
    assert pick("sad") == "b"


def test_the_page_has_it_all(cc, made):  # noqa: F811
    from fastapi.testclient import TestClient
    from app.main import app
    api = TestClient(app)
    d = api.get("/api/clip-covers").json()
    assert d["max_words"] == 6 and d["photo_drive"]["status"] in ("idle", "done") and d["learned"] == 0
    got = api.post("/api/clip-covers/learned", json={"text": "Prefer short texts"}).json()
    pid = got["preferences"][0]["id"]
    assert api.post(f"/api/clip-covers/learned/{pid}", json={"on": False}).json()["preferences"][0]["used"] is False
    assert api.post(f"/api/clip-covers/learned/{pid}", json={"remove": True}).json()["preferences"] == []
    assert api.post("/api/clip-covers/learned/now").status_code == 400
    assert api.post("/api/clip-covers/photo-drive", json={"link": "https://drive.google.com/drive/folders/abcdefghijkl", "guest": ""}).status_code == 400
    assert api.post(f"/api/clip-covers/{made}/1/direction", json={"text": ""}).status_code == 400
