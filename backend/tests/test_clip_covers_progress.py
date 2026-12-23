"""How far a clip is and how long is left (app/clip_covers_progress.py). Shashank, 2026-12-23, while a clip was being written
down: "can you check how much longer it would take?", and to a bar on the page: "Yes, add it".

A clock the tests move by hand; same tiny workspace, stand-in transcriber and canned Claude as test_clip_covers.py."""
import json

import pytest

from test_clip_covers import FakeClaude, _clip, _people, _plan, cc  # noqa: F401 - cc is a fixture


@pytest.fixture()
def pr(cc, monkeypatch):
    from app import clip_covers_progress as progress
    progress._jobs.clear()
    t = [1000.0]
    monkeypatch.setattr(progress, "_clock", lambda: t[0])
    monkeypatch.setitem(progress.WORDS, "faster", 3.0)
    progress.wait = lambda s: t.__setitem__(0, t[0] + s)
    return progress


def _pace(cc, pr, **times):
    st = cc.load()
    st["pace"] = {**pr._pace(st), **times}
    cc.save(st)


def _left(cc, pr, cid="a"):
    return pr.of(cid, cc.load())["left"]


# ------------------------------------------------------------------ the time left

def test_the_transcriber_says_how_far_it_is(cc, pr):
    _pace(cc, pr, plan=[60])
    pr.begin("a", ["words", "plan"], length=200)
    assert pr.of("a", cc.load()) == {"share": 0, "left": 660}                 # 3 seconds for each second of clip, then the plan
    pr.step("a", "words")
    pr.wait(10)
    pr.heard("a", 0, 200)
    pr.wait(90)
    pr.heard("a", 30, 200)                                                    # as fast as usual
    assert _left(cc, pr) == 3 * 170 + 60
    pr.wait(30)
    assert _left(cc, pr) == 3 * 170 + 60 - 30                                 # it counts down between two reports
    pr.wait(10)
    pr.heard("a", 150, 200)                                                   # a much faster stretch: measured, not guessed
    assert 60 + 30 < _left(cc, pr) < 60 + 80


def test_the_bar_only_goes_forward(cc, pr):
    pr.begin("a", ["words", "plan"], length=200)
    pr.step("a", "words")
    pr.heard("a", 0, 200)
    shares = []
    for wait, done in ((60, 40), (30, 80), (400, 82), (500, 84), (5, 200)):   # the computer gets busy with something else
        pr.wait(wait)
        pr.heard("a", done, 200)
        shares.append(pr.of("a", cc.load())["share"])
    assert shares == sorted(shares) and 0 < shares[0] < shares[-1] < 1
    pr.wait(100000)
    assert pr.of("a", cc.load())["share"] == 0.99 and _left(cc, pr) > 0       # never finished before it is


def test_the_other_steps_go_by_the_last_clips(cc, pr):
    _pace(cc, pr, stills=[50, 200, 60], look=[40], plan=[30])
    pr.begin("a", ["stills", "look", "plan"])
    pr.step("a", "stills")
    assert _left(cc, pr) == 60 + 40 + 30                                      # the middle one: a single slow clip doesn't count
    pr.wait(25)
    assert _left(cc, pr) == 35 + 40 + 30
    pr.wait(500)
    assert _left(cc, pr) == 6 + 40 + 30                                       # slower than usual: nearly there, never zero
    pr.step("a", "look")
    assert _left(cc, pr) == 40 + 30


def test_each_clip_teaches_it_and_a_failed_step_does_not(cc, pr):
    for k in range(7):
        pr.begin("a", ["words", "stills", "pictures"], "youtube", 100)
        pr.step("a", "words")
        pr.wait(200 + k)
        pr.step("a", "stills")
        pr.wait(40)
        pr.step("a", "pictures")
        pr.wait(80)
        pr.end("a", finished=True)
    pace = cc.load()["pace"]
    assert pace["words"] == [2.02, 2.03, 2.04, 2.05, 2.06] and pace["stills"] == [40] * 5 and pace["pictures-youtube"] == [80] * 5
    pr.begin("a", ["words", "stills"], length=50)
    assert _left(cc, pr) == round(50 * 2.04) + 40                             # a shorter clip takes less
    pr.step("a", "words")
    pr.wait(5)
    pr.end("a")                                                               # it failed, or stopped to ask something
    assert cc.load()["pace"] == pace and pr.of("a", cc.load()) is None
    pr.begin("a", ["pictures"], "both")
    assert _left(cc, pr) == pr.FIRST["pictures"]                              # both formats take longer: their own times


