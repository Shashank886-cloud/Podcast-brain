"""The thumbnails worked on before (app/clip_covers_earlier.py). Shashank, 2026-12-24: "There should be a section where the thumbnails
I have worked on previously can be loaded back into the dock in order to make changes if required and I should be able to name them".

Same tiny workspace and canned Claude as test_clip_covers.py; nothing goes online."""
import json

import pytest
from PIL import Image

from test_clip_covers import FakeClaude, _clip, _plan, cc, prepared, ready  # noqa: F401 - cc and ready are fixtures
from test_clip_covers_youtube import Says, _changed, _online, _pic, pictured  # noqa: F401 - pictured is a fixture


@pytest.fixture()
def old(cc, monkeypatch):
    from app import clip_covers_earlier
    for k in cc.K4_SCALE:
        monkeypatch.setitem(cc.K4_SCALE, k, 0.25)          # small and quick: the size has its own test
    return clip_covers_earlier


def _open(cc, rel):
    return Image.open(cc.root() / rel)


def _names(old):
    return [k["name"] for k in old.listed()]


# ------------------------------------------------------------------ what is kept

def test_every_thumbnail_you_download_is_kept(cc, old, pictured):
    assert old.listed() == []
    c = cc.pick(pictured, 1)
    o = c["options"][0]
    (k,) = old.listed()
    assert (k["name"], k["named"], k["clip"], k["guest"], k["template"], k["downloaded"]) == \
        (o["hook"], False, "Dean on money fears", "Dean Graziosi", "Two photos", True)
    assert _changed(_open(cc, k["picture"]), _open(cc, o["youtube_draft"])) is None and k["reel"] is None
    assert k["on_page"] == {"cid": pictured, "n": 1}
    cc.save_covers(pictured, [1])
    assert len(old.listed()) == 1                                             # the same one again: still there once
    # another version is another one, the newest first, and the one before stays as it was
    cc.set_words(pictured, 1, "A new headline", "headline")
    assert _names(old) == [o["hook"]] and old.listed()[0]["on_page"] is None  # only what you download, not every step
    cc.pick(pictured, 1)
    assert _names(old) == ["A new headline", o["hook"]]
    assert _changed(_open(cc, old.listed()[1]["picture"]), _open(cc, k["picture"])) is None


def test_a_clip_taken_off_the_page_leaves_its_thumbnails_behind(cc, old, pictured):
    cc.pick(pictured, 2)
    hooks = [o["hook"] for o in cc.get(pictured)["options"]]
    cc.remove(pictured)
    assert cc.load()["clips"] == []
    kept = old.listed()
    assert sorted(k["name"] for k in kept) == sorted(hooks) and [k["downloaded"] for k in kept if k["name"] == hooks[1]] == [True]
    assert all(k["on_page"] is None and _open(cc, k["picture"]).size == (1280, 720) for k in kept)


def test_one_that_was_downloaded_before_there_was_a_list_counts_as_downloaded(cc, old, pictured):
    cc.pick(pictured, 2)
    (cc.root() / "earlier.json").unlink()
    cc.remove(pictured)
    assert [k["downloaded"] for k in old.listed()] == [False, True, False]                   # in the clip's own order


def test_new_covers_do_not_lose_the_ones_they_replace(cc, old, pictured, monkeypatch, tmp_path):
    before = cc.get(pictured)["options"]
    files = {o[s]["file"] for o in before for s in ("left", "right")}
    p = _plan(cc, ("A different idea", "Second new one", "Third new one"))
    for i, o in enumerate(p["options"]):
        o["left_picture"]["search"], o["right_picture"]["search"] = f"new left {i}", f"new right {i}"
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [p]))
    cc.make(pictured, background=False)
    assert [o["hook"] for o in cc.get(pictured)["options"]] == ["A different idea", "Second new one", "Third new one"]
    assert sorted(_names(old)) == sorted(o["hook"] for o in before)
    assert all((cc.root() / f).is_file() for f in files)                      # their pictures are still needed
    # once they are off the list, the next new covers clear those pictures away
    for k in old.listed():
        old.forget(k["id"])
    monkeypatch.setattr(cc, "_ask", FakeClaude(cc, [json.loads(json.dumps(p))]))
    cc.make(pictured, background=False)
    assert not any((cc.root() / f).is_file() for f in files)


def test_a_clip_without_covers_leaves_nothing(cc, old):
    _clip(cc)
    cid = cc.check_inbox()["clips"][0]["id"]
    cc.remove(cid)
    assert old.listed() == [] and cc.load()["clips"] == []


# ------------------------------------------------------------------ loading one back

