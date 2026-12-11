"""Compilations across episodes (app/crossep.py): segment IDs become exact times from the dossier, plans are checked
before anything is cut, a compilation always uses two or more episodes and opens on the host, and single-episode
compilations are off for good."""
import json
import subprocess

import pytest

EP = "EP_0001"


@pytest.fixture()
def cx(client, tmp_path, monkeypatch):
    from app import crossep
    d = tmp_path / "Cross-episode Compilations"
    d.mkdir()
    monkeypatch.setattr(crossep, "root", lambda: d)
    return crossep


def _lines(crossep, ep=EP):
    from app import store
    rows, _ = crossep._speech_lines(ep, store.load_eid(ep))
    return rows


def _first(rows, who, n=1):
    out = [r for r in rows if r["speech"] and r["speaker"] == who]
    return out[0], out[n - 1]


def test_transcript_lines_carry_ids_times_and_names(cx):
    from app import store
    text = cx.transcript_file(EP, store.load_eid(EP))
    assert "Himeesh" in text
    assert "[SEG_" in text and " | " in text
    assert "EP_0001: Himeesh talks with" in text.splitlines()[0]


def test_segment_ids_become_exact_times(cx):
    rows = _lines(cx)
    a, b = rows[0], rows[1]
    r = cx.resolve({"episode_id": EP, "from": a["id"], "to": b["id"]}, {})
    assert r["start_ms"] == a["start_ms"] and r["end_ms"] == b["end_ms"]
    assert r["lines"] and all("text" in x for x in r["lines"])
    with pytest.raises(cx.CrossProblem):
        cx.resolve({"episode_id": EP, "from": "SEG_9999", "to": a["id"]}, {})
    with pytest.raises(cx.CrossProblem):
        cx.resolve({"episode_id": "EP_9999", "from": a["id"], "to": a["id"]}, {})


def test_plan_needs_two_episodes_and_opens_on_the_host(cx):
    rows = _lines(cx)
    host, _ = _first(rows, "Himeesh")
    guest = next(r for r in rows if r["speech"] and r["speaker"] and r["speaker"] != "Himeesh")
    plan, problems = cx.check_plan({"title": "T", "card": "C",
                                    "opening": {"episode_id": EP, "from": guest["id"], "to": guest["id"]},
                                    "parts": [{"episode_id": EP, "from": guest["id"], "to": guest["id"], "chapter": "x"}]})
    assert any("must be Himeesh asking" in p for p in problems)
    assert any("two or more episodes" in p for p in problems)
    plan, problems = cx.check_plan({"title": "T", "opening": {"episode_id": EP, "from": host["id"], "to": host["id"]}, "parts": []})
    assert any("no parts" in p for p in problems)


def test_length_rules(cx):
    plan = {"opening": {"start_ms": 0, "end_ms": 30_000}, "parts": [{"start_ms": 0, "end_ms": 500_000}]}
    assert cx.length_s(plan) == 530
    # the shortest and longest checks come from the plan's real times
    assert cx.MIN_S == 600 and cx.MAX_S == 720 and cx.TITLE_CARD_S == 4.0


def test_chapters_and_overlays(cx):
    rows = _lines(cx)
    host, _ = _first(rows, "Himeesh")
    guest = [r for r in rows if r["speech"] and r["speaker"] and r["speaker"] != "Himeesh"]
    plan = {"title": "One idea", "card": "One idea, two guests",
            "opening": cx.resolve({"episode_id": EP, "from": host["id"], "to": host["id"]}, {}),
            "parts": [dict(cx.resolve({"episode_id": EP, "from": guest[0]["id"], "to": guest[2]["id"]}, {}), chapter="First thought")]}
    ch = cx.chapters(plan)
    assert ch[0] == {"at_s": 0, "text": "The question"}
    assert ch[1]["text"].endswith(": First thought") and ch[1]["at_s"] == round((plan["opening"]["end_ms"] - plan["opening"]["start_ms"]) / 1000)
    assert cx.youtube_text(plan).startswith("0:00 The question")
    assert not hasattr(cx, "subtitles")          # wide YouTube videos carry no captions (his rule, 2026-12-11)
    styles, events = cx.overlays(plan)
    assert any(s.startswith("Style: Card") for s in styles)
    card = next(e for e in events if ",Card," in e)
    assert "0:00:04.00" in card and "One idea, two guests" in card          # the title card goes after 4 seconds
    assert any(",Name," in e and "Himeesh" in e for e in events)


