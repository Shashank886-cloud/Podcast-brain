"""The menu of thumbnail texts (app/clip_covers_texts.py). Shashank, 2026-12-28: write the best texts for a clip, let him choose, show a
mockup of each, then make the final three. And his master prompt for the words: the feeling first, 3 to 7 words, backed by the transcript."""
import json

import pytest
from PIL import Image

from test_clip_covers import FakeClaude, _clip, _people, _plan, cc  # noqa: F401 - cc is the fixture

SAID = ("तो फाइनली 2027 इज ऑलमोस्ट हियर।", "मैंने एक चीज नोटिस करी है।")


def _text(text, accent, line=SAID[0], **kw):
    return {"text": text, "accent": accent, "lines": [], "trigger": "Curiosity Gap", "reason": "They fear it too.", "question": "What happens?",
            "from": line, "listen": False, "score": 80, "viewer": "I fear that too.", "change": False, **kw}


def _story(name, mood, time, texts, face="serious", story="two sides"):
    return {"name": name, "emotion": f"{name} feeling", "belief": "Fear is a choice.", "mood": mood, "moment": {"time": time, "until": "", "what": "he tells it"},
            "speaks_to": "worried people", "why": "it is their fear", "guest_face": face, "host_face": "thoughtful", "story": story, "left": "an empty street",
            "right": "a closed bunker door", "full": "an old radio", "reel": "a dark city at night", "texts": texts}


def _menu(**kw):
    return {"emotion": "quiet fear", "belief": "Nobody is safe.", "audience": "everyone",
            "directions": [_story("Dread", "serious", "0:00", [_text("NOBODY IS SAFE NOW", "SAFE"), _text("HE KNEW BEFORE THE WAR", "KNEW"),
                                                                _text("THE NIGHT EVERYTHING STOPPED", "NIGHT")]),
                           _story("Hope", "inspiring", "0:04", [_text("PAISA WON'T SAVE YOU", "SAVE", SAID[1], listen=True), _text("ONE CALL STOPPED A WAR", "CALL", SAID[1], change=True),
                                                                 _text("WHAT STILL GIVES HIM HOPE", "HOPE", SAID[1])], story="failure to success")],
            "best": ["One call stopped a war", "NOBODY IS SAFE NOW"], "titles": ["Is a war coming?"], "names": [], **kw}


class Claude(FakeClaude):
    """Also writes texts."""

    def __init__(self, cc, plans=(), menus=None):
        super().__init__(cc, plans)
        self.menus = list(menus if menus is not None else [_menu()])

    def __call__(self, folder, text):
        if text.startswith("You write the thumbnail texts"):
            self.asked.append(text)
            self.folder = folder
            return "```json\n" + json.dumps(self.menus.pop(0)) + "\n```"
        return super().__call__(folder, text)


@pytest.fixture()
def menu(cc, monkeypatch):  # noqa: F811
    from app import clip_covers_texts as texts
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    fake = Claude(cc)
    monkeypatch.setattr(cc, "_ask", fake)
    cid = cc.load()["clips"][0]["id"]
    cc._update(cid, guest="Dean Graziosi")
    texts.write(cid, background=False)
    return texts, cid, fake


def _ids(c, *hooks):
    return [x["id"] for h in hooks for d in c["texts"]["directions"] for x in d["texts"] if x["hook"] == h]


def test_the_texts_come_as_a_menu_with_the_feeling_first(cc, menu):  # noqa: F811
    _, cid, fake = menu
    c = cc.get(cid)
    assert c["status"] == "choosing" and "6 texts are ready" in c["message"] and not c["options"]
    assert [x["hook"] for d in c["texts"]["directions"] for x in d["texts"] if x["change"]] == ["ONE CALL STOPPED A WAR"]      # labelled on the page
    assert c["texts"]["emotion"] == "quiet fear" and [d["emotion"] for d in c["texts"]["directions"]] == ["Dread feeling", "Hope feeling"]
    ranked = sorted((x for d in c["texts"]["directions"] for x in d["texts"] if x["best"]), key=lambda x: x["best"])
    assert [x["hook"] for x in ranked] == ["ONE CALL STOPPED A WAR", "NOBODY IS SAFE NOW"]
    # Shashank's master prompt is read as he wrote it, beside what is said in the clip
    assert (fake.folder / "text_prompt.md").read_text(encoding="utf-8") == cc.TEXTS.read_text(encoding="utf-8")
    assert "फाइनली" in (fake.folder / "transcript.txt").read_text(encoding="utf-8")
    assert next(x for x in cc.status()["clips"] if x["id"] == cid)["texts"]["titles"] == ["Is a war coming?"]


