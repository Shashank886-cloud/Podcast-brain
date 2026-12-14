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


# ------------------------------------------------------------------ nothing drawn over the reel overlaps
# Shashank, 2026-12-14, on the HM logo sitting on the name tag: "Avoid such overlaps"

@pytest.mark.parametrize("half", ["top", "bottom"])
@pytest.mark.parametrize("title", [["MANIFESTATION", "NEEDS A PLAN"], ["WHAT EVERY MILLIONAIRE BELIEVES", "ABOUT MONEY AND TIME"],
                                   ["ONE LINE"], []])
@pytest.mark.parametrize("name,role", [("Dean Graziosi", "American entrepreneur"), ("A. P. J. Abdul Kalam", ""),
                                       ("Ritu", "Founder, Some Very Long Company Name Ltd")])
def test_layout_never_overlaps(half, title, name, role):
    boxes = reel_style.layout({"title": title, "guest_name": name, "guest_role": role}, half)
    assert "tag" in boxes
    for k, (x, y, w, h) in boxes.items():
        assert x >= 0 and y >= 0 and x + w <= reel_style.W and y + h <= reel_style.H, k   # on the screen
    keys = list(boxes)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert not reel_style._hits(boxes[a], boxes[b], gap=0), (a, b, boxes)
    y0 = 0 if half == "top" else reel_style.HALF            # the tag stays on the guest's half
    assert y0 <= boxes["tag"][1] and boxes["tag"][1] + boxes["tag"][3] <= y0 + reel_style.HALF


def test_a_name_on_real_footage_stays_clear_of_the_captions():
    assert not reel_style._hits(reel_style.label_box("Tony Robbins"), reel_style.CAPTION_BOX, gap=0)


def _source_with_bars_and_logo(path, logo=True):
    """30 s of changing pictures in a 1920x880 picture with black bars, and a white 'HM' in the top-right corner."""
    srcs = ["testsrc2", "mandelbrot", "cellauto=rule=110", "smptehdbars", "rgbtestsrc", "life=mold=10:ratio=0.3"]
    args = ["ffmpeg", "-v", "error", "-y"]
    for s in srcs:
        args += ["-f", "lavfi", "-t", "5", "-i", f"{s}{':' if '=' in s else '='}s=640x360:r=25"]
    chain = "".join(f"[{i}:v]scale=1920:880,setsar=1,format=yuv420p,trim=duration=5,setpts=PTS-STARTPTS[v{i}];"
                    for i in range(len(srcs)))
    chain += "".join(f"[v{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=1:a=0,pad=1920:1080:0:100:black"
    if logo:
        chain += f",drawtext=fontfile={reel_style.FONTS / 'Inter-ExtraBold.ttf'}:text=HM:fontsize=44:fontcolor=white:x=1800:y=126"
    args += ["-filter_complex", chain + "[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True)


@needs_ffmpeg
def test_black_bars_and_a_burned_in_corner_logo_are_found(tmp_path):
    src = tmp_path / "src.mp4"
    _source_with_bars_and_logo(src)
    crop = reel_style.letterbox(src, 1920, 1080, 30.0)
    assert crop and crop[1] <= 900 and abs(crop[3] - 100) <= 8
    box = reel_style.corner_logo(src, 1920, 1080, 30.0, tmp_path, crop=crop)
    assert box, "the HM was not found"
    x, y, w, h = box
    assert x <= 1803 and x + w >= 1870 and y <= 26 and y + h >= 56     # it covers the HM (box is inside the bars)
    assert w < 300 and h < 200                                         # and only the HM


@needs_ffmpeg
def test_a_clean_source_is_left_alone(tmp_path):
    src = tmp_path / "src.mp4"
    _source_with_bars_and_logo(src, logo=False)
    crop = reel_style.letterbox(src, 1920, 1080, 30.0)
    assert reel_style.corner_logo(src, 1920, 1080, 30.0, tmp_path, crop=crop) is None


# ------------------------------------------------------------------ b-roll (reel_broll.py)

from app import reel_broll  # noqa: E402

COMMONS_VIDEO = {"query": {"pages": [
    {"index": 1, "title": "File:Cassette deck.webm", "videoinfo": [{"url": "https://upload.example/cassette.webm", "duration": 30,
     "descriptionurl": "https://commons.wikimedia.org/wiki/File:Cassette_deck.webm",
     "derivatives": [{"src": "https://upload.example/cassette.720p.webm", "type": "video/webm", "height": 720},
                     {"src": "https://upload.example/cassette.240p.webm", "type": "video/webm", "height": 240}],
     "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "<a href='x'>Jane Doe</a>"}}}]},
    {"index": 2, "title": "File:Not free.webm", "videoinfo": [{"url": "https://upload.example/x.webm", "duration": 30,
     "extmetadata": {"LicenseShortName": {"value": "Fair use"}}}]}]}}


def test_commons_finds_freely_licensed_clips_and_keeps_the_credit():
    got = reel_broll.from_commons("cassette player", "video", fetch=lambda url: COMMONS_VIDEO)
    assert len(got) == 1                                   # the clip that isn't freely licensed is left out
    c = got[0]
    assert c["url"].endswith("720p.webm") and c["credit"] == {"title": "Cassette deck", "author": "Jane Doe",
                                                             "license": "CC BY-SA 4.0",
                                                             "url": "https://commons.wikimedia.org/wiki/File:Cassette_deck.webm"}
    assert reel_broll.from_commons("x", "video", fetch=lambda url: (_ for _ in ()).throw(OSError("offline"))) == []


def test_moments_are_checked_and_real_footage_is_asked_for(client, tmp_path):
    plan = {"broll": [{"from_s": 4, "to_s": 7, "search": "cassette player", "words": "on cassette"},
                      {"from_s": 6, "to_s": 9, "search": "overlaps"},               # overlaps the first: dropped
                      {"from_s": 10, "to_s": 10.5, "search": "too short"},          # too short: dropped
                      {"from_s": 12, "to_s": 20, "real": "Tony Robbins on stage", "label": "TONY ROBBINS"}]}
    ms = reel_broll.moments(plan, 30)
    assert [(m["from_s"], m["to_s"], m["kind"]) for m in ms] == [(4, 7, "stock"), (12, 17, "real")]
    lib = reel_broll.library()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=4", "-pix_fmt", "yuv420p",
                    str(lib / "cassette-player.mp4")], check=True)
    got = reel_broll.prepare(tmp_path, plan, 30, fetch=lambda url: {"query": {"pages": []}})
    assert got[0]["status"] == "found" and got[0]["file"].endswith("cassette-player.mp4")   # the show's own library first
    assert got[1]["status"] == "waiting"
    view = reel_broll.view(tmp_path)
    assert view["moments"][1]["need"] == "Tony Robbins on stage" and view["moments"][0]["thumb"]
    (lib / "cassette-player.mp4").unlink()
