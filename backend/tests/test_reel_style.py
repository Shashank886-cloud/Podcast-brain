"""The show's reel editing style, made by the console from a 16:9 cut (Shashank, 2026-12-14: "this is how we edit our reels")."""
import json
import shutil
import subprocess

import pytest

from app import captions, reel_style
from app.engine import packages

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def test_long_pauses_are_tightened_and_silence_at_the_ends_goes():
    keep = reel_style.keep_spans(10.0, [(0.0, 0.6), (3.0, 4.0), (6.0, 6.2), (9.5, 10.0)])
    assert keep[0][0] == pytest.approx(0.55)          # leading silence goes, a breath is left
    assert keep[0][1] == pytest.approx(3.06) and keep[1][0] == pytest.approx(3.94)  # 1 s pause -> 0.12 s of air
    assert keep[-1][1] == pytest.approx(9.58)         # trailing silence goes
    # a pause under the limit isn't touched (6.0-6.2 is inside one kept span)
    assert any(a < 6.0 and b > 6.2 for a, b in keep)


def test_subtitles_follow_the_tightened_reel_and_skip_the_opener():
    srt = ("1\n00:00:00,500 --> 00:00:02,000\nwhat is your framework\n\n"
           "2\n00:00:04,000 --> 00:00:06,000\nflip it over and deconstruct it\n")
    keep = [(0.5, 3.0), (3.9, 7.0)]
    out = captions.read_srt(reel_style.retime_srt(srt, keep, skip_until=0.0))
    assert out[0]["start"] == pytest.approx(0.0) and out[1]["start"] == pytest.approx(2.6)
    out = captions.read_srt(reel_style.retime_srt(srt, keep, skip_until=2.4))
    assert len(out) == 1 and out[0]["words"][0] == "flip"   # the opener's title says it, no captions under it


def test_long_shots_get_push_ins_and_slivers_keep_the_framing():
    a = reel_style.Shot(0, 10, cx=0.4, s=0.3)
    b = reel_style.Shot(10, 12, cx=0.6, s=0.3)
    parts = reel_style.plan_parts([(0, 5), (5.5, 11.8), (11.9, 12)], [a, b])
    assert [p.shot for p in parts][-1] is b
    zooms = [p.zoom for p in parts if p.shot is a]
    assert reel_style.PUNCH in zooms and 1.0 in zooms     # in and back out on the same camera
    assert all(p.dur <= reel_style.SHOT_MAX_S for p in parts)
    sliver = parts[-1]
    assert sliver.dur < 0.4 and sliver.zoom == parts[-2].zoom


def test_a_reel_is_told_to_make_a_plain_16_9_cut_when_the_style_is_on(client, tmp_path):
    text = packages._finish_instructions("REEL", tmp_path)
    assert "THE SHOW'S EDITING STYLE IS ADDED BY THE CONSOLE" in text and "style.json" in text
    assert "BACKGROUND MUSIC" not in text      # the console mixes the music itself
    assert "EDITING STYLE" not in packages._finish_instructions("COMPILATION", tmp_path)
    assert "16:9 cut" in packages._operator_config("REEL")


def test_style_settings_are_checked(client):
    s = client.get("/api/settings").json()["settings"]["reel_style"]
    assert s["on"] is True and s["handle"] == "@himeeshmadaan"
    assert client.put("/api/settings", json={"reel_style": {"accent": "yellow"}}).status_code == 400
    got = client.put("/api/settings", json={"reel_style": {"accent": "#e63946", "logo_text": "HM"}}).json()["settings"]["reel_style"]
    assert got["accent"] == "#E63946"
    client.put("/api/settings", json={"reel_style": {"accent": "#F5C518"}})


@needs_ffmpeg
def test_a_16_9_cut_becomes_a_finished_vertical_reel(client, tmp_path):
    out, work = tmp_path / "out", tmp_path / "work"
    out.mkdir()
    work.mkdir()
    cut = out / "REL_0001.mp4"
    # 8 s of picture; a tone with a 1.2 s pause in the middle
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=8",
                    "-f", "lavfi", "-i", "sine=f=300:d=8", "-af", "volume='if(between(t,3.5,4.7),0,1)':eval=frame",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cut)], check=True)
    (work / "style.json").write_text(json.dumps({"title": ["THE TEST", "TITLE"], "guest_name": "Guest"}), encoding="utf-8")
    srt = "1\n00:00:00,000 --> 00:00:03,000\none two three\n\n2\n00:00:05,000 --> 00:00:07,500\nfour five six\n"
    done = reel_style.finish(out, work, [cut], srt, work / "log.txt")
    st = done[0]["style"]
    assert st["pauses_tightened_s"] > 0.8 and st["opener"] is True
    assert reel_style.probe(cut)["w"] == 1080 and reel_style.probe(cut)["h"] == 1920
    assert (work / "style_source.mp4").exists()                    # the 16:9 cut is kept
    cues = captions.read_srt(cut.with_suffix(".srt").read_text())
    assert cues[-1]["start"] < 5.0                                 # timed to the tightened reel
    if captions.available():
        assert done[-1].get("look") == "show"