def test_a_text_that_breaks_a_rule_or_was_never_said_is_left_out(cc, menu, monkeypatch):  # noqa: F811
    texts, cid, _ = menu
    bad = _menu(directions=[_story("Dread", "serious", "0:00", [
        _text("NOBODY IS SAFE NOW", "SAFE"),                                               # was on the menu already
        _text("HE LOST HIS HOUSE", "HOUSE", "यह किसी ने कभी नहीं कहा था दोस्तों"),              # nobody says this
        _text("THIS ONE HAS FAR TOO MANY WORDS FOR IT", "WORDS"), _text("ZINDAGI BADAL GAYI", "GAYI"), _text("THE LAST QUIET NIGHT", "nonsense")])])
    new, out = texts.checked(bad, cc.get(cid))
    assert [x["hook"] for d in new["directions"] for x in d["texts"]] == ["THE LAST QUIET NIGHT"]
    assert new["directions"][0]["texts"][0]["accent"] == "NIGHT" and new["directions"][0]["texts"][0]["best"] == 1
    assert len(out) == 4 and "given before" in out[0] and "transcript" in out[1] and "at most 6" in out[2] and "Hinglish" in out[3]


def test_a_text_only_about_the_guest_is_left_out(cc, menu):  # noqa: F811
    """Shashank, 2026-12-28: "the text should put mass appeal first always"."""
    texts, cid, fake = menu
    new, out = texts.checked(_menu(directions=[_story("Then", "serious", "0:00", [_text("NO ADVICE FOR YOUNGER ME", "ADVICE", viewer=""),
                                                                                   _text("WOULD YOUNGER YOU BE PROUD?", "PROUD?", change=True)])]), cc.get(cid))
    assert [(x["hook"], x["change"]) for d in new["directions"] for x in d["texts"]] == [("WOULD YOUNGER YOU BE PROUD?", False)]      # its story is no change
    assert "about the guest" in out[0]
    asked = next(t for t in fake.asked if t.startswith("You write the thumbnail texts"))
    assert "the VIEWER is at stake" in asked and "nearly everyone in India knows" in asked and "{" not in asked.split("```json")[0].replace('{"time"', "").replace('{"name"', "")


def test_too_few_good_texts_are_asked_for_once_more(cc, menu, monkeypatch):  # noqa: F811
    texts, cid, _ = menu
    few = _menu(directions=[_story("Dread", "serious", "0:00", [_text("A NEW FEAR", "FEAR")])])
    more = _menu(directions=[_story("Loss", "serious", "0:00", [_text(f"FEAR NUMBER {n}", "FEAR") for n in range(7)])])
    fake = Claude(cc, menus=[few, more])
    monkeypatch.setattr(cc, "_ask", fake)
    texts.write(cid, "less about the war", background=False)
    c = cc.get(cid)
    assert [d["name"] for d in c["texts"]["directions"]] == ["Loss", "Dread", "Hope"]          # the new ones first, the old ones stay
    assert not any(x["best"] for d in c["texts"]["directions"][1:] for x in d["texts"])
    assert "less about the war" in fake.asked[0] and "NOBODY IS SAFE NOW" in fake.asked[0] and len(fake.asked) == 2


def test_your_own_text_goes_on_the_menu_as_typed(cc, menu):  # noqa: F811
    texts, cid, _ = menu
    hope = cc.get(cid)["texts"]["directions"][1]["id"]
    c = texts.add(cid, 'Why "3 Peg" hurts', hope)
    x = c["texts"]["directions"][1]["texts"][0]
    assert x["hook"] == "Why “3 Peg” hurts" and x["accent"] == "“3 Peg”" and x["typed"]
    with pytest.raises(cc.CoverProblem, match="at most 6"):
        texts.add(cid, "one two three four five six seven ten")


