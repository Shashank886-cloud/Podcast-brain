"""The Reels Cutter (app/reels_cutter.py): a podcast in, its moments with their text, raw vertical cuts out. Claude, Drive and the transcriber are canned; the cutting is real, on a small made-up video."""
import json
import subprocess

import pytest

SAID = [("What is your rule for money?", 0, 3), ("पहले अपने आप को पैसे दो।", 3.2, 7), ("Salary आते ही दस percent निकाल दो।", 7.2, 11), ("So I'd say, I'd say", 11.2, 13), ("बचा हुआ पैसा तुम्हारा है।", 13.2, 18)]


def words(text, a, b):
    ws = text.split()
    n = (b - a) / len(ws)
    return [{"start": round(a + i * n, 2), "end": round(a + (i + 1) * n, 2), "word": w} for i, w in enumerate(ws)]


def said(with_words=True):
    return [{"start": a, "end": b, "text": t, **({"words": words(t, a, b)} if with_words else {})} for t, a, b in SAID]


def moment(**kw):
    return {"name": "Pay yourself first", "brief": "He asks for one money rule. The guest pays himself ten percent first and spends what is left.", "takeaway": "Take ten percent out first.", "why": "Everybody runs out.", "score": 9, "opens": "host", "opens_why": "A plain question.", "ends_on": "The rest is yours.",
            "parts": [{"who": "host", "from": "0:00", "to": "0:03", "first": "What is your rule", "last": "for money?"}, {"who": "guest", "from": "0:03", "to": "0:11", "first": "पहले अपने आप", "last": "percent निकाल दो।"},
                      {"who": "guest", "from": "0:13", "to": "0:18", "first": "बचा हुआ पैसा", "last": "पैसा तुम्हारा है।"}],
            "react": [{"at": "0:05", "after": "को पैसे दो।"}], "guest_talks": [{"from": "0:03", "to": "0:18"}],
            "hooks": [{"angle": "Question", "text": "Salary aate hi khatam?", "english": "Gone on day one?", "why": "x"}], **kw}


@pytest.fixture(scope="session")
def film(tmp_path_factory):
    f = tmp_path_factory.mktemp("film") / "talk.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=20", "-f", "lavfi", "-i", "sine=f=300:d=20", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(f)], check=True)
    return f


@pytest.fixture()
def rc(tmp_path, monkeypatch, film):
    ws = tmp_path / "ws"
    (ws / "Podcast Brain").mkdir(parents=True)
    for k, v in {"PB_WORKSPACE": ws, "PB_SETTINGS": tmp_path / "s.json", "PB_TOOLS": tmp_path / "t.json"}.items():
        monkeypatch.setenv(k, str(v))
    import shutil

    from app import clip_covers, clip_drive, reels_cutter
    from app import clip_covers_stills as stills
    answers, asked = [], []

    def ask(folder, text, minutes=60):
        asked.append(text)
        if text.startswith("These are the captions"):
            n = int(text.split("give exactly ")[1].split()[0])
            return json.dumps({"lines": [f"line {k}" for k in range(n)]})
        assert answers, "No answer ready for: " + text[:200]
        return "```json\n" + json.dumps(answers.pop(0), ensure_ascii=False) + "\n```"

    def one_video(job, fid, d, kind, say):
        rc.downloads += 1
        shutil.copy(film, d / "video.mp4")
        return d / "video.mp4", "Dean talk.mp4"
    monkeypatch.setattr(clip_covers, "_ask", ask)
    monkeypatch.setattr(clip_drive, "one_video", one_video)
    monkeypatch.setattr(clip_covers, "transcribe", lambda f, d, heard=None, words=False: said(words))
    monkeypatch.setattr(stills, "works", lambda: False)
    rc = reels_cutter
    rc.downloads, rc.answers, rc.asked = 0, answers, asked
    return rc


LINK = "https://drive.google.com/file/d/1234567890abc/view"


def added(rc, *moments, **kw):
    rc.answers.append({"moments": list(moments) or [moment()]})
    return rc.add(LINK, guest="Dean Graziosi", background=False, **kw)["sources"][0]