def test_a_thumbnail_comes_back_exactly_as_it_was(cc, old, pictured, monkeypatch):
    from app import clip_covers_templates as templates
    was = cc.get(pictured)["options"][1]
    cc.remove(pictured)
    k = next(k for k in old.listed() if k["name"] == was["hook"])
    got = old.load_back(k["id"])
    st = cc.load()
    c = st["clips"][0]
    assert got == {"cid": c["id"], "n": 2} and len(c["options"]) == 1 and c["loaded"] == k["id"] and c["status"] == "ready"
    o = c["options"][0]
    assert {f: o[f] for f in was if f not in ("draft", "youtube_draft", "saved")} == {f: was[f] for f in was if f not in ("draft", "youtube_draft", "saved")}
    assert _changed(_open(cc, o["youtube_draft"]), _open(cc, k["picture"])) is None
    assert c["guest"] == "Dean Graziosi" and c["transcript"] and c["plan"]["mood"] == "serious"
    x = cc.status()["clips"][0]
    assert x["options"][0]["left_found"] == 2 and x["next_template"] == "prints"               # the other pictures found are there too
    assert old.listed()[[q["id"] for q in old.listed()].index(k["id"])]["on_page"] == got
    # and everything can be changed, while the one that was kept stays as it was
    cc.set_words(c["id"], 2, "Changed after all", "Changed")
    cc.swap_photo(c["id"], 2, "guest")
    from app import clip_covers_story as story
    story.swap(c["id"], 2, "left")
    monkeypatch.setattr(cc, "_ask", lambda folder, text: json.dumps({"from": ""}))             # nobody says those words in the clip
    templates.change(c["id"], 2, "quote", background=False)
    assert cc.get(c["id"])["options"][0]["hook"] == "Changed after all"
    again = next(q for q in old.listed() if q["id"] == k["id"])
    assert again["name"] == was["hook"] and _changed(_open(cc, again["picture"]), _open(cc, k["picture"])) is None and again["on_page"] is None
    # what was changed is kept as another one, downloaded or put away
    n = len(old.listed())
    cc.remove(c["id"])
    assert len(old.listed()) == n + 1 and _names(old)[0] == "Changed after all" and old.listed()[0]["template"] == "One quote"


def test_claude_can_change_a_loaded_thumbnail(cc, old, pictured, monkeypatch):
    k = cc.pick(pictured, 3) and old.listed()[0]
    cc.set_words(pictured, 3, "Something else now", "else")
    got = old.load_back(k["id"])
    ask = Says(cc, {"changes": [{"n": 3, "what": "words", "hook": "Written by Claude", "accent": "Claude"}], "new_covers": False, "cannot": []})
    monkeypatch.setattr(cc, "_ask", ask)
    c = cc.ask_for_changes(got["cid"], "write something else", background=False)
    assert c["status"] == "ready" and [(o["n"], o["hook"]) for o in c["options"]] == [(3, "Written by Claude")], c["message"]
    assert [o["hook"] for o in cc.get(pictured)["options"]][2] == "Something else now"                    # the clip's own card isn't touched


def test_what_is_on_the_page_already_is_not_added_again(cc, old, pictured):
    cc.pick(pictured, 1)
    k = old.listed()[0]
    assert old.load_back(k["id"]) == {"cid": pictured, "n": 1} and len(cc.load()["clips"]) == 1            # it is in its clip's card
    cc.set_words(pictured, 1, "Moved on since", "since")
    got = old.load_back(k["id"])
    assert got["cid"] != pictured and old.load_back(k["id"]) == got and len(cc.load()["clips"]) == 2
    cc.remove(got["cid"])                                                                                # put away as it was: nothing new to keep
    assert _names(old) == [k["name"]]


def test_a_reel_cover_comes_back_with_its_pictures(cc, old, ready):
    was = cc.set_layout(ready, 1, "scene")["options"][0]
    cc.remove(ready)
    k = next(k for k in old.listed() if k["name"] == was["hook"])
    w, h = _open(cc, k["reel"]).size
    assert h > w and _open(cc, k["picture"]).size == (1280, 720)                              # the clip was for both
    got = old.load_back(k["id"])
    o = cc.get(got["cid"])["options"][0]
    assert _changed(_open(cc, o["draft"]), _open(cc, k["reel"])) is None and o["famous"] == [0] and o["layout"] == "scene"
    assert cc.swap_backdrop(got["cid"], 1, "famous-0")["options"][0]["famous"] == [None]