def test_mockups_show_real_faces_and_say_which_pictures_come(cc, menu):  # noqa: F811
    texts, cid, _ = menu
    c = cc.get(cid)
    with pytest.raises(cc.CoverProblem, match="at least one"):
        texts.mock_up(cid, [])
    texts.mock_up(cid, _ids(c, "NOBODY IS SAFE NOW", "ONE CALL STOPPED A WAR"), background=False)
    c = cc.get(cid)
    assert c["status"] == "choosing", c["message"]
    a, b = c["mockups"]
    assert (a["hook"], a["mood"], b["hook"], b["mood"]) == ("NOBODY IS SAFE NOW", "serious", "ONE CALL STOPPED A WAR", "inspiring")
    assert a["guest_photo"] and a["host_photo"] and a["guest_photo"] != b["guest_photo"]
    assert Image.open(cc.root() / a["youtube_draft"]).size == (1280, 720) and Image.open(cc.root() / a["draft"]).size == (540, 960)
    # two photos only for the text that tells a change; the other one gets the full picture
    assert (a["template"], b["template"]) == ("full", "prints")
    assert (cc.root() / a["full"]["file"]).is_file() and a["full"]["show"] == "an old radio" and not a["left"]
    assert b["left"]["show"] == "an empty street" and b["arrow"]
    assert not c["options"]


def test_a_picture_nobody_gets_at_one_look_is_replaced(cc, menu):  # noqa: F811
    texts, cid, fake = menu
    ids = _ids(cc.get(cid), "NOBODY IS SAFE NOW", "ONE CALL STOPPED A WAR")
    cc._update(cid, makes="youtube")
    fake.hazy, fake.better = ("an old radio",), {"show": "a family looking up at the sky", "articles": ["Sky"], "search": ["sky"], "who": "", "scene": "", "from": "x"}
    texts.mock_up(cid, ids, background=False)
    a, b = cc.get(cid)["mockups"]
    assert a["full"]["show"] == a["pictures"]["full"] == "a family looking up at the sky" and not a["note"].startswith(texts.UNCLEAR)
    assert b["left"]["show"] == "an empty street"                               # the one that was clear stays
    blind = [t for t in fake.asked if "with your thumb already moving" in t]
    assert len(blind) == 2 and "worried" not in blind[0] and "NOBODY IS SAFE NOW" in blind[0]      # only the words and the picture
    fake.better = {**fake.better, "show": "an old radio on a table"}
    texts.mock_up(cid, ids, background=False)
    assert cc.get(cid)["mockups"][0]["note"].startswith(texts.UNCLEAR)          # said on the page when no picture got clear


def test_mockups_come_only_in_the_format_the_clip_is_for(cc, menu):  # noqa: F811
    """Shashank, 2026-12-28: "it should not mock up shorts covers if i have selected YT Thumbs and vice versa"."""
    texts, cid, _ = menu
    cc.set_makes(cid, "youtube")
    texts.mock_up(cid, _ids(cc.get(cid), "NOBODY IS SAFE NOW"), background=False)
    m = cc.get(cid)["mockups"][0]
    assert m["youtube_draft"] and not m["draft"]
    c = cc.set_makes(cid, "reel", background=False)              # switched afterwards: the other one is drawn, the first goes
    m = c["mockups"][0]
    assert m["draft"] and (cc.root() / m["draft"]).is_file() and not m["youtube_draft"]
    assert c["status"] == "choosing" and "1 mockup is ready" in c["message"] and not cc.busy()
    assert cc.set_makes(cid, "both", background=False)["mockups"][0]["youtube_draft"]


def test_the_pages_format_reaches_clips_not_started_yet(cc, menu):  # noqa: F811
    _, cid, _ = menu
    _clip(cc, "waiting.mp4"), _clip(cc, "set apart.mp4")
    cc.check_inbox()
    a, b = (next(c["id"] for c in cc.load()["clips"] if c["name"] == n) for n in ("waiting", "set apart"))
    cc.set_makes(b, "both")
    cc.set_settings(makes="youtube")
    assert [cc.get(x)["makes"] for x in (a, b, cid)] == ["youtube", "both", "both"]      # one with texts keeps its own