def test_moments_are_cut_at_the_words_that_are_said(rc):
    s = added(rc)
    assert s["status"] == "ready" and s["title"] == "Dean talk" and "1 moment found" in s["message"]
    m = s["moments"][0]
    assert [(p["start"], p["end"], p["who"]) for p in m["parts"]] == [(0, 3, "host"), (3.2, 11, "guest"), (13.2, 18, "guest")]
    assert "I'd say" not in " ".join(x["text"] for x in m["said"]) and m["cut"] is None
    for must in ("one WHOLE thought", "Never end on", "playbook.md"):
        assert must in rc.asked[0]


def test_what_is_not_said_or_too_short_is_refused(rc):
    bad = moment(name="Made up")
    bad["parts"][1]["last"] = "aliens built the pyramids"
    short = moment(name="Short", parts=moment()["parts"][:1])
    good, why = rc.check_moments({"moments": [bad, short, moment()]}, said())
    assert [m["name"] for m in good] == ["Pay yourself first"]
    assert "aliens built the pyramids" in why[0] and "3 seconds long" in why[1]


def test_cut_gives_a_raw_vertical_video_with_text_and_captions_beside_it(rc):
    m = added(rc)["moments"][0]
    d = rc.cut([m["id"]], background=False)
    m = d["sources"][0]["moments"][0]
    assert m["status"] == "ready", m["message"]
    f = rc.root() / m["cut"]["file"]
    assert f.parent.name == "Dean Graziosi" and f.name == "Pay yourself first.mp4"
    from app import reels_cutter_video as video
    got = video.probe(f)
    assert (got["w"], got["h"]) == (1080, 1920) and got["audio"]
    assert 15.5 < got["dur"] < 17.5                      # the three pieces, and a moment after the last word
    text = f.with_suffix(".txt").read_text("utf-8")
    assert "Salary aate hi khatam?" in text and "What it talks about: He asks for one money rule." in text
    assert "line 0" in f.with_suffix(".srt").read_text("utf-8")
    texts = [c["text"] for c in m["cut"]["captions"]]
    rc.type_captions(m["id"], ["Pehle apne aap ko"] + texts[1:])
    assert "Pehle apne aap ko" in f.with_suffix(".srt").read_text("utf-8")
    m = rc.draw_captions(m["id"], background=False)["sources"][0]["moments"][0]
    assert m["cut"]["drawn"] and rc.watch(m["id"], True).name == "Pay yourself first (captions).mp4"
    rc.set_guest(d["sources"][0]["id"], "Dean G")
    moved = rc.watch(m["id"])
    assert moved.parent.name == "Dean G" and {x.name for x in moved.parent.iterdir()} == {"Pay yourself first.mp4", "Pay yourself first.txt", "Pay yourself first.srt", "Pay yourself first (captions).mp4"}
    assert not f.parent.exists()


def test_captions_are_a_choice_and_their_files_can_be_downloaded(rc, client):
    m = added(rc)["moments"][0]
    first = lambda d: d["sources"][0]["moments"][0]  # noqa: E731
    d = rc.cut([m["id"]], False, background=False)
    assert not first(d)["cut"].get("drawn")
    assert d["captions"] is False and not first(d).get("captioned")
    got = client.get(f"/api/reels-cutter/moments/{m['id']}/captions")
    assert got.status_code == 200 and "line 0" in got.text and "Pay%20yourself%20first%20%28captions%29.srt" in got.headers["content-disposition"]
    assert client.get(f"/api/reels-cutter/moments/{m['id']}/captions?screen=true").status_code == 404      # nobody spoke another language
    on = first(rc.switch_captions(m["id"], True, background=False))
    assert on["captioned"] and on["cut"]["drawn"]
    off = first(rc.switch_captions(m["id"], False, background=False))
    assert not off["captioned"] and off["cut"]["drawn"]                     # only hidden
    d = rc.cut([m["id"]], True, background=False)                           # chosen before the cut: the copy is made with it, and the choice is kept
    assert d["captions"] is True and first(d)["cut"]["drawn"] and first(d)["status"] == "ready"
    d = rc.type_captions(m["id"], ["New"] + [c["text"] for c in first(d)["cut"]["captions"]][1:], background=False)
    assert first(d)["cut"]["drawn"]                                         # put right, the copy is made again