def test_a_photo_or_picture_that_is_gone_does_not_stop_it(cc, old, pictured):
    c = cc.pick(pictured, 1)
    o = c["options"][0]
    cc.remove(pictured)
    (cc.root() / cc.load()["photos"][o["guest_photo"]]["file"]).unlink()
    cc.scan_photos()
    (cc.root() / o["left"]["file"]).unlink()
    k = next(k for k in old.listed() if k["name"] == o["hook"])
    got = old.load_back(k["id"])
    c = cc.get(got["cid"])
    now = c["options"][0]
    assert now["guest_photo"] in cc.load()["photos"] and now["left"]["file"] != o["left"]["file"] and (cc.root() / now["left"]["file"]).is_file()
    assert "Dean Graziosi's photo" in c["message"] and "left picture" in c["message"] and "isn't on this computer any more" in c["message"]


def test_a_loaded_thumbnail_can_become_a_reel_cover_too(cc, old, pictured, monkeypatch):
    """Its number is the one it had, so it gets the pictures that were found for that number."""
    from app import reel_broll
    cc.remove(pictured)
    k = next(k for k in old.listed() if k["name"] == "Putin's real plan")
    got = old.load_back(k["id"])
    with cc._lock:
        st = cc.load()
        st["clips"][0]["options"][0].update(left=None, right=None, full=None)
        cc.save(st)
    found = cc.get(got["cid"])["backdrop"]["support"][1]["left"][0]["file"]
    monkeypatch.setattr(reel_broll, "from_commons", lambda *a, **k: [])                       # no picture for behind the people
    c = cc.set_makes(got["cid"], "both", background=False)
    o = c["options"][0]
    assert c["status"] == "ready" and o["n"] == 2 and o["draft"] and o["left"]["file"] == found, c["message"]


# ------------------------------------------------------------------ names

def test_a_thumbnail_can_be_named(cc, old, pictured):
    cc.pick(pictured, 1)
    k = old.listed()[0]
    old.rename(k["id"], "  Dean, first   version ")
    assert _names(old) == ["Dean, first version"] and old.listed()[0]["named"] and old.listed()[0]["hook"] == k["hook"]
    assert cc.get(pictured)["options"][0]["name"] == "Dean, first version"                 # it is the one on the page as well
    # the name stays with it when it is loaded back, and with the versions made from it
    cc.remove(pictured)
    got = old.load_back(k["id"])
    assert cc.get(got["cid"])["options"][0]["name"] == "Dean, first version"
    cc.set_words(got["cid"], 1, "Now with this", "this")
    cc.pick(got["cid"], 1)
    assert _names(old)[0] == "Dean, first version" and old.listed()[0]["hook"] == "Now with this"
    # named on the page: the kept one with the same look gets it too, the older version keeps its own
    old.rename_cover(got["cid"], 1, "Dean, final")
    assert _names(old)[0] == "Dean, final" and [x["name"] for x in old.listed() if x["id"] == k["id"]] == ["Dean, first version"]
    # without a name it goes by its headline
    old.rename(old.listed()[0]["id"], " ")
    assert _names(old)[0] == "Now with this" and "name" not in cc.get(got["cid"])["options"][0]
    with pytest.raises(cc.CoverProblem, match="60"):
        old.rename(k["id"], "x" * 61)
    # a name changes nothing on the picture and doesn't make it another version
    cc.pick(got["cid"], 1)
    n = len(old.listed())
    old.rename_cover(got["cid"], 1, "Again")
    cc.pick(got["cid"], 1)
    assert len(old.listed()) == n


# ------------------------------------------------------------------ taking one off the list

def test_one_can_be_taken_off_the_list(cc, old, pictured):
    c = cc.save_covers(pictured, [1, 2])
    saved = [cc.root() / o["saved"]["files"]["youtube"] for o in c["options"][:2]]
    a, b = old.listed()
    old.forget(a["id"])
    assert [k["id"] for k in old.listed()] == [b["id"]] and not (cc.root() / a["picture"]).exists() and (cc.root() / b["picture"]).exists()
    assert all(f.is_file() for f in saved) and len(cc.get(pictured)["options"]) == 3       # the files and the page stay as they are
    with pytest.raises(cc.CoverProblem, match="isn't in the list"):
        old.load_back(a["id"])


# ------------------------------------------------------------------ what it must not break

def test_a_clips_number_is_never_used_again(cc, old, pictured):
    """The kept thumbnails' pictures are in their clip's folder, so a new clip needs a folder of its own."""
    cc.remove(pictured)
    _clip(cc, "Another clip.mp4")
    fresh = [c for c in cc.check_inbox()["clips"] if c["name"] == "Another clip"]
    assert fresh and fresh[0]["id"] != pictured and fresh[0]["number"] > 1
    got = old.load_back(old.listed()[0]["id"])
    assert got["cid"] not in (pictured, fresh[0]["id"])


