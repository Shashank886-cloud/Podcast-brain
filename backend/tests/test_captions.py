"""Every finished reel and compilation gets the show's caption look, added by the console (Shashank, 2026-12-11)."""
import shutil
import subprocess

import pytest

from app import captions
from test_runner import env  # noqa: F401  (fixture)

SRT = ("1\n00:00:00,000 --> 00:00:02,000\nये टॉपिक बहुत इंटरेस्टिंग है\n\n"
       "2\n00:00:02,200 --> 00:00:03,800\nतो चलिए {\\b1}स्टार्ट करते हैं\n")
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def test_subtitles_are_read_and_every_word_gets_its_own_time():
    cues = captions.read_srt(SRT)
    assert [len(c["words"]) for c in cues] == [5, 5] and cues[1]["words"][2] == "स्टार्ट"
    words = captions.timed_words(cues[0])
    assert words[0]["start"] == 0 and words[-1]["end"] == 2.0
    assert all(a["end"] == pytest.approx(b["start"]) for a, b in zip(words, words[1:]))
    # longer words take longer
    assert (words[3]["end"] - words[3]["start"]) > (words[0]["end"] - words[0]["start"])


def test_heard_word_times_are_used_when_they_line_up():
    cue = captions.read_srt(SRT)[1]
    heard = [{"start": 2.3, "end": 2.5, "word": "तो"}, {"start": 2.6, "end": 2.9, "word": "चलिए"},
             {"start": 3.0, "end": 3.3, "word": "स्टार्ट"}, {"start": 3.35, "end": 3.5, "word": "करते"},
             {"start": 3.55, "end": 3.75, "word": "हैं"}]
    got = captions.timed_words(cue, heard)
    assert len(got) == 5 and got[1]["start"] == 2.6 and got[-1]["end"] == 3.8
    # one word short: falls back to sharing the time by length
    assert captions.timed_words(cue, heard[:4])[1]["start"] != 2.6


def test_each_look_builds_its_own_caption_file():
    cues = captions.read_srt(SRT)
    hi = captions.build_ass(cues, 1080, 1920, "highlight")
    assert hi.count("Dialogue:") == 10 and "&H004AD8FF" in hi and "PB Captions" in hi
    pop = captions.build_ass(cues, 1080, 1920, "pop")
    assert "\\fscx118" in pop and pop.count("Dialogue:") == 10
    classic = captions.build_ass(cues, 1920, 1080, "classic")
    assert classic.count("Dialogue:") == 2 and "\\1c" not in classic
    assert ",3," in captions.build_ass(cues, 1080, 1920, "boxed").split("Style: Cap", 1)[1].split("\n")[0]
    # braces in the text can't turn into styling codes
    assert "{\\b1}" not in hi


def test_a_script_that_draws_its_own_captions_is_left_alone():
    assert captions.burns_its_own("ffmpeg -i a -vf \"subtitles=x.srt\" b")
    assert captions.burns_its_own("ffmpeg -i a -vf ass=x.ass b")
    assert not captions.burns_its_own("ffmpeg -i a -af 'sidechaincompress' b  # no subtitles=here")


def test_the_look_is_a_setting_with_plain_names(client):
    d = client.get("/api/settings").json()
    assert d["settings"]["captions"]["look"] == "pop"  # his choice, 2026-12-11
    assert [x["name"] for x in d["caption_looks"]] == ["Word highlight", "Pop", "Classic", "Boxed", "Our reels (two lines)"]
    assert client.put("/api/settings", json={"captions": {"look": "sparkly"}}).status_code == 400
    assert client.put("/api/settings", json={"captions": {"look": "boxed"}}).json()["settings"]["captions"]["look"] == "boxed"
    assert captions.chosen() == "boxed"
    client.put("/api/settings", json={"captions": {"look": "pop"}})


@needs_ffmpeg
def test_production_is_told_to_leave_the_picture_clean():
    if not captions.available():
        pytest.skip("this FFmpeg has no subtitle renderer")
    text = captions.instructions()
    assert captions.MARK in text and "Do NOT burn" in text and "Pop" in text


@needs_ffmpeg
def test_a_sample_picture_of_each_look(client):
    if not captions.available():
        pytest.skip("this FFmpeg has no subtitle renderer")
    r = client.get("/api/captions/sample/pop?shape=reel")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get("/api/captions/sample/nope").status_code == 404


def _frame(video, t):
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-f", "rawvideo",
                           "-pix_fmt", "gray", "-"], capture_output=True).stdout