def test_change_undo_and_nudge(rc, monkeypatch):
    m = added(rc)["moments"][0]
    cuts = []
    monkeypatch.setattr(rc, "_cut", cuts.append)
    guest_first = moment(opens="guest", parts=[moment()["parts"][1], moment()["parts"][2]])
    rc.answers.append({"note": "", "moments": [guest_first]})
    got = rc.change(m["id"], "Open with the guest", background=False)["sources"][0]["moments"][0]
    assert got["opens"] == "guest" and len(got["parts"]) == 2 and got["undo"] and not cuts      # not cut before, so nothing to cut again
    assert "Open with the guest" in rc.asked[-1]
    got = rc.undo(m["id"], background=False)["sources"][0]["moments"][0]
    assert got["opens"] == "host" and len(got["parts"]) == 3
    got = rc.nudge(m["id"], "end", -1, background=False)["sources"][0]["moments"][0]
    assert got["parts"][-1]["end"] == 17.04 and got["said"][-1]["text"] == "बचा हुआ पैसा तुम्हारा"
    rc.answers += [{"moments": []}, {"moments": []}]
    got = rc.change(m["id"], "Add the pyramids", background=False)["sources"][0]["moments"][0]
    assert got["trouble"] and "as it was" in got["message"] and got["parts"][-1]["end"] == 17.04


def test_whole_lines_only_are_listened_to_again_for_the_exact_words(rc, monkeypatch):
    from app import clip_covers
    monkeypatch.setattr(clip_covers, "transcribe", lambda f, d, heard=None, words=False: said(words and f.name == "sound.wav"))
    m = added(rc)["moments"][0]
    assert not any(p["sure"] for p in m["parts"])
    m = rc.cut([m["id"]], background=False)["sources"][0]["moments"][0]
    assert all(p["sure"] for p in m["parts"]) and (m["parts"][1]["start"], m["parts"][1]["end"]) == (3.2, 11)


def test_a_whole_podcast_is_read_in_parts_and_goes_on_where_it_stopped(rc, monkeypatch):
    from app import clip_covers
    long = [{"start": 20.0 * i, "end": 20.0 * i + 20, "text": f"sentence number {i} about thing {i * 7} ends here"} for i in range(180)]     # an hour
    monkeypatch.setattr(clip_covers, "transcribe", lambda *a, **k: long)
    monkeypatch.setattr(rc, "READERS", 1)
    failed = []

    def ask(folder, text, minutes=60):
        if text.startswith("Several readers"):
            ids = [m["id"] for m in json.loads((folder / "moments.json").read_text("utf-8"))]
            return json.dumps({"keep": [{"id": i, "score": 8} for i in ids[:3]]})
        k = int(text.split("read part_")[1].split(".")[0]) if "read part_" in text else 0
        rc.asked.append(k)
        if k == 3 and not failed:
            failed.append(1)
            raise clip_covers.CoverProblem("Claude gave no answer.")
        i = (k - 1) * 45 + 5
        t = clip_covers._clock(20 * i)
        return json.dumps({"moments": [moment(name=f"Moment {k}", react=[], parts=[{"who": "guest", "from": t, "to": t, "first": f"sentence number {i} about", "last": f"number {i + 1} about thing {(i + 1) * 7} ends here"}])]})
    monkeypatch.setattr(clip_covers, "_ask", ask)
    s = rc.add(LINK, size="whole", background=False)["sources"][0]
    assert s["trouble"] and [m["name"] for m in s["moments"]] and len(s["moments"]) == 3 and s["parts_read"] == [0, 1, 3]
    s = rc.again(s["id"], background=False)["sources"][0]
    assert rc.asked == [1, 2, 3, 4, 3] and len(s["moments"]) == 4 and sum(bool(m.get("weak")) for m in s["moments"]) == 1 and not s["trouble"]


def test_rest_of_the_page(rc):
    with pytest.raises(rc.ReelProblem, match="YouTube"):
        rc.add("https://youtu.be/abc")
    s = added(rc)
    with pytest.raises(rc.ReelProblem, match="already on the page"):
        rc.add(LINK, background=False)
    m = s["moments"][0]
    assert rc.drop(m["id"])["sources"][0]["moments"][0]["dropped"]
    assert s["bytes"] > 0 and rc.free_space(s["id"])["sources"][0]["bytes"] == 0
    rc.cut([m["id"]], background=False)
    assert rc.downloads == 2                             # it came again from Drive
    f = rc.watch(m["id"])
    assert rc.remove(s["id"])["sources"] == [] and f.is_file()
    from app import clip_covers_learning as learning
    assert any("Passed over" in c["what"] for c in learning.page(rc.book())["choices"])