def test_the_chosen_mockups_become_the_finished_covers(cc, menu, monkeypatch):  # noqa: F811
    texts, cid, _ = menu
    texts.mock_up(cid, _ids(cc.get(cid), "NOBODY IS SAFE NOW", "ONE CALL STOPPED A WAR"), background=False)
    a, b = cc.get(cid)["mockups"]
    plan = _plan(cc)
    for o in plan["options"]:
        o["full_picture"] = {"show": "an old radio", "articles": ["Radio"], "search": ["radio"], "who": "", "from": "x"}
    plan["options"] = plan["options"][:2]                       # as many covers as were chosen, and whatever words the plan says
    fake = Claude(cc, [plan])
    monkeypatch.setattr(cc, "_ask", fake)
    texts.finish(cid, [b["id"], a["id"]], background=False)
    c = cc.get(cid)
    assert c["status"] == "ready" and c["message"].startswith("Two covers are ready"), c["message"]
    for o, m in zip(c["options"], (b, a)):
        assert {k: o[k] for k in ("hook", "accent", "host_photo", "guest_photo", "mood", "emotion", "moment")} == {k: m[k] for k in ("hook", "accent", "host_photo", "guest_photo", "mood", "emotion", "moment")}
        assert o["youtube_draft"] and o["draft"] and (o["template"], o["story"]) == (m["template"], m["story"])
    asked = next(t for t in fake.asked if "You plan the covers" in t)
    assert '"ONE CALL STOPPED A WAR"' in asked and "an empty street" in asked and "exactly 2 different covers" in asked
    assert any("meant to make people feel: Hope feeling" in t for t in fake.asked)
    assert c["final"] is None and c["texts"] and c["mockups"]   # the menu is still there for another round
    assert not texts.choosing(c)                                # and the finished covers come first
    texts.mock_up(cid, _ids(c, "NOBODY IS SAFE NOW"), background=False)
    assert texts.choosing(cc.get(cid)) and cc.status()["clips"][0]["choosing"] and cc.get(cid)["options"] == c["options"]
    old = {k: v for k, v in cc.get(cid).items() if k != "choosing"}      # a clip from before it was written down
    assert not texts.choosing(old) and texts.choosing({**old, "options": [{**o, "hook": "ANOTHER"} for o in old["options"]]})

    # new covers without the menu are new: a text from the menu isn't one the editor typed
    fake.plans = [_plan(cc)]
    cc.make(cid, background=False)
    assert [o["hook"] for o in cc.get(cid)["options"]] == ["World War 3?", "Putin's real plan", "Nobody saw this"]


def test_covers_that_are_there_stay_when_a_job_goes_wrong(cc, menu, monkeypatch):  # noqa: F811
    texts, cid, _ = menu
    fake = Claude(cc, [_plan(cc)], menus=[])
    monkeypatch.setattr(cc, "_ask", fake)
    cc.make(cid, background=False)
    before = cc.get(cid)
    texts.write(cid, background=False)                          # nothing answers this time
    c = cc.get(cid)
    assert c["status"] == "ready" and c["options"] == before["options"] and c["texts"] == before["texts"] and "wasn't finished" in c["message"]
    monkeypatch.setattr(cc, "_ask", Claude(cc, menus=[_menu(directions=[_story("New", "serious", "0:00", [_text(f"FEAR NUMBER {n}", "FEAR") for n in range(7)])])]))
    texts.write(cid, background=False)
    assert cc.get(cid)["status"] == "ready" and cc.get(cid)["options"] == before["options"]


def test_no_more_than_the_page_offers(cc, menu):  # noqa: F811
    texts, cid, _ = menu
    with pytest.raises(cc.CoverProblem, match="at most 6"):
        texts.mock_up(cid, [f"t{n}" for n in range(7)])
    with pytest.raises(cc.CoverProblem, match="isn't on the menu"):
        texts.mock_up(cid, ["t-gone"])
    with pytest.raises(cc.CoverProblem, match="at most 3"):
        texts.finish(cid, ["a", "b", "c", "d"])


# ------------------------------------------------------------------ what kept Sharry Mann off clip 7's covers

def test_a_clip_name_that_ends_in_a_space(cc):  # noqa: F811
    """"clip 7 .mp4" gave the folder "Guest of clip 7 ", which Windows can't make: no photo of the guest was saved."""
    _clip(cc, "clip 7 .mp4")
    cc.check_inbox()
    c = cc.load()["clips"][0]
    assert c["name"] == "clip 7"
    st = cc.load()
    st["clips"][0].update(name="clip 7 ", guest="Guest of clip 7 ")     # as it was saved before
    cc.save(st)
    c = cc.get(c["id"])
    assert (c["name"], c["guest"]) == ("clip 7", "Guest of clip 7")


def test_a_clip_whose_words_were_cut_off_is_listened_to_again_once(cc, monkeypatch, tmp_path):  # noqa: F811
    log = tmp_path / "whisper.log"
    monkeypatch.setenv("FAKE_WHISPER_LOG", str(log))
    cut = [{"start": 0.0, "end": 29.9, "text": "तो फाइनल\ufffd"}]
    assert cc.must_listen({"transcript": None}) and cc.must_listen({"transcript": cut})
    assert not cc.must_listen({"transcript": cut, "heard_in_pieces": True})
    assert not cc.must_listen({"transcript": [{"start": 0.0, "end": 9.0, "text": "ठीक है"}]})
    cc.transcribe(_clip(cc), tmp_path)
    asked = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert asked["pieces"] == "12" and asked["prompt"] == ""