@needs_ffmpeg
def test_the_cut_comes_out_captioned_with_a_clean_copy_kept(env):
    if not captions.available():
        pytest.skip("this FFmpeg has no subtitle renderer")
    from app.engine import packages, production, runner
    out = packages.production_paths("EP_0002", "PRD_0007")
    reply_dir = runner.runs_dir() / "caprun"
    reply_dir.mkdir(parents=True)
    script = (f"# EXECUTION SCRIPT\nset -e\nffmpeg -v error -y -f lavfi -i color=c=0x335577:s=360x640:d=4:r=25 "
              f"-f lavfi -i sine=duration=4 -shortest -pix_fmt yuv420p '{out['output']}/PRD_0007_reel.mp4'\n")
    (reply_dir / "reply_01.md").write_text(f"Pass 1\n```bash\n{script}```\n```srt\n{SRT}```\n", encoding="utf-8")
    runner._runs["caprun"] = {"run_id": "caprun", "episode_id": "EP_0002", "status": "running", "task_id": "TSK_0098",
                              "step": {"kind": "PRODUCTION", "targets": {"production_task_id": "PRD_0007"}}, "replies": [],
                              "usage": runner._zero_usage(), "log": [], "component": "Production Engine"}
    info = production.stage("caprun")
    assert info["console_captions"]
    production.execute("caprun", background=False)
    r = runner.get("caprun")
    assert r["status"] == "awaiting_viewing", r["message"]
    ev = r["production"]["evidence"]
    assert ev["captions"][0]["look_name"] == "Pop" and ev["captions"][0]["cues"] == 2
    final, clean = out["output"] / "PRD_0007_reel.mp4", out["work"] / "clean" / "PRD_0007_reel.mp4"
    assert clean.exists() and (out["output"] / "PRD_0007_reel.srt").exists()
    shipped = (out["output"] / "PRD_0007_reel.srt").read_text(encoding="utf-8")
    assert "topik" in shipped and not any("\u0900" <= ch <= "\u097f" for ch in shipped)   # Roman script, never Devanagari
    assert _frame(final, 1.3) != _frame(clean, 1.3)  # words drawn while someone speaks
    assert ev["outputs"][0]["decode_check"].startswith("clean")
    assert (out["work"] / "captioned_PRD_0007_reel.png").exists()  # Claude's quality check sees the captions
    assert "Captions added by the console" in production.evidence_text(r, "Watched it.")
    # another look, no new cut
    done = captions.restyle(out["output"], out["work"], "boxed")
    assert done and done[0]["look"] == "boxed"


def test_hinglish_captions_are_in_roman_script():
    from app import romanize
    assert romanize.transliterate("और हर साल की तरह") == "aur har saal ki tarah"
    assert romanize.transliterate("मैंने नहीं समझना") == "maine nahin samajhna"
    out = romanize.srt(SRT)
    assert not romanize.has_devanagari(out)
    assert "00:00:02,200 --> 00:00:03,800" in out and out.startswith("1\n")
    assert romanize.srt("1\n00:00:00,000 --> 00:00:01,000\nAll English\n") .endswith("All English\n")


def test_claude_spelling_is_used_and_saved(monkeypatch, tmp_path):
    from app import romanize
    monkeypatch.setattr(romanize, "_ask", lambda lines: ["ye topic bahut interesting hai" if "टॉपिक" in x else "to chaliye start karte hain"
                                                         for x in lines])
    cache = tmp_path / "c.json"
    out = romanize.srt(SRT, cache)
    assert "ye topic bahut interesting hai" in out and "to chaliye start karte hain" in out
    monkeypatch.setattr(romanize, "_ask", lambda lines: None)
    assert romanize.srt(SRT, cache) == out          # saved: no second call


@needs_ffmpeg
def test_wide_videos_get_no_captions(tmp_path):
    v = tmp_path / "wide.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x180:d=1:r=10", "-pix_fmt", "yuv420p", str(v)], check=True)
    done = captions.finish(tmp_path, tmp_path / "work", [v], SRT)
    assert "wide YouTube video" in done[0]["skipped"]
    assert not v.with_suffix(".srt").exists()
    from app.engine import settings
    assert settings.load()["compilation_format"]["subtitle_style"].startswith("none")


@needs_ffmpeg
def test_vertical_reels_get_roman_captions(tmp_path):
    if not captions.available():
        pytest.skip("this FFmpeg has no subtitle renderer")
    v = tmp_path / "reel.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=180x320:d=4:r=10", "-pix_fmt", "yuv420p", str(v)], check=True)
    done = captions.finish(tmp_path, tmp_path / "work", [v], SRT)
    assert done[0]["cues"] == 2
    shipped = v.with_suffix(".srt").read_text(encoding="utf-8")
    assert "topik" in shipped and not any("\u0900" <= ch <= "\u097f" for ch in shipped)
    ass = (tmp_path / "work" / "captions.ass").read_text(encoding="utf-8")
    assert not any("\u0900" <= ch <= "\u097f" for ch in ass)


def _heard(text, start, step=0.3):
    out, t = [], start
    for w in text.split():
        out.append({"start": round(t, 2), "end": round(t + step - 0.05, 2), "word": w})
        t += step
    return out


def test_a_subtitle_file_seconds_off_is_moved_onto_the_heard_words():
    # 2026-12-17 Dean reel: the script's subtitles ran 5-8 s early, so "buying wrecked cars" sat over the firewood shot
    srt = ("1\n00:00:53,700 --> 00:00:56,700\nit was actually cutting down trees and selling firewood\n\n"
           "2\n00:00:56,800 --> 00:00:59,000\nat 18 I started buying cars\n\n"
           "3\n00:00:59,000 --> 00:01:00,000\nhmm\n\n"
           "4\n00:01:00,100 --> 00:01:02,000\nthat were wrecked and fixing them\n")
    heard = (_heard("it was actually cutting down trees and selling firewood", 59.1)
             + _heard("At 18, I started buying cars", 63.3) + _heard("that were wrecked and fixing them", 66.0))
    cues = captions.realign(captions.read_srt(srt), heard)
    assert abs(cues[0]["start"] - 59.1) < 0.01 and abs(cues[1]["start"] - 63.3) < 0.01 and abs(cues[3]["start"] - 66.0) < 0.01
    assert cues[1]["end"] <= cues[2]["start"] <= cues[3]["start"]          # the unheard "hmm" moves with its neighbours, in order
    assert all(c["end"] > c["start"] for c in cues)


def test_nothing_heard_or_nothing_matching_leaves_the_subtitles_alone():
    cues = captions.read_srt("1\n00:00:01,000 --> 00:00:02,000\nnamaste dosto\n")
    assert captions.realign(cues, None) == cues
    assert captions.realign(cues, [{"start": 5, "end": 5.4, "word": "नमस्ते"}]) == cues