def test_a_join_is_hidden_and_reactions_go_where_the_guest_speaks():
    from app import reel_style as rs
    from app import reels_cutter_video as v

    def shot(a, b, who, cx=0.5):
        s = rs.Shot(a, b, "single")
        s.cx, s.cy, s.s, s.who = cx, 0.4, 0.3, who
        return s
    found = [shot(0, 4, "host", 0.3), shot(4, 20, "guest"), shot(20, 30, "guest"), shot(30, 33, "host", 0.3)]
    out, hidden = v.frames(found, [20], [7.9, 12.1, 16, 24.2, 28], [])
    at = {round(s.start, 1): s.band for s in out}
    assert hidden == [20] and at[20] != next(s.band for s in out if s.end == 20)      # where two pieces meet, the framing changes
    assert not out[0].band and {s.band for s in out} == {True, False}
    assert all(s.end - s.start <= 7 for s in out if s.who == "guest") and 7.9 in at    # it changes where a phrase begins
    drawn = v.framing(out, 1920, 1080, "25/1")
    assert "overlay" in drawn and "pad=1080:1920:0:368:black" in drawn and "scale=1080:908" in drawn
    assert v.frames(found, [20], [], [(19.3, 21)])[1] == []       # a reaction covers it
    parts = [{"who": "host", "start": 0, "end": 4}, {"who": "guest", "start": 4, "end": 20}, {"who": "guest", "start": 50, "end": 63}]
    assert v.spots(parts, [(0, 4), (4, 20), (50, 63)], [], found) == [19.3]


def test_a_shot_of_both_shows_the_one_who_speaks_in_the_band():
    from app import reel_style as rs
    from app import reels_cutter_video as v
    both = rs.Shot(0, 9, "pair")
    both.people = [{"cx": 0.3, "cy": 0.4, "s": 0.15, "who": "host"}, {"cx": 0.7, "cy": 0.4, "s": 0.15, "who": "guest"}]
    one = v.one_each([both], [(0, 4, "host"), (4, 9, "guest")])
    assert [(s.start, s.end, s.who, s.cx) for s in one] == [(0, 4, "host", 0.3), (4, 9, "guest", 0.7)]
    assert all(s.band for s in v.frames(one, [], [], [])[0])
    both.people[0]["who"] = both.people[1]["who"] = ""
    assert v.one_each([both], [])[0].kind == "pair"                # nobody knows who is who: they stand above each other


def test_a_low_face_is_raised_above_the_captions_or_goes_into_the_band():
    from app import reel_style as rs
    from app import reels_cutter_video as v

    def shot(cy, size):
        s = rs.Shot(0, 4, "single")
        s.cx, s.cy, s.s, s.who = 0.5, cy, size, "guest"
        return s
    assert v.raised(shot(0.4, 0.3)) == 1 and not v.frames([shot(0.4, 0.3)], [], [], [])[0][0].band
    low = shot(0.53, 0.3)
    chin = low.cy + 0.55 * low.s
    assert 1 < v.raised(low) <= 1.12 and 1 - v.raised(low) * (1 - chin) <= v.LOW + 0.001
    down = shot(0.45, 0.3)
    down.seen = [(t / 2, [{"cx": 0.5, "cy": 0.45 if t < 4 else 0.62, "s": 0.3, "who": "guest"}]) for t in range(8)]
    assert v.raised(down) == 0 and v.frames([down], [], [], [])[0][0].band          # he lowers his head
    assert v.raised(shot(0.5, 0.6)) == 0 and v.frames([shot(0.5, 0.6)], [], [], [])[0][0].band


def test_a_face_that_leaves_the_window_is_followed_even_just_before_a_change():
    from app import reels_cutter_video as v
    seen = [(t / 5, [{"cx": (0.5, 0.62)[t % 2] if t < 15 else 0.47, "cy": 0.4, "s": 0.4, "who": "guest"}]) for t in range(20)]
    assert v.follow(seen, "guest", 0, 4)[-1] == (4, 0.47)