def test_another_computer_starts_with_its_own_times(cc, pr, monkeypatch):
    _pace(cc, pr, stills=[500])
    monkeypatch.setattr(pr.platform, "machine", lambda: "a new Mac")
    pr.begin("a", ["stills"])
    assert _left(cc, pr) == pr.FIRST["stills"]
    pr.step("a", "stills")
    pr.wait(12)
    pr.end("a", finished=True)
    assert cc.load()["pace"]["stills"] == [12]


def test_no_time_is_promised_while_the_speech_model_downloads(cc, pr):
    pr.begin("a", ["words"], length=100)
    pr.step("a", "words")
    pr.hold("a")
    pr.wait(900)
    assert pr.of("a", cc.load()) is None
    pr.heard("a", 0, 100)
    assert _left(cc, pr) == 300
    pr.wait(200)
    pr.end("a", finished=True)
    assert cc.load()["pace"]["words"] == [2.0]                                # the download isn't counted


# ------------------------------------------------------------------ through the bot

def test_the_page_gets_it_at_every_step(cc, pr, monkeypatch):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cc.scan_photos()
    fake = FakeClaude(cc, [])
    fake.plans = [_plan(cc)]
    seen = []

    def look():
        pr.wait(20)
        c = cc.status()["clips"][0]
        seen.append((c["message"], c["progress"]))

    def ask(folder, text):
        look()
        return fake(folder, text)
    monkeypatch.setattr(cc, "_ask", ask)
    real = pr.heard
    monkeypatch.setattr(pr, "heard", lambda *a: (real(*a), look()))
    cid = cc.load()["clips"][0]["id"]
    cc.make(cid, background=False)
    assert cc.get(cid)["status"] == "ready", cc.get(cid)["message"]
    assert [m for m, _ in seen][:3] == ["Writing down what is said in the clip…"] * 3 and any("planning three covers" in m for m, _ in seen)
    shares, left = [p["share"] for _, p in seen], [p["left"] for _, p in seen]
    assert shares == sorted(shares) and 0 < shares[0] < shares[-1] < 1 and left[-1] < left[0] and min(left) > 0
    c = cc.status()["clips"][0]
    assert c["progress"] is None and set(cc.load()["pace"]) >= {"words", "plan", "pictures-both", "draw-both"}
    # new covers of the same clip skip the writing down, so less is left from the start
    fake.plans = [_plan(cc)]
    seen.clear()
    cc.make(cid, background=False)
    assert not any("Writing down" in m for m, _ in seen)


def test_clips_that_wait_or_only_get_a_change_show_no_bar(cc, pr):
    _clip(cc)
    _clip(cc, "two.mp4")
    cc.check_inbox()
    assert [c["progress"] for c in cc.status()["clips"]] == [None, None]
    cid = cc.load()["clips"][0]["id"]
    cc._running.add(cid)
    cc._update(cid, status="working", message="Changing the words…")
    assert cc.status()["clips"][0]["progress"] is None


def test_a_transcriber_that_fails_still_says_why(cc, pr, monkeypatch, tmp_path):
    _people(cc)
    _clip(cc)
    cc.check_inbox()
    cid = cc.load()["clips"][0]["id"]
    monkeypatch.setenv("FAKE_WHISPER_SCENARIO", "offline")
    cc.make(cid, background=False)
    c = cc.get(cid)
    assert c["status"] == "failed" and "couldn't be transcribed" in c["message"] and "Max retries exceeded" in c["message"]
    assert "words" not in cc.load()["pace"] and not pr._jobs
    says = tmp_path / "says.py"
    says.write_text("import json, sys\nprint('not json')\nprint(json.dumps({'stage': 'error', 'message': 'FFmpeg could not read the sound'}))\nsys.exit(1)\n")
    monkeypatch.setenv("PB_TRANSCRIBE_WORKER", str(says))
    cc.make(cid, background=False)
    assert "FFmpeg could not read the sound" in cc.get(cid)["message"]


def test_one_picture_for_each_cover_is_found_faster_than_two(cc, pr):
    """The "Full picture" template: three pictures to find instead of six (58 seconds on the slow Mac)."""
    pr.begin("a", ["pictures"], "youtube-full")
    pr.step("a", "pictures")
    full = _left(cc, pr)
    pr.begin("a", ["pictures"], "youtube")
    pr.step("a", "pictures")
    assert full == 60 and _left(cc, pr) == pr.FIRST["pictures"] == 130
    _pace(cc, pr, **{"pictures-youtube-full": [30]})                          # its own times count as soon as there are some
    pr.begin("a", ["pictures"], "youtube-full")
    pr.step("a", "pictures")
    assert _left(cc, pr) == 30