def test_find_ideas_needs_two_episodes(cx, monkeypatch):
    monkeypatch.setattr(cx, "episodes", lambda: [{"episode_id": EP, "can_find": True}])
    with pytest.raises(cx.CrossProblem, match="two or more episodes"):
        cx.find_ideas(background=False)


def test_ideas_from_one_episode_are_left_out(cx, monkeypatch):
    rows = _lines(cx)
    host, _ = _first(rows, "Himeesh")
    guest = next(r for r in rows if r["speech"] and r["speaker"] and r["speaker"] != "Himeesh")
    monkeypatch.setattr(cx, "episodes", lambda: [{"episode_id": EP, "can_find": True}, {"episode_id": EP, "can_find": True}])
    reply = {"note": "n", "suggestions": [
        {"title": "Only one guest", "question": "q", "why": "w", "minutes": 11,
         "opening": {"episode_id": EP, "from": host["id"], "to": host["id"]},
         "moments": [{"episode_id": EP, "from": guest["id"], "to": guest["id"], "says": "s"}]},
        {"title": "Made-up IDs", "opening": {"episode_id": EP, "from": "SEG_9999", "to": "SEG_9999"}, "moments": []}]}
    asked = []
    monkeypatch.setattr(cx, "ask", lambda folder, text: asked.append(text) or "Here.\n```json\n" + json.dumps(reply) + "\n```")
    scan = cx.find_ideas(background=False)
    done = cx._get("scans", scan["id"])
    assert done["status"] == "done" and done["suggestions"] == []
    assert "No idea is shared" in done["message"]
    assert "DIFFERENT episodes" in asked[0] and "Match ideas by" in asked[0]


def test_a_plan_with_problems_goes_back_to_claude(cx, monkeypatch):
    rows = _lines(cx)
    host, _ = _first(rows, "Himeesh")
    guest = next(r for r in rows if r["speech"] and r["speaker"] and r["speaker"] != "Himeesh")
    st = cx.load()
    sug = {"n": 1, "title": "t", "question": "q", "why": "w",
           "opening": {"episode_id": EP, "from": host["id"], "to": host["id"], "says": "q"},
           "moments": [{"episode_id": EP, "from": guest["id"], "to": guest["id"], "says": "s"}]}
    st["compilations"].insert(0, {"id": "compilation-1", "number": 1, "status": "planning", "suggestion": sug, "changes": ["shorter opening"]})
    cx.save(st)
    asked = []
    bad = {"title": "t", "opening": sug["opening"], "parts": [{"episode_id": EP, "from": guest["id"], "to": guest["id"], "chapter": "c"}]}
    monkeypatch.setattr(cx, "ask", lambda folder, text: asked.append(text) or "```json\n" + json.dumps(bad) + "\n```")
    cx._plan("compilation-1")
    c = cx._get("compilations", "compilation-1")
    assert c["status"] == "plan_failed" and "after fixing it twice" in c["message"]
    assert len(asked) == 1 + cx.MAX_FIX_TURNS
    assert "shorter opening" in asked[0]                     # his change request reaches Claude
    assert "two or more episodes" in asked[1]                 # the problems go back to Claude in its own words


def test_the_same_video_on_two_episodes_is_flagged(cx, monkeypatch, tmp_path):
    from app import carousel_images, store
    v = tmp_path / "same.mp4"
    v.write_bytes(b"x" * 1000)
    monkeypatch.setattr(store, "episode_ids", lambda: [EP, EP])
    monkeypatch.setattr(carousel_images, "episode_video", lambda ep: v)
    rows = cx.episodes()
    assert all(not r["can_cut"] and "same video" in r["problem"] for r in rows)


