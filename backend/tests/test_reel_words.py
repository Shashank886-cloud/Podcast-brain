"""Big words behind the speaker (app/reel_words.py; Shashank, 2026-12-17: "this is good add it", and before that
"Can we do something so the words are not hidden?")."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from app import captions, reel_style, reel_words

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
needs_model = pytest.mark.skipif(not reel_words.available(), reason="needs OpenCV with the TFLite reader")


def _head(cx=0.3, top=0.12, r=0.16):
    """A speaker as the model would see them: a round head over shoulders that fill the lower part (256x256)."""
    yy, xx = np.mgrid[0:256, 0:256] / 256.0
    head = ((xx - cx) / r) ** 2 + ((yy - top - r * 0.9) / (r * 0.9 * 9 / 16 * 16 / 9)) ** 2 <= 1
    body = (yy > top + r * 1.6) & (np.abs(xx - cx) < 0.4)
    return (head | body).astype(np.float32)


def test_a_word_sits_high_behind_the_head_and_clear_of_the_captions():
    masks = [_head(0.3 + k * 0.002) for k in range(30)]
    spot = reel_words.place("BELIEF", masks)
    box = (spot["x"], spot["y"], spot["w"], spot["h"])
    assert spot["w"] >= reel_style.W * 0.75                                   # big: most of the frame's width
    assert reel_words.TOP <= spot["y"] and spot["y"] + spot["h"] / 2 <= reel_words.WORD_Y + 1   # high
    assert 0 < spot["hidden"] <= reel_words.MAX_HIDDEN                       # the head is in front of part of it
    assert not reel_style._hits(box, reel_style.CAPTION_BOX, gap=0)          # never on the show's captions


def test_in_a_close_up_the_word_moves_up_but_is_never_left_out():
    low = [_head(0.5, top=0.10, r=0.30)] * 10                                # a big head, high in the frame
    spot = reel_words.place("STRUGGLING", low)
    assert spot is not None and spot["y"] < reel_words.WORD_Y - spot["h"] / 2
    assert spot["y"] >= reel_words.TOP
    full = reel_words.place("MONEY", [np.ones((256, 256), np.float32)] * 5)  # nowhere free: still shown,
    assert full is not None and full["y"] >= reel_words.TOP and full["front"]   # in front of the speaker


def test_a_long_word_is_made_smaller_to_fit():
    masks = [_head()] * 10
    short, long = reel_words.place("YES", masks), reel_words.place("TRANSFORMATION", masks)
    assert long["size"] < short["size"] and long["x"] >= 0 and long["x"] + long["w"] <= reel_style.W


def test_words_follow_the_tightened_reel_and_keep_off_the_opener_b_roll_and_end_card():
    summary = {"keep": [[0.0, 5.0], [6.0, 20.0]], "opener_s": 2.4, "content_s": 19.0, "broll_shown": [[8.0, 10.0]]}
    plan = {"big_words": [
        {"word": "hook", "from_s": 1.0, "to_s": 2.0},                  # under the opener
        {"word": "money", "from_s": 3.0, "to_s": 4.0, "gold": True},
        {"word": "picture", "from_s": 9.5, "to_s": 10.5},              # under the b-roll (8-10 on the reel)
        {"word": "belief", "from_s": 13.0, "to_s": 14.2},              # 12-13.2 on the reel: after the 1 s pause
        {"word": "late", "from_s": 19.8, "to_s": 20.0},                # under the end card
        {"word": "", "from_s": 15.0, "to_s": 16.0}, "junk"]}
    got = reel_words.pick(plan, summary)
    assert [w["word"] for w in got] == ["MONEY", "BELIEF"]
    assert got[0]["gold"] is True and got[1]["gold"] is False
    assert abs(got[1]["a"] - 12.0) < 0.01


def test_the_settings_switch_is_kept(client):
    assert client.get("/api/settings").json()["settings"]["reel_style"]["big_words"] is True
    got = client.put("/api/settings", json={"reel_style": {"big_words": False}}).json()["settings"]["reel_style"]
    assert got["big_words"] is False
    assert "BIG WORDS" not in reel_words.instructions()
    client.put("/api/settings", json={"reel_style": {"big_words": True}})
    assert "BIG WORDS" in reel_words.instructions()


@needs_model
def test_the_cut_out_model_finds_a_person_shape():
    img = np.full((256, 256, 3), 200, np.uint8)
    m = reel_words.person(img)
    assert m.shape == (256, 256) and m.max() <= 1 and m.min() >= 0


@needs_ffmpeg
@needs_model
def test_big_words_go_on_before_the_captions(client, tmp_path):
    out, work = tmp_path / "out", tmp_path / "work"
    out.mkdir()
    work.mkdir()
    cut = out / "REL_0001.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x806040:s=640x360:r=25:d=8",
                    "-f", "lavfi", "-i", "sine=f=300:d=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(cut)], check=True)
    (work / "style.json").write_text(json.dumps({"title": ["THE TEST", "TITLE"], "guest_name": "Guest",
                                                 "big_words": [{"word": "money", "from_s": 4.0, "to_s": 5.2, "gold": True}]}),
                                     encoding="utf-8")
    srt = "1\n00:00:00,000 --> 00:00:03,000\none two three\n\n2\n00:00:04,000 --> 00:00:07,500\nfour five six\n"
    done = reel_style.finish(out, work, [cut], srt, work / "log.txt")
    bw = done[0]["style"]["big_words"]
    assert bw["words"] == 1 and bw["placed"][0]["word"] == "MONEY"
    assert reel_style.probe(cut)["w"] == 1080 and reel_style.probe(cut)["h"] == 1920
    assert not list(out.glob("*.words.mp4"))
    # the word is in the picture: gold pixels where it was placed, half a second in
    p = bw["placed"][0]
    t = p["a"] + 0.5
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(cut), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    frame = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3)
    box = frame[p["y"]:p["y"] + p["h"], p["x"]:p["x"] + p["w"]].reshape(-1, 3).astype(int)
    gold = (np.abs(box - [245, 197, 24]).sum(axis=1) < 60).mean()
    assert gold > 0.15
    if captions.available():
        assert done[-1].get("look") == "show"