def test_the_credits_of_all_of_a_clips_files_stay_together(cc, old, pictured):
    cc.pick(pictured, 1)
    cc.pick(pictured, 2)
    first, second = (o["hook"] for o in cc.get(pictured)["options"][:2])
    cc.remove(pictured)
    got = old.load_back(next(k["id"] for k in old.listed() if k["name"] == second))
    cc.set_words(got["cid"], 2, "Fresh words here", "Fresh")
    cc.pick(got["cid"], 2)
    text = next(cc.final_dir().glob("*credits.txt")).read_text()
    assert all(f'"{h}"' in text for h in (first, second, "Fresh words here")), text


def test_the_guests_name_typed_later_goes_on_them_too(cc, old, pictured):
    cc.pick(pictured, 1)
    cc.set_words(pictured, 1, "Something new", "new")
    got = old.load_back(next(k["id"] for k in old.listed()))
    cc.set_guest(pictured, "Vladimir Putin")
    st = cc.load()
    putin = {k for k, v in st["photos"].items() if v["person"] == "Vladimir Putin"}
    assert {c["guest"] for c in st["clips"]} == {"Vladimir Putin"}                          # both cards are of the same clip
    assert all(o["guest_photo"] in putin for c in st["clips"] for o in c["options"])
    cc.remove(got["cid"])
    for k in old.listed():
        assert k["guest"] == "Vladimir Putin"
        c = cc.get(old.load_back(k["id"])["cid"])
        assert c["guest"] == "Vladimir Putin" and c["options"][0]["guest_photo"] in putin


def test_the_look_and_the_fonts_are_shown_on_a_clip_not_on_a_loaded_thumbnail(cc, old, pictured, monkeypatch):
    """Drawing them takes a while on a small Mac, so loading a thumbnail back doesn't start it again with other photos."""
    cc.pick(pictured, 1)
    cc.set_words(pictured, 1, "Something new", "new")
    got = old.load_back(old.listed()[0]["id"])
    drawn, real = [], cc.render
    monkeypatch.setattr(cc, "render", lambda c, o, *a, **k: drawn.append(c["id"]) or real(c, o, *a, **k))
    cc.style_samples(), cc.font_samples()
    assert set(drawn) == {pictured}
    drawn.clear()
    cc.remove(pictured)
    cc.style_samples()
    assert set(drawn) == {got["cid"]}                                                       # better than none


def test_the_page_knows_when_the_list_changed(cc, old, pictured):
    a = cc.status()["earlier"]
    cc.pick(pictured, 1)
    b = cc.status()["earlier"]
    old.rename(old.listed()[0]["id"], "Mine")
    assert len({a, b, cc.status()["earlier"]}) == 3


def test_a_clip_that_is_being_worked_on_stays(cc, old, pictured):
    cc._running.add(pictured)
    cc._update(pictured, status="working")
    with pytest.raises(cc.CoverProblem, match="Wait for it to finish"):
        cc.remove(pictured)
    assert old.listed() == []


def test_the_pages_buttons(cc, old, pictured):
    from fastapi.testclient import TestClient
    from app.main import app
    web = TestClient(app)
    assert web.get("/api/clip-covers/earlier").json() == {"kept": []}
    web.post(f"/api/clip-covers/{pictured}/1/pick")
    k = web.get("/api/clip-covers/earlier").json()["kept"][0]
    assert web.post(f"/api/clip-covers/earlier/{k['id']}/name", json={"name": "Best one"}).json()["kept"][0]["name"] == "Best one"
    assert web.post(f"/api/clip-covers/{pictured}/1/name", json={"name": "Better one"}).status_code == 200
    assert web.get("/api/clip-covers/earlier").json()["kept"][0]["name"] == "Better one"
    web.post(f"/api/clip-covers/{pictured}/remove")
    got = web.post(f"/api/clip-covers/earlier/{k['id']}/load").json()
    assert got["n"] == 1 and web.get("/api/clip-covers").json()["clips"][0]["id"] == got["cid"]
    assert web.get("/api/clip-covers/file", params={"path": k["picture"], "small": True}).status_code == 200
    assert web.post(f"/api/clip-covers/earlier/{k['id']}/remove").status_code == 200
    r = web.post(f"/api/clip-covers/earlier/{k['id']}/load")
    assert r.status_code == 400 and "isn't in the list" in r.json()["detail"]