def test_the_hair_stays_in_the_band():
    from app import reel_style as rs
    from app import reels_cutter_video as v
    for cx, cy, size in ((0.25, 0.5, 0.45), (0.3, 0.55, 0.5), (0.7, 0.45, 0.3), (0.5, 0.56, 0.5)):
        s = rs.Shot(0, 4, "single")
        s.cx, s.cy, s.s, s.who, s.band, s.near = cx, cy, size, "guest", True, True
        w, h, _, y = map(int, v._banded(s, 1920, 1080, cx, v._window(s, 1920, 1080)[1]).split("=")[1].split(":"))
        top, chin = v.head(s)
        assert y <= max(0, top * 1080) + 1 and y + h >= chin * 1080 - 1, (cx, cy, size)


def test_a_caption_never_begins_with_the_end_of_the_sentence_before():
    from app import reels_cutter_video as v
    got = v.tidy([{"start": 0, "end": 1.9, "text": "importance pata chalti", "at": [0, .5, 1]}, {"start": 1.92, "end": 4, "text": "hai. Definitely mera", "at": [1.92, 2.4, 3]}])
    assert [c["text"] for c in got] == ["importance pata chalti hai.", "Definitely mera"]
    told = v.tidy([{"start": 0, "end": 1.9, "text": "jab wahan rehte", "at": [0, .5, 1], "back": 1}, {"start": 1.92, "end": 4, "text": "the toh saal", "at": [1.92, 2.4, 3], "back": 1}])
    assert [c["text"] for c in told] == ["jab wahan rehte the", "toh saal"] and not any("back" in c for c in told)
    whole = v.tidy([{"start": 0, "end": 1.9, "text": "mein do chakkar", "at": [0, .5, 1]}, {"start": 1.92, "end": 2.4, "text": "bhi lage hain,", "at": [1.92, 2, 2.2], "back": 3}, {"start": 2.5, "end": 4, "text": "toh", "at": [2.5]}])
    assert [c["text"] for c in whole] == ["mein do chakkar bhi lage hain,", "toh"] and whole[0]["end"] == 2.4
    fused = v.tidy([{"start": 0, "end": 1.9, "text": "jab wahan rehte", "at": [0, .5, 1]}, {"start": 1.92, "end": 4, "text": "the ek-ek saal", "at": [1.92, 2.4, 3, 3.4], "back": 1}])
    assert [c["text"] for c in fused] == ["jab wahan rehte the", "ek-ek saal"]
    assert got[0]["at"] == [0, .5, 1, 1.92] and got[0]["end"] == got[1]["start"] == 2.4


def test_words_come_in_when_they_are_said():
    from app import reels_cutter_video as v
    line = {"start": 1.0, "end": 3.0, "text": "a b c", "at": [1.0, 1.2, 2.5]}
    assert v.when(line) == [1.0, 1.2, 2.5]
    typed = v.when({**line, "text": "a b c d e f"})
    assert len(typed) == 6 and typed[0] == 1.0 and typed == sorted(typed) and typed[-1] < 3 and typed[2] == 1.2
    assert v.when({"start": 1, "end": 2, "text": "old one"}) == []       # cut before this was kept


def test_captions_come_in_word_by_word_in_the_space_left_for_them():
    from app import captions
    cue = captions.read_srt("1\n00:00:01,000 --> 00:00:03,000\nToh 2010 aa gaya 6 saal kuch bhi nahi\n")
    ass = captions.build_ass(cue, 1080, 1920, "reel")
    assert ass.count("Dialogue: 1,") == 2 and "pos(94,1293)" in ass and "pos(94,1377)" in ass
    assert all(len(" ".join(w["word"] for w in captions._reel_lines([{"word": "zimmedaariyaan"}] * n)[0])) <= 29 for n in (2, 4, 9))