def test_cut_makes_a_wide_video_without_captions(cx, monkeypatch, tmp_path):
    if subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0:
        pytest.skip("FFmpeg isn't installed here")
    from app import carousel_images, captions
    if not captions.available():
        pytest.skip("FFmpeg can't draw captions here")
    rows = _lines(cx)
    host, _ = _first(rows, "Himeesh")
    guest = next(r for r in rows if r["speech"] and r["speaker"] and r["speaker"] != "Himeesh" and r["start_ms"] > host["start_ms"])
    end = max(r["end_ms"] for r in rows if r["id"] in (host["id"], guest["id"]))
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=10", "-f", "lavfi", "-i", "sine=f=300",
                    "-t", f"{end / 1000 + 2:.1f}", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(src)], check=True)
    monkeypatch.setattr(carousel_images, "episode_video", lambda ep: src)
    plan = {"title": "Test: one idea", "card": "One idea", "episodes": [EP],
            "opening": cx.resolve({"episode_id": EP, "from": host["id"], "to": host["id"]}, {}),
            "parts": [dict(cx.resolve({"episode_id": EP, "from": guest["id"], "to": guest["id"]}, {}), chapter="c")]}
    st = cx.load()
    st["compilations"].insert(0, {"id": "compilation-1", "number": 1, "status": "cutting", "plan": plan, "cut_run": "r1"})
    cx.save(st)
    cx._cut("compilation-1", "r1")
    c = cx._get("compilations", "compilation-1")
    assert c["status"] == "made", c["message"]
    out = cx.file_path(c["video"])
    p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                   "-of", "json", str(out)], capture_output=True, text=True).stdout)["streams"][0]
    assert (p["width"], p["height"]) == (1920, 1080)
    folder = out.parent
    assert (folder / "YouTube timestamps.txt").read_text().startswith("0:00 The question")
    assert not out.with_suffix(".srt").exists()
    assert not list((cx.root() / "work" / "compilation-1").glob("cut*"))      # the big clips don't stay behind
    with pytest.raises(cx.CrossProblem):
        cx.file_path("../../etc/passwd")


def test_single_episode_compilations_are_off():
    from app.engine import packages, plan
    assert "COMPILATION" in plan.SINGLE_EPISODE_OFF
    assert "do not recommend the COMPILATION format" in packages.NO_SINGLE_COMPILATIONS


def test_api_lists_episodes(client):
    d = client.get("/api/compilations").json()
    assert {"episodes", "ready", "busy", "latest_scan", "compilations"} <= set(d)
    assert client.post("/api/compilations/compilation-99/cut").status_code == 400


def _stuck(cx, status="cutting", **kw):
    st = cx.load()
    st["compilations"].insert(0, dict({"id": "compilation-1", "number": 1, "status": status, "plan": {"title": "t"}}, **kw))
    cx.save(st)


def test_a_job_left_running_by_a_closed_console_never_blocks(cx):
    """Found on the Mac, 2026-12-11: a compilation left "cutting" blocked every new cut."""
    _stuck(cx)
    assert cx.busy() is None
    c = cx._get("compilations", "compilation-1")
    assert c["status"] == "cut_failed" and "Press the button again" in c["message"]
    _stuck(cx, "planning")
    cx.recover()
    assert cx._get("compilations", "compilation-1")["status"] == "plan_failed"


def test_a_running_cut_cant_be_started_twice(cx, monkeypatch):
    _stuck(cx, "planned", plan={"title": "t", "episodes": []})
    monkeypatch.setattr(cx.shutil, "which", lambda x: "/usr/bin/ffmpeg")
    monkeypatch.setattr(cx, "episodes", lambda: [])
    started = []
    monkeypatch.setattr(cx, "_start", lambda kind, oid, fn, *a, background=True: started.append(a))
    cx.cut("compilation-1")
    assert cx.busy()["id"] == "compilation-1"          # this console is doing it
    with pytest.raises(cx.CrossProblem, match="already working"):
        cx.cut("compilation-1")
    assert len(started) == 1
    cx._running.discard("compilation-1")


def test_an_old_cut_never_overwrites_a_newer_one(cx, monkeypatch):
    _stuck(cx, "cutting", cut_run="new", plan={"title": "t", "episodes": [], "parts": [], "opening": None})
    monkeypatch.setattr(cx, "_run", lambda *a, **k: None)
    monkeypatch.setattr(cx, "_clip", lambda *a, **k: None)
    cx._cut("compilation-1", "old")
    c = cx._get("compilations", "compilation-1")
    assert c["status"] == "cutting" and not c.get("video")    # the newer cut's status is left alone


def test_a_leftover_ffmpeg_is_stopped(cx):
    import shutil as sh
    if not sh.which("ffmpeg"):
        pytest.skip("FFmpeg isn't installed here")
    folder = cx.root() / "work" / "compilation-1" / "cut-old"
    folder.mkdir(parents=True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=60", "-f", "null", "-"])
    (folder / cx.PIDFILE).write_text(str(p.pid))
    assert cx.stop_leftover_cuts() == 1
    p.wait(timeout=10)
    assert not folder.exists()