def test_punjabi_is_captioned_in_english_with_a_short_hinglish_text(rc, monkeypatch):
    from app import captions, clip_covers
    lines = [{"start": 0.0, "end": 2.0, "text": "toh phir 2010 mein", "at": [0, .5, 1, 1.5]}, {"start": 2.0, "end": 3.5, "text": "main father nu dasya", "at": [2, 2.3, 2.6, 3]},
             {"start": 3.6, "end": 5.0, "text": "o gaana hit ho gaya", "at": [3.6, 4, 4.2, 4.4, 4.7]}]
    answer = {"lines": [{"text": "Toh phir 2010 mein"}, {"text": "I told my father", "other": True}, {"text": "that the song is a hit", "other": True, "unsure": True}],
              "screen": [{"from": 2, "to": 3, "text": "Papa ko bataya, gaana hit hai."}, {"from": 1, "to": 1, "text": "Not translated"}, {"from": 9, "to": 9, "text": "x"}]}
    monkeypatch.setattr(clip_covers, "_ask", lambda *a, **k: "```json\n" + json.dumps(answer) + "\n```")
    monkeypatch.setattr(rc, "_say", lambda *a, **k: None)
    got, screen = rc._roman("m", lines)
    assert [c["text"] for c in got] == ["Toh phir 2010 mein", "I told my father", "that the song is a hit"] and got[1]["heard"] == "main father nu dasya" and "other" not in got[0]
    assert screen == [{"start": 2.0, "end": 5.0, "text": "Papa ko bataya, gaana hit hai"}] and got[2]["unsure"]
    ass = captions._screen_lines(screen, 1080, 1920)
    assert "PAPA KO BATAYA," in ass and ass.count("Dialogue:") == 3      # two lines and the bar beside them
    assert captions._screen_lines([{"start": 0, "end": 3, "text": "Har insaan perfect hai, dobara nahi banega"}], 1080, 1920).count("Dialogue:") == 3
    monkeypatch.setattr(clip_covers, "_ask", lambda *a, **k: "no idea")
    assert rc._roman("m", lines)[1] == []


def test_the_page_over_http(client):
    assert client.get("/api/reels-cutter").json()["sources"] == []
    assert client.post("/api/reels-cutter/videos", json={"link": "nonsense"}).status_code == 400
    assert client.get("/api/reels-cutter/learned").status_code == 200
    assert client.post("/api/reels-cutter/stop/cut").status_code == 200
    assert client.get("/api/reels-cutter/moments/nope/video").status_code == 404


def test_no_picture_flashes_up_where_two_pieces_meet(monkeypatch):
    """Dean's talk, 2027-01-01: the camera changed 0.06 s before one piece ended and 0.35 s after the next began, so two wrong pictures flashed by."""
    from app import reels_cutter_video as v
    there = [105.44, 116.7]
    monkeypatch.setattr(v, "changes", lambda f, a=0, n=None: [x for x in there if a <= x < a + n])
    d, = v.smooth(None, [(100, 105.5), (116.35, 122)])
    assert -0.9 <= d <= -0.06 and 116.7 - (116.35 + d) >= 0.79       # the piece before is over when its camera changes, and the next picture stays long enough
    there.clear()
    assert v.smooth(None, [(100, 105.5), (116.35, 122)]) == [0.0]


def test_english_stays_english_and_hinglish_is_not_translated():
    """The numbers are those of Dean Graziosi (English) and Ritu (Hinglish), which Whisper both calls English."""
    from app import transcribe_worker as w

    def piece(hindi, english, loop=1.2):
        heard = []

        def hear(language):
            heard.append(language)
            return [{"start": 0, "end": 12, "text": language, "avg_logprob": hindi if language == "hi" else english, "compression_ratio": loop if language == "hi" else 1.2}]
        return hear, heard
    assert w.in_its_language(1.0, piece(-0.27, -0.12)[0])[0]["text"] == "en"
    assert w.in_its_language(1.0, piece(-0.05, -0.12, loop=8)[0])[0]["text"] == "en"
    assert w.in_its_language(0.98, piece(-0.32, -0.57)[0])[0]["text"] == "hi"
    hear, heard = piece(-0.3, -0.1)
    assert w.in_its_language(0.2, hear)[0]["text"] == "hi" and heard == ["hi"]
    assert w.in_its_language(1.0, lambda language: []) == []


def test_the_window_follows_somebody_who_moves_and_stands_still_otherwise():
    from app import reels_cutter_video as v

    def face(x):
        return [{"cx": x, "cy": 0.3, "s": 0.3, "who": "guest"}]
    sways = [(k * 0.4, face(0.5 + 0.04 * (-1) ** k)) for k in range(20)]
    assert {x for _, x in v.follow(sways, "guest", 0, 8)} <= {0.5}        # it stands still, in the middle of where he is
    leans = [(k * 0.4, face(0.5 if k < 10 else 0.3)) for k in range(20)]
    path = v.follow(leans, "guest", 0, 8)
    assert [x for _, x in path] == [0.5, 0.5, 0.3, 0.3] and path[1][0] >= 3.5 and path[2][0] == 4.0
    near = lambda where: [(t, [{**fs[0], "s": 0.45, "cx": where(t)}]) for t, fs in sways]      # noqa: E731  Sharry Mann in a close-up: half his face was outside, though he moved only a little
    assert [round(x, 3) for _, x in v.follow(near(lambda t: 0.435 if t > 4 else 0.57), "guest", 0, 8)] == [0.57, 0.57, 0.435, 0.435]
    assert {round(x, 3) for _, x in v.follow(near(lambda t: 0.44 if int(t) % 2 else 0.56), "guest", 0, 8)} <= {0.5}        # he sways: one place that holds his face, and no sliding to and fro
    assert v.follow(near(lambda t: 0.45 if t > 7 else 0.52 if int(t) % 2 else 0.58), "guest", 0, 8)[-1][1] == 0.45      # also just before the camera changes: half a face is worse than a move
    shot = v.rs.Shot(0, 8, "single", cx=0.5, cy=0.3, s=0.3)
    shot.path = path
    f = v.framing([shot], 1920, 1080, "25/1")
    assert "gte(t," in f and f.count("(") == f.count(")")


def test_the_last_picture_is_not_another_camera(monkeypatch):
    """Sharry Mann's church reel, 2027-01-01: the camera changed two frames before the end, in the middle of the last word."""
    from app import reels_cutter_video as v
    there = []
    monkeypatch.setattr(v, "changes", lambda f, a=0, n=None: [x for x in there if a <= x < a + n])
    assert v.ending(None, (10, 50), 49.9) == ((10, 50), 0.0)
    there[:] = [49.92]
    span, still = v.ending(None, (10, 50), 49.98)
    assert span == (10, 50) and 0.08 <= still <= 0.12
    there[:] = [49.6]
    assert v.ending(None, (10, 50), 49.2) == ((10, 49.58), 0.0)


def test_a_reel_does_not_begin_with_a_silence(tmp_path):
    import subprocess
    from app import reels_cutter_video as v
    f = tmp_path / "talk.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc='0.3*sin(900*t)*(1-between(t,2,3.2)-between(t,7,9))':d=12", str(f)], check=True)
    (a, b), (c, d) = v.no_dead_start(f, [(1.0, 11.0)])
    assert (a, d) == (1.0, 11.0) and 2.1 < b < 2.2 and 3.05 < c < 3.15
    assert v.no_dead_start(f, [(4.0, 11.0)]) == [(4.0, 11.0)]            # a pause later on is the speaker's own


def test_a_short_shot_of_the_host_listening_is_enough(monkeypatch, tmp_path):
    """Sharry Mann, clip 9: Himeesh is alone in the picture for 1.5 s at a time."""
    from app import reels_cutter_video as v
    him, guest = {"cx": 0.4, "cy": 0.3, "s": 0.3, "who": "host"}, {"cx": 0.8, "cy": 0.3, "s": 0.3, "who": "guest"}
    shown = {(20, 21.5): [him], (30, 31.5): [him], (40, 43): [him, guest]}
    who = lambda t: next((fs for (a, b), fs in shown.items() if a <= t < b), [guest])  # noqa: E731
    monkeypatch.setattr(v, "_faces", lambda f, d, gap, a=0, n=None: [(a + k * gap, who(a + k * gap)) for k in range(int(n / gap))])
    monkeypatch.setattr(v, "changes", lambda f, a=0, n=None: [x for s in shown for x in s if a <= x < a + n])
    got = v.listening(None, [(10.1, 50)], 30, 3, tmp_path, [(30, 35)])
    assert [round(x["len"], 1) for x in got] == [1.4, 2.0]
    assert 20 < got[0]["at"] < 20.2 and 40 < got[1]["at"] < 41 and got[1]["cx"] == 0.4
