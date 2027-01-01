"""The Reels Cutter: raw vertical cuts of the strongest moments, for a person to edit.

Shashank, 2027-01-01: "since it takes too long, I would want to build a section separately, just like we did for carousels, where we cut reels ... You already have all the
knowledge you need to find out which angles work, which text is strong ... And we need to cut raw content in vertical format for reels to be edited." His rules:
- the same psychology as the carousels, for what a moment is about and for its text (reels_cutter_prompts.py);
- Himeesh is in the first frame, asking or discussing, the guest carries the rest, with a few shots of Himeesh reacting; or the guest opens on something really interesting and
  Himeesh asks for more. Claude decides which suits, and the team can turn it round.

How it works:
1. read: get the video (a Google Drive link, or an episode that is here already), write down what is said, and let Claude list the moments, each with its exact pieces and hooks.
   A whole podcast is read in parts; the moments of each part are on the page as soon as it is done. Nothing is cut yet.
2. cut: what the team picks is cut as raw 1080x1920 video (reels_cutter_video.py) into Reels Cutter/Saved Reels/<guest>/. Beside it: a text file with its hooks, and its captions as
   a subtitle file, in Roman letters ("generate its transcript ... in Hindi and written in Roman English. That way you will have something called a caption"). A copy with the captions
   drawn on it is made when asked for.
3. change: in words ("start with the question"), or a second earlier or later. The cut before it is kept for Undo.

Reading and cutting are two queues, each with its own Stop, so a reel can be cut while the next podcast is being read. Every cut is made at words Claude copied from the
transcript (check_moments): what isn't said there is refused. Nothing here writes to an episode."""
from __future__ import annotations

import concurrent.futures
import difflib
import json
import shutil
import threading
import traceback
import unicodedata
import uuid
from pathlib import Path

from . import clip_covers as cc
from . import clip_covers_learning as learning
from . import config, playbook, stopping
from . import reels_cutter_prompts as prompts
from . import reels_cutter_video as video

FOLDER = "Reels Cutter"
READ, CUT = "reels-read", "reels-cut"    # each queue has its own Stop (stopping.py)
UNNAMED = "Guest not named yet"
PART_S, AROUND_S = 15 * 60, 120          # a whole podcast is read in parts this long, with this much of what is around them
READERS = 3
SHORTEST, LONGEST = 12, 100              # s, a reel
MANY = {"clip": "in a clip that is usually 2 to 6", "whole": "in a part like this usually 2 to 6, in a dull one none"}
LIKE = 0.72                              # how alike copied words and the transcript have to be
_lock = threading.RLock()
_lanes: dict[str, dict] = {k: {"queue": [], "thread": None, "at": None} for k in (READ, CUT)}
_learning: dict = {"working": False, "failed_at": 0.0, "error": ""}


class ReelProblem(cc.CoverProblem):
    pass


# ------------------------------------------------------------------ folders and state

def root() -> Path:
    d = config.library() / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    return d


def saved_dir() -> Path:
    return root() / "Saved Reels"


def _work(sid: str) -> Path:
    d = root() / "work" / sid
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path() -> Path:
    return root() / "reels.json"


def load() -> dict:
    p, st = _path(), {}
    if p.exists():
        try:
            st = json.loads(cc._when_free(lambda: p.read_text(encoding="utf-8")))
        except ValueError:                               # unreadable: put aside, never written over
            cc._when_free(lambda: p.replace(p.with_name(f"reels-unreadable-{uuid.uuid4().hex[:6]}.json")))
    return {"sources": [], **st}


def save(st: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    cc._when_free(lambda: tmp.replace(_path()))


def _find(st: dict, xid: str) -> dict:
    """A video, or a moment in one."""
    x = next((x for s in st["sources"] for x in (s, *s["moments"]) if x["id"] == xid), None)
    if not x:
        raise ReelProblem("That isn't on the page any more.")
    return x


def _source_of(st: dict, mid: str) -> dict:
    s = next((s for s in st["sources"] if any(m["id"] == mid for m in s["moments"])), None)
    if not s:
        raise ReelProblem("That isn't on the page any more.")
    return s


def get(xid: str) -> dict:
    return _find(load(), xid)


def _update(xid: str, **kw) -> dict:
    with _lock:
        st = load()
        x = _find(st, xid)
        x.update(kw)
        save(st)
        return x


def _lines(sid: str) -> list[dict]:
    try:
        return json.loads((_work(sid) / "transcript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _line(x, most: int = 200) -> str:
    return " ".join(str(x or "").split())[:most].strip() if isinstance(x, (str, int, float)) else ""


def book() -> learning.Book:
    return learning.Book(root, running, prompts.LEARN, {"moments": "Moments", "texts": "Texts", "cuts": "Cuts"}, _learning)


def _learned() -> str:
    return learning.for_prompt("moments", "texts", "cuts", b=book()).replace("this clip", "this podcast").replace("the clip", "the podcast")


def _note(what: str, name: str) -> None:
    learning.note(what, name, b=book())


# ------------------------------------------------------------------ two queues

def running() -> bool:
    with _lock:
        return any(x["queue"] or x["at"] for x in _lanes.values())


def _enter(lane: str, xid: str, message: str, job, *, background: bool = True) -> None:
    with _lock:
        x, q = get(xid), _lanes[lane]
        if x["status"] in ("working", "waiting"):
            raise ReelProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
        waits = bool(q["queue"] or q["at"])
        _update(xid, status="waiting" if waits else "working", message="Waiting for the one before it…" if waits else message, todo=message, trouble=False)
        q["queue"].append((xid, job))
        if background and not (q["thread"] and q["thread"].is_alive()):
            q["thread"] = threading.Thread(target=_work_off, args=(lane,), daemon=True)
            q["thread"].start()
    if not background:
        _work_off(lane)


def _work_off(lane: str) -> None:
    q = _lanes[lane]
    stopping.listen(True, lane)
    try:
        while True:
            with _lock:
                if not q["queue"]:
                    q.update(at=None, thread=None)
                    return
                xid, job = q["queue"].pop(0)
                q["at"] = xid
                stopping.clear(lane)
            try:
                _update(xid, status="working", message=get(xid).get("todo") or "Starting…")
                job(xid)
            except stopping.Stopped:
                _rest(xid, "Stopped.", False)
            except (cc.CoverProblem, video.VideoProblem) as e:
                _rest(xid, str(e).replace("Press Make covers again.", "Try again.").replace("Make covers again once it has finished.", "Try again once it has finished."), True)
            except Exception as e:  # noqa: BLE001 - a job never dies without saying why
                with (root() / "errors.log").open("a", encoding="utf-8") as f:
                    f.write(f"\n{cc.now()}\n{traceback.format_exc()}")
                _rest(xid, f"Something went wrong ({type(e).__name__}). The details are in Reels Cutter/errors.log.", True)
    finally:
        stopping.listen(False)


def _rest(xid: str, why: str, trouble: bool) -> None:
    """A job that ended before it was done. What was there before it still is."""
    try:
        x = get(xid)
    except ReelProblem:                                  # deleted meanwhile
        return
    _update(xid, status="ready" if x.get("moments") or x.get("parts") else "failed", message=why, trouble=trouble)


def stop(lane: str) -> dict:
    """lane: read or cut."""
    lane = {"read": READ, "cut": CUT}.get(lane, "")
    if not lane:
        raise ReelProblem("Choose what to stop.")
    with _lock:
        q = _lanes[lane]
        waiting = [xid for xid, _ in q["queue"]]
        q["queue"].clear()
        for xid in waiting:
            _rest(xid, "Stopped before it started.", False)
        if q["at"]:
            stopping.ask(lane)
    return status()


def recover() -> None:
    """At start-up: what this console was doing when it closed stopped with it."""
    if _path().exists():
        for s in load()["sources"]:
            for x in (s, *s["moments"]):
                if x["status"] in ("working", "waiting"):
                    _rest(x["id"], "It stopped when Podcast Brain was closed.", True)


def _say(xid: str, message: str) -> None:
    stopping.check()
    _update(xid, message=message)


# ------------------------------------------------------------------ 1. a podcast

def add(link: str = "", *, episode: str = "", size: str = "clip", guest: str = "", direction: str = "", background: bool = True) -> dict:
    """A Google Drive link (a folder brings in every video in it), or an episode that is in Podcast Brain already."""
    from . import clip_drive, crossep
    if size not in ("clip", "whole"):
        raise ReelProblem("Choose Clip or Whole podcast.")
    guest = cc.clean_name(guest) if (guest or "").strip() else ""
    if episode:
        e = next((e for e in crossep.episodes() if e["episode_id"] == episode), None)
        if not e or not (e["can_find"] and e["can_cut"]):
            raise ReelProblem((e or {}).get("problem") or "That episode isn't in Podcast Brain.")
        kind, size, todo, guest = "episode", "whole", [(episode, e["guest"] or episode)], guest or cc.clean_name(e["guest"] or episode)
    else:
        if "youtu" in (link or "").lower():
            raise ReelProblem("A YouTube link can't be cut, because Podcast Brain doesn't download from YouTube. Paste the Google Drive link of the video.")
        kind, (what, fid) = "drive", clip_drive.parse(link)
        todo = clip_drive.list_folder(fid) if what == "folder" else [(fid, "")]
        if not todo:
            raise ReelProblem("There are no video files in that folder.")
    new = []
    with _lock:
        st = load()
        for vid, name in todo:
            if not any((s["kind"], s["video"]) == (kind, vid) for s in st["sources"]):
                new.append({"id": "s" + uuid.uuid4().hex[:8], "kind": kind, "video": vid, "size": size, "title": name if kind == "episode" else Path(name).stem if name else "", "guest": guest,
                            "direction": _line(direction, 300), "added_at": cc.now(), "status": "new", "message": "", "moments": [], "seconds": 0, "parts_read": []})
        if not new:
            raise ReelProblem("That video is already on the page.")
        st["sources"] = new + st["sources"]
        save(st)
    for s in new:
        _enter(READ, s["id"], "Opening the video…", _read, background=background)
    return status()


def again(sid: str, *, background: bool = True) -> dict:
    """Go on where it stopped."""
    _enter(READ, sid, "Going on where it stopped…", _read, background=background)
    return status()


def more(sid: str, direction: str = "", *, background: bool = True) -> dict:
    direction, s = _line(direction, 400), get(sid)
    if not s["moments"]:
        raise ReelProblem("It hasn't read this video yet. Press Try again.")
    if direction:
        _note(f"Asked for more moments with this direction: {direction}", s["title"])
    _enter(READ, sid, "Claude is looking for more moments…", lambda x: _look(x, direction, fresh=True), background=background)
    return status()


def _read(sid: str) -> None:
    s, d = get(sid), _work(sid)
    if not _lines(sid):
        (d / "transcript.json").write_text(json.dumps(_episode_lines(s["video"]) if s["kind"] == "episode" else _listen(sid, d), ensure_ascii=False), encoding="utf-8")
    said = _lines(sid)
    if not said:
        raise ReelProblem("Nobody is heard speaking in this video.")
    if not s["seconds"]:
        _update(sid, seconds=said[-1]["end"])
    _look(sid, s["direction"])


def _episode_lines(ep: str) -> list[dict]:
    from . import crossep, store
    rows, _ = crossep._speech_lines(ep, store.load_eid(ep))
    return [{"start": r["start_ms"] / 1000, "end": (r["end_ms"] or r["start_ms"] + 2000) / 1000, "text": r["text"], "speaker": r["speaker"] or ""} for r in rows if r["speech"] and r["text"]]


def _file(s: dict, xid: str, lane: str) -> Path:
    """The recording. One from Drive that was deleted to free space is downloaded again."""
    if s["kind"] == "episode":
        from . import carousel_images
        f = carousel_images.episode_video(s["video"])
        if not f:
            raise ReelProblem("The episode's video isn't in Podcast Brain any more.")
        return f
    from . import clip_drive
    d = _work(s["id"])
    f = next((f for f in d.glob("video.*")), None)
    if f:
        return f
    f, name = clip_drive.one_video(f"reels-{xid}", s["video"], d, lane, lambda text: _say(xid, text))
    if not s["title"]:
        _update(s["id"], title=Path(name).stem)
    return f


def _listen(sid: str, d: Path) -> list[dict]:
    s = get(sid)
    f = _file(s, sid, READ)
    _update(sid, seconds=cc.seconds_of(f))
    _say(sid, "Writing down what is said, on this computer…")

    def heard(x: dict) -> None:
        if x.get("stage") == "listen" and x.get("total"):
            _say(sid, f"Writing down what is said, on this computer ({min(99, round(100 * float(x.get('done') or 0) / float(x['total'])))}%)…")
    return cc.transcribe(f, d, heard, words=True)


# ------------------------------------------------------------------ the moments

def _text(said: list[dict]) -> str:
    return "\n".join(f"[{cc._clock(x['start'])}-{cc._clock(x['end'])}] {x['speaker'] + ': ' if x.get('speaker') else ''}{x['text']}" for x in said) + "\n"


def _folder(name: str) -> Path:
    d = _work(name)
    (d / "playbook.md").write_text(playbook.for_claude("discovery"), encoding="utf-8")
    (d / "text_rules.md").write_text(prompts.text_rules(), encoding="utf-8")
    return d


def _look(sid: str, direction: str = "", *, fresh: bool = False) -> None:
    """Every strong moment onto the page. fresh: more of them, next to those that are there."""
    s, said, d, host = get(sid), _lines(sid), _folder(f"{sid}/find"), cc.host()
    end = said[-1]["end"]
    whole = s["size"] == "whole" and end > PART_S * 1.4
    edges = [(a, a + PART_S) for a in range(0, int(end), PART_S)] if whole else [(0, end + 1)]
    if len(edges) > 1 and end - edges[-1][0] < PART_S / 3:
        edges[-2:] = [(edges[-2][0], edges[-1][1])]
    done = set() if fresh else set(s["parts_read"])
    have = "\nThese are on the editor's list already, so don't give them again:\n" + "\n".join(f"- {m['name']}: {m['takeaway']}" for m in s["moments"]) + "\n" if fresh else ""
    steer = f"\nThe editor asks for this direction, so give only moments that fit it and really say it:\n<direction>\n{direction}\n</direction>\n" if direction else ""
    who = f" The guest is {s['guest']}." if s["guest"] else ""
    speakers = who + (" Each line names who speaks." if any(x.get("speaker") for x in said) else f" It doesn't say who speaks. Work it out from what is said: {host} asks and sums up, the guest answers.")
    found, lock = [], threading.Lock()

    def read(k: int) -> None:
        a, b = edges[k]
        some = [x for x in said if x["end"] > a - AROUND_S and x["start"] < b + AROUND_S] if whole else said
        name = f"part_{k + 1}.txt" if whole else "transcript.txt"
        if not some:
            return
        (d / name).write_text(_text(some), encoding="utf-8")
        part = f" (part {k + 1} of {len(edges)} of one episode; give only moments that begin between {cc._clock(a)} and {cc._clock(b)})" if whole else ""
        text = prompts.FIND.format(what="a part of an episode" if whole else "a clip" if s["size"] == "clip" else "an episode", host=host, file=name, part=part, speakers=speakers,
                                   many=MANY["whole" if whole else "clip"], steer=steer, have=have, learned=_learned())
        good, bad = check_moments(cc._json(cc._ask(d, text)), some)
        if bad and len(good) < 2:
            more_, _ = check_moments(cc._json(cc._ask(d, text + "\n\nAn earlier answer was refused for this, so avoid it:\n" + "\n".join(f"- {b}" for b in bad[:12]))), some)
            good += [m for m in more_ if not any(_same(m, x) for x in good)]
        with lock, _lock:
            st = load()
            x = _find(st, sid)
            new = [{**m, "asked": direction} for m in good if not any(_same(m, o) for o in x["moments"] if whole or fresh)]
            x["moments"] = sorted(x["moments"] + new, key=lambda m: -m["score"])
            if not fresh:
                x["parts_read"] = sorted({*x["parts_read"], k})
            save(st)
            found.extend(new)
            done.add(k)
        if whole:
            _say(sid, f"Claude has read {len(done)} of {len(edges)} parts. What it found so far is below, and you can already pick…")
    todo = [k for k in range(len(edges)) if k not in done]
    _say(sid, f"Claude is reading the podcast in {len(edges)} parts…" if whole else "Claude is choosing the moments…")
    with concurrent.futures.ThreadPoolExecutor(READERS, **stopping.helpers()) as ex:
        jobs = [ex.submit(read, k) for k in todo]
        problems = [e for e in (j.exception() for j in jobs) if e]
    for e in problems:
        raise e
    if whole and not fresh and len(get(sid)["moments"]) > 3:
        _say(sid, "Claude is comparing all moments with each other…")
        _rank(sid)
    n = len(found) if fresh else len(get(sid)["moments"])
    if not n:
        if fresh:
            return _update(sid, status="ready", message="It found nothing more that is strong enough and really said there.") and None
        raise ReelProblem("Claude found no moment in this video that is strong enough for a reel.")
    _update(sid, status="ready", message=f"{n} {'more ' if fresh else ''}moment{'' if n == 1 else 's'} found. Pick the ones you want cut.")


def _rank(sid: str) -> None:
    """Each reader saw one part, so their scores can't be compared. What is weak next to the others stays on the page, apart."""
    d = _folder(f"{sid}/find")
    ms = [m for m in get(sid)["moments"] if not m.get("dropped")]
    (d / "moments.json").write_text(json.dumps([{"id": m["id"], "name": m["name"], "takeaway": m["takeaway"], "why": m["why"], "score": m["score"], "at": cc._clock(m["parts"][0]["start"]),
                                                 "seconds": m["seconds"], "hook": m["hooks"][0]["english"] if m["hooks"] else "", "said": m["said"]} for m in ms], ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        got = cc._json(cc._ask(d, prompts.RANK.format(host=cc.host())))
    except cc.CoverProblem:                              # the moments are there, in the readers' own order
        return
    keep = {str(x.get("id")): _score(x.get("score")) for x in (got.get("keep") if isinstance(got, dict) else None) or [] if isinstance(x, dict)}
    if not any(m["id"] in keep for m in ms):
        return
    seen = {m["id"] for m in ms}
    with _lock:
        st = load()
        x = _find(st, sid)
        for m in x["moments"]:
            if m["id"] in keep:
                m["score"], m["weak"] = keep[m["id"]], False
            elif m["id"] in seen:
                m["weak"] = True
        x["moments"].sort(key=lambda m: (bool(m.get("weak")), -m["score"]))
        save(st)


def _score(x) -> int:
    try:
        return max(1, min(10, round(float(x))))
    except (TypeError, ValueError):
        return 5


def _same(a: dict, b: dict) -> bool:
    """Two readers gave the same passage."""
    both = sum(max(0, min(p["end"], q["end"]) - max(p["start"], q["start"])) for p in a["parts"] for q in b["parts"])
    return both > 0.7 * min(a["seconds"], b["seconds"])


# ------------------------------------------------------------------ Claude's answer, checked against what is said

def _bare(text: str) -> str:
    """Letters and numbers only, in any script. Hindi vowel signs are no "letters" to Python, so they are kept by name."""
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if unicodedata.category(c)[0] in "LMN")


def words_of(said: list[dict]) -> list[dict]:
    """Every word with its time: [{start, end, text, sure}]. Where only the line's times are known, its words are spread over it."""
    out = []
    for x in said:
        ws = [w for w in x.get("words") or [] if _bare(w["word"])]
        if ws:
            out += [{"start": w["start"], "end": w["end"], "text": w["word"].strip(), "sure": True} for w in ws]
            continue
        bits = [w for w in x["text"].split() if _bare(w)]
        per, t = (x["end"] - x["start"]) / max(1, sum(len(w) + 1 for w in bits)), x["start"]
        for w in bits:
            out.append({"start": t, "end": t + per * (len(w) + 1), "text": w, "sure": False})
            t += per * (len(w) + 1)
    return out


def locate(words: list[dict], copied: str, near: float, *, after: float = -1.0, reach: float = 25.0) -> tuple[int, int] | None:
    """Where these copied words are said, near that second: (first word, last word). The transcript's own splitting of words doesn't matter."""
    want = _bare(copied)
    if len(want) < 3:
        return None
    n, best, got = max(1, len([w for w in copied.split() if _bare(w)])), LIKE, None
    bare = [_bare(w["text"]) for w in words]
    for i, w in enumerate(words):
        if w["start"] < max(near - reach, after) or w["start"] > near + reach:
            continue
        for k in range(max(1, n - 1), n + 2):
            if i + k > len(words):
                break
            m = difflib.SequenceMatcher(None, want, "".join(bare[i:i + k]), autojunk=False)
            if m.quick_ratio() < best:
                continue
            like = m.ratio() - 0.002 * abs(w["start"] - near) - 0.01 * abs(k - n)
            if like > best:
                best, got = like, (i, i + k - 1)
    return got


def _seconds(x) -> float | None:
    """"12:34" or "1:02:03" or 754."""
    try:
        t = 0.0
        for bit in str(x).strip().split(":"):
            t = t * 60 + float(bit)
        return t if 0 <= t < 1e6 else None
    except ValueError:
        return None


def _hooks(raw) -> list[dict]:
    out = []
    for h in raw if isinstance(raw, list) else []:
        if isinstance(h, dict) and _line(h.get("text")):
            out.append({"angle": _line(h.get("angle"), 40), "text": _line(h["text"], 120), "english": _line(h.get("english"), 160), "why": _line(h.get("why"), 160)})
    return out[:5]


def check_moments(raw, said: list[dict], *, longest: float = LONGEST) -> tuple[list[dict], list[str]]:
    """(the good ones, why others were refused). Every piece has to begin and end on words that are really said there."""
    words, good, bad = words_of(said), [], []
    for x in (raw.get("moments") if isinstance(raw, dict) else None) or []:
        if not isinstance(x, dict):
            continue
        name = _line(x.get("name"), 80)
        parts, why = [], "" if name else "a moment had no name"
        for p in x.get("parts") if isinstance(x.get("parts"), list) else []:
            p = p if isinstance(p, dict) else {}
            a, b = _seconds(p.get("from")), _seconds(p.get("to"))
            first, last = _line(p.get("first")), _line(p.get("last"))
            i = locate(words, first, a) if a is not None else None
            j = locate(words, last, b if b is not None else a, after=words[i[0]]["start"] - 0.01) if i else None
            if not i or not j or j[1] < i[0]:
                why = f"{name}: these words aren't said at that time: \"{first if not i else last}\""
                break
            parts.append({"who": "host" if p.get("who") == "host" else "guest", "start": round(words[i[0]]["start"], 2), "end": round(words[j[1]]["end"], 2),
                          "sure": words[i[0]]["sure"] and words[j[1]]["sure"], "first": first, "last": last})
        seconds = round(sum(p["end"] - p["start"] for p in parts), 1)
        twice = any(min(p["end"], q["end"]) - max(p["start"], q["start"]) > 0.5 for k, p in enumerate(parts) for q in parts[:k])
        if not why:
            why = (f"{name}: it has no pieces" if not parts else f"{name}: something is played twice" if twice
                   else f"{name}: it is {seconds:.0f} seconds long, and {SHORTEST} to {LONGEST} is possible" if not SHORTEST <= seconds <= longest else "")
        if why:
            bad.append(why)
            continue
        react = []
        for r in x.get("react") if isinstance(x.get("react"), list) else []:
            at = _seconds(r.get("at")) if isinstance(r, dict) else None
            w = locate(words, _line(r.get("after")), at) if at is not None else None
            if w:
                react.append(round(words[w[1]]["end"], 2))
        talks = [(a, b) for g in (x.get("guest_talks") if isinstance(x.get("guest_talks"), list) else []) if isinstance(g, dict)
                 for a, b in [(_seconds(g.get("from")), _seconds(g.get("to")))] if a is not None and b is not None and b - a >= 3]
        good.append({"id": "m" + uuid.uuid4().hex[:8], "name": name, "shape": _line(x.get("shape"), 20), "ends_on": _line(x.get("ends_on"), 300), "brief": _line(x.get("brief"), 600), "takeaway": _line(x.get("takeaway")), "why": _line(x.get("why")), "score": _score(x.get("score")),
                     "opens": parts[0]["who"], "opens_why": _line(x.get("opens_why")), "parts": parts, "seconds": seconds, "react": react, "guest_talks": talks, "reactions": True,
                     "hooks": _hooks(x.get("hooks")), "said": _said(parts, words), "status": "ready", "message": "", "cut": None})
    return good, bad


def _said(parts: list[dict], words: list[dict]) -> list[dict]:
    """The words in the reel, piece by piece, for the page."""
    return [{"who": p["who"], "at": p["start"], "text": " ".join(w["text"] for w in words if p["start"] - 0.05 <= (w["start"] + w["end"]) / 2 <= p["end"] + 0.05)} for p in parts]


# ------------------------------------------------------------------ 2. cutting

def cut(mids: list[str], captions: bool | None = None, *, background: bool = True) -> dict:
    """captions: whether these reels also get a copy with captions. Shashank, 2027-01-01: "captions should be an option that can be turned on, as the person's will". The choice is kept for the next time."""
    st = load()
    ms = [_find(st, m) for m in dict.fromkeys(mids)]
    if not ms:
        raise ReelProblem("Pick at least one moment.")
    if captions is not None:
        with _lock:
            st = load()
            st["captions"] = captions
            for m in ms:
                _find(st, m["id"])["captioned"] = captions
            save(st)
    for m in ms:
        if m["status"] in ("working", "waiting"):
            continue
        if not m.get("cut"):
            _note(f"Picked this moment to be cut: {m['name']} ({m['takeaway']})", _source_of(st, m["id"])["title"])
        _enter(CUT, m["id"], "Opening the video…", _cut, background=background)
    return status()


def _heard(sid: str, mid: str) -> Path:
    """The words of one reel with their own times, where the transcript only has whole lines."""
    return _work(sid) / f"words-{mid}.json"


def _words(s: dict, m: dict) -> list[dict]:
    f = _heard(s["id"], m["id"])
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else words_of(_lines(s["id"]))


def _exact(s: dict, m: dict, f: Path) -> dict:
    """Where only whole lines have times (an episode's transcript), listen once more around each piece and find its first and last words exactly."""
    todo = [p for p in m["parts"] if not p["sure"] and not p.get("hand")]
    if not todo:
        return m
    spans: list[list[float]] = []
    for p in sorted(todo, key=lambda p: p["start"]):
        a, b = max(0.0, p["start"] - 6), p["end"] + 6
        if spans and a < spans[-1][1] + 20:
            spans[-1][1] = max(b, spans[-1][1])
        else:
            spans.append([a, b])
    d, words = _work(f"{s['id']}/exact-{m['id']}"), []
    try:
        for a, b in spans:
            _say(m["id"], "Listening for the exact words…")
            video._ffmpeg(["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", f, "-vn", "-ac", "1", "-ar", "16000", "sound.wav"], d, "The sound couldn't be read.")
            words += [{**w, "start": w["start"] + a, "end": w["end"] + a} for w in words_of(cc.transcribe(d / "sound.wav", d, words=True)) if w["sure"]]
    except (cc.CoverProblem, video.VideoProblem):        # cut at the quietest point near the line's own time instead
        return m
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if words:
        _heard(s["id"], m["id"]).write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    parts = []
    for p in m["parts"]:
        i = locate(words, p["first"], p["start"], reach=8) if p in todo else None
        j = locate(words, p["last"], p["end"], after=words[i[0]]["start"] - 0.01, reach=8) if i else None
        parts.append({**p, "start": round(words[i[0]]["start"], 2), "end": round(words[j[1]]["end"], 2), "sure": True} if i and j and words[j[1]]["end"] - words[i[0]]["start"] > 1 else p)
    return _update(m["id"], parts=parts, seconds=round(sum(p["end"] - p["start"] for p in parts), 1))


def _cut(mid: str) -> None:
    st = load()
    s, m = _source_of(st, mid), _find(st, mid)
    f = _file(s, mid, CUT)
    m = _exact(s, m, f)
    words, parts = _words(s, m), [dict(p) for p in m["parts"]]
    after = min((w["start"] for w in words if w["start"] >= parts[-1]["end"] - 0.02), default=parts[-1]["end"] + 5)
    parts[-1]["room"] = max(0.0, after - parts[-1]["end"] - 0.08) if parts[-1]["sure"] else 0.3
    d = _work(f"{s['id']}/cut-{mid}")
    try:
        got = video.cut(f, parts, d, d / "done.mp4", lambda text: _say(mid, text), react=m["react"] if m["reactions"] else None, stretches=[tuple(x) for x in m["guest_talks"]], words=words)
        said = video.in_reel(words, got["spans"])
        cues = video.cues(said)
        if cues:
            cues[-1]["end"] = round(max(cues[-1]["end"], min(got["seconds"], cues[-1]["end"] + 1)), 3)      # the last words stay until the picture ends
        lines, screen = _roman(mid, cues, s["guest"])
        with _lock:
            s, old = _source_of(load(), mid), get(mid).get("cut") or {}
            dest = _place(s, m)
            dest.parent.mkdir(parents=True, exist_ok=True)
            cc._when_free(lambda: shutil.move(str(d / "done.mp4"), dest))
            if old.get("file") and root() / old["file"] != dest:
                _delete(old["file"])
            _with_captions(dest).unlink(missing_ok=True)     # that was the cut before
            notes = [f"The camera is on {s['guest'] or 'the guest'} when it starts, not on {cc.host()}." if got["first"] == "guest" and m["opens"] == "host" else
                     f"The camera is on {cc.host()} when it starts, not on {s['guest'] or 'the guest'}." if got["first"] == "host" and m["opens"] == "guest" else ""]
            if got["small"]:
                notes.append("The recording is smaller than 1080p, so the picture is soft.")
            if m["reactions"] and got["unseen"] > 20 and not got["upright"]:
                notes.append(f"{cc.host()} isn't seen for {round(got['unseen'])} seconds: no shot of {cc.host()} listening was found near this moment.")
            unsure = [c for c in lines if c.get("unsure")]
            if unsure:
                notes.append(f"{'One caption' if len(unsure) == 1 else f'{len(unsure)} captions'} could not be heard clearly, at {', '.join(cc._clock(c['start']) for c in unsure[:6])}. Please check {'it' if len(unsure) == 1 else 'them'}.")
            m = _update(mid, status="ready", message="", trouble=False, cut={"file": str(dest.relative_to(root())).replace("\\", "/"), "at": cc.now(), "seconds": got["seconds"], "listening": got["listening"],
                                                                                 "notes": [n for n in notes if n], "captions": lines, "screen": screen, "v": uuid.uuid4().hex[:6]})
            _beside(s, m)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if m.get("captioned") and lines:                     # the raw reel is there already, whatever happens to this copy
        _say(mid, "Putting the captions on…")
        _draw_captions(mid)


def _roman(mid: str, lines: list[dict], guest: str = "") -> tuple[list[dict], list[dict]]:
    """The caption lines as people write Hinglish, with words the machine clearly misheard put right, and what stands on the screen besides them. Without Claude: letter by letter.
    Shashank, 2027-01-01: "where the language is not in hindi or english ... make the captions with an english translation", and "the punjabi lines [get] short hinglish summaries"."""
    from . import romanize
    _say(mid, "Writing the captions…")
    d, n = _work("captions"), len(lines)
    try:
        got = cc._json(cc._ask(d, prompts.CAPTIONS.format(n=n, names=f"{cc.host()} (the host) and {guest or 'a guest'}", lines=json.dumps([c["text"] for c in lines], ensure_ascii=False, indent=0))))
    except cc.CoverProblem:
        got = None
    new, screen = (got.get("lines"), got.get("screen")) if isinstance(got, dict) else (got, None)
    new = [x if isinstance(x, dict) else {"text": x} for x in new] if isinstance(new, list) else []
    if len(new) != n or any(not _line(x.get("text")) for x in new):
        new, screen = [{"text": c["text"]} for c in lines], None
    roman = lambda x: romanize.transliterate(_line(x)) if romanize.has_devanagari(x) else _line(x)  # noqa: E731
    out = [{**c, "text": roman(x["text"]), **({"other": True, "heard": c["text"]} if x.get("other") is True else {}), **({"unsure": True} if x.get("unsure") is True else {}), **({"back": x["back"]} if x.get("back") in (1, 2, 3) and x["back"] is not True else {})} for c, x in zip(lines, new)]
    return video.tidy(out), _screen(out, screen, roman)       # the numbers in "screen" are those of the lines as Claude got them


def _screen(lines: list[dict], got, roman) -> list[dict]:
    """The short Hinglish texts over translated speech: [{start, end, text}], one after the other, each long enough to read."""
    out: list[dict] = []
    for x in got if isinstance(got, list) else []:
        try:
            a, b, text = int(x["from"]) - 1, int(x["to"]) - 1, roman(x["text"]).rstrip(".")
        except (KeyError, TypeError, ValueError):
            continue
        if not text or not 0 <= a <= b < len(lines) or not any(c.get("other") for c in lines[a:b + 1]):
            continue
        start, end = lines[a]["start"], lines[b]["end"]
        if out and start < out[-1]["end"]:
            start = out[-1]["end"]
        after = lines[b + 1]["start"] if b + 1 < len(lines) else end + 1
        end = max(end, min(after, start + 1.5))
        if end - start > 0.7:
            out.append({"start": round(start, 2), "end": round(end, 2), "text": " ".join(text.split()[:8])})
    return out


def _with_captions(f: Path) -> Path:
    return f.with_name(f"{f.stem} (captions).mp4")


def type_captions(mid: str, texts: list, screen: list | None = None, *, background: bool = True) -> dict:
    """The team puts a caption right."""
    with _lock:
        m = get(mid)
        lines = (m.get("cut") or {}).get("captions") or []
        if len(texts) != len(lines):
            raise ReelProblem("The reel was cut again meanwhile. Look at its captions once more.")
        new = [{**c, "text": _line(x)} for c, x in zip(lines, texts)]
        over = m["cut"].get("screen") or []
        if screen is not None and len(screen) == len(over):
            over = [{**c, "text": _line(x)} for c, x in zip(over, screen)]
        m = _update(mid, cut={**m["cut"], "captions": new, "screen": over, "drawn": False})
        _beside(_source_of(load(), mid), m)
        _with_captions(root() / m["cut"]["file"]).unlink(missing_ok=True)
    return draw_captions(mid, background=background) if m.get("captioned") else status()


def draw_captions(mid: str, *, background: bool = True) -> dict:
    """A second file with the captions on the picture, in the show's own look. The raw one stays as it is."""
    if not get(mid).get("cut"):
        raise ReelProblem("Cut the reel first.")
    _enter(CUT, mid, "Putting the captions on…", _draw_captions, background=background)
    return status()


def switch_captions(mid: str, on: bool, *, background: bool = True) -> dict:
    """Captions on or off for one reel. Off only hides the copy with captions: switched on again, it is there at once."""
    m = get(mid)
    if not m.get("cut"):
        raise ReelProblem("Cut the reel first.")
    if m["status"] in ("working", "waiting"):
        raise ReelProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
    _update(mid, captioned=on)
    there = m["cut"].get("drawn") and _with_captions(root() / m["cut"]["file"]).is_file()
    return draw_captions(mid, background=background) if on and not there else status()


def caption_file(mid: str, screen: bool = False) -> tuple[str, str]:
    """The captions, or the short Hinglish texts, as a subtitle file any editing program opens: (text, name)."""
    m = get(mid)
    lines = [c for c in (m.get("cut") or {}).get("screen" if screen else "captions") or [] if c["text"]]
    if not lines:
        raise ReelProblem("This reel has no texts like that.")
    return video.srt(lines), f"{Path(m['cut']['file']).stem} ({'on-screen text' if screen else 'captions'}).srt"


def _draw_captions(mid: str) -> None:
    from . import captions
    m = get(mid)
    f, d = watch(mid), _work(f"captions/{mid}")
    try:
        lines = [c for c in m["cut"]["captions"] if c["text"]]
        captions.burn(f, video.srt(lines), _with_captions(f), d, "reel", at=[video.when(c) for c in lines],
                      screen=[c for c in m["cut"].get("screen") or [] if c["text"]])
    except captions.CaptionProblem as e:
        raise ReelProblem(str(e))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    _update(mid, status="ready", message="", cut={**m["cut"], "drawn": True, "v": uuid.uuid4().hex[:6]})      # a new address, so a browser never shows the copy from before


def _place(s: dict, m: dict) -> Path:
    """Saved Reels/<guest>/<name>.mp4. Another reel's file is never written over."""
    d, name = saved_dir() / cc.clean_name(s["guest"] or UNNAMED), cc.clean_name(m["name"])
    taken = {o["cut"]["file"] for x in load()["sources"] for o in x["moments"] if o.get("cut") and o["id"] != m["id"]}
    n, f = 2, d / f"{name}.mp4"
    while str(f.relative_to(root())).replace("\\", "/") in taken:
        f, n = d / f"{name} ({n}).mp4", n + 1
    return f


def _beside(s: dict, m: dict) -> None:
    """For whoever edits it: the hooks, the learning and the words, in a text file with the same name."""
    host, guest = cc.host(), s["guest"] or "Guest"
    lines = [m["name"], "", *([f"What it talks about: {m['brief']}", ""] if m.get("brief") else []), f"Takeaway: {m['takeaway']}", "", "Text for the first seconds, strongest first:"]
    lines += [f"{i}. {h['text']}" + (f"\n   English: {h['english']}" if h["english"] else "") for i, h in enumerate(m["hooks"], 1)]
    lines += ["", "What is said (the time is where it is in the full video):"] + [f"[{cc._clock(x['at'])}] {host if x['who'] == 'host' else guest}: {x['text']}" for x in m["said"]]
    over = [c for c in m["cut"].get("screen") or [] if c["text"]]
    if over:
        lines += ["", "Text for the screen, where another language is spoken (the time is where it is in the reel):"] + [f"[{cc._clock(c['start'])} to {cc._clock(c['end'])}] {c['text']}" for c in over]
    f = root() / m["cut"]["file"]
    f.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    f.with_suffix(".srt").write_text(video.srt([c for c in m["cut"].get("captions") or [] if c["text"]]), encoding="utf-8")


def _delete(rel: str) -> None:
    f = root() / rel
    for x in (f, f.with_suffix(".txt"), f.with_suffix(".srt"), _with_captions(f)):
        cc._when_free(lambda x=x: x.unlink(missing_ok=True))
    if f.parent != saved_dir() and f.parent.is_dir() and not any(f.parent.iterdir()):
        f.parent.rmdir()


# ------------------------------------------------------------------ 3. changing a cut

KEPT = ("name", "shape", "ends_on", "brief", "takeaway", "why", "opens", "opens_why", "parts", "seconds", "react", "guest_talks", "hooks", "said")


def change(mid: str, direction: str, *, background: bool = True) -> dict:
    """The team says what should be different. A reel that was cut is cut again."""
    direction = _line(direction, 500)
    if not direction:
        raise ReelProblem("Say what should be different.")
    m = get(mid)
    _note(f"Asked for this change to a reel: {direction}", m["name"])
    _enter(CUT, mid, "Claude is changing the cut…", lambda x: _change(x, direction), background=background)
    return status()


def _change(mid: str, direction: str) -> None:
    st = load()
    s, m = _source_of(st, mid), _find(st, mid)
    said, d = _lines(s["id"]), _folder(f"{s['id']}/change")
    a, b = min(p["start"] for p in m["parts"]), max(p["end"] for p in m["parts"])
    (d / "transcript.txt").write_text(_text(said), encoding="utf-8")
    (d / "now.json").write_text(json.dumps({**{k: m.get(k, "") for k in ("name", "shape", "brief", "takeaway", "why", "score", "opens", "opens_why", "hooks")}, "seconds": m["seconds"],
                                            "parts": [{"who": p["who"], "from": cc._clock(p["start"]), "to": cc._clock(p["end"]), "first": p["first"], "last": p["last"], "words": x["text"]} for p, x in zip(m["parts"], m["said"])],
                                            "guest_talks": [{"from": cc._clock(x), "to": cc._clock(y)} for x, y in m["guest_talks"]], "around": f"{cc._clock(a)}-{cc._clock(b)}"}, ensure_ascii=False, indent=1), encoding="utf-8")
    text = prompts.CHANGE.format(host=cc.host(), asked=direction, learned=_learned())
    raw = cc._json(cc._ask(d, text))
    good, bad = check_moments(raw, said, longest=180)
    if not good:
        raw = cc._json(cc._ask(d, text + "\n\nAn earlier answer was refused for this, so avoid it:\n" + "\n".join(f"- {x}" for x in bad or ["it had no moment"])))
        good, bad = check_moments(raw, said, longest=180)
    if not good:
        raise ReelProblem("That change didn't work out: the words it needs aren't said there. The cut is as it was.")
    _new_cut(mid, {k: good[0][k] for k in KEPT}, _line(raw.get("note"), 300))


def _new_cut(mid: str, to: dict, note: str = "") -> None:
    """Put a changed cut in place, keep the one before it, and cut the video again if there was one."""
    m = get(mid)
    same = m["parts"] == to.get("parts", m["parts"])
    m = _update(mid, **to, before={k: m.get(k) for k in KEPT})
    if not same and any(not p["sure"] for p in m["parts"]):
        _heard(_source_of(load(), mid)["id"], mid).unlink(missing_ok=True)
    if m.get("cut") and not same:
        _cut(mid)
    elif m.get("cut"):                                   # only its words changed
        _beside(_source_of(load(), mid), m)
    _update(mid, status="ready", message=note, trouble=False)


def nudge(mid: str, edge: str, by: float, *, background: bool = True) -> dict:
    """The start or the end a little earlier or later, to the next word."""
    if edge not in ("start", "end") or not 0.2 <= abs(by) <= 5:
        raise ReelProblem("Choose the start or the end, and up to 5 seconds.")
    st = load()
    s, m = _source_of(st, mid), _find(st, mid)
    words = words_of(_lines(s["id"]))
    parts = [dict(p) for p in m["parts"]]
    p = parts[0 if edge == "start" else -1]
    at = p[edge] + by
    w = min((w for w in words if (w[edge] - p[edge]) * by > 0), key=lambda w: abs(w[edge] - at), default=None)
    if not w or abs(w[edge] - at) > max(4, abs(by)):
        raise ReelProblem("Nothing is said there.")
    p.update({edge: round(w[edge], 2), "hand": True, "sure": p["sure"] and w["sure"]})
    seconds = round(sum(x["end"] - x["start"] for x in parts), 1)
    if p["end"] - p["start"] < 1 or seconds < 5:
        raise ReelProblem("Then nothing would be left of it.")
    to = {"parts": parts, "seconds": seconds, "said": _said(parts, words)}
    _enter(CUT, mid, "Moving the cut…", lambda x: _new_cut(x, to), background=background)
    return status()


def undo(mid: str, *, background: bool = True) -> dict:
    was = get(mid).get("before")
    if not was:
        raise ReelProblem("There is no cut before this one.")
    _note("Went back to the cut before the last change", get(mid)["name"])
    _enter(CUT, mid, "Going back to the cut before…", lambda x: _new_cut(x, was), background=background)
    return status()


def reactions(mid: str, on: bool, *, background: bool = True) -> dict:
    m = get(mid)
    if m["status"] in ("working", "waiting"):
        raise ReelProblem("It is still busy with this one. Wait for it to finish, or press Stop.")
    if m["reactions"] != on:
        _update(mid, reactions=on)
        _note(f"{'Wanted' if on else 'Took out'} the shots of {cc.host()} listening", m["name"])
        if m.get("cut"):
            _enter(CUT, mid, "Cutting it again…", _cut, background=background)
    return status()


# ------------------------------------------------------------------ the rest of the page

def drop(mid: str, back: bool = False) -> dict:
    m = _update(mid, dropped=not back, weak=False)
    _note(f"{'Brought back' if back else 'Passed over'} this moment: {m['name']} ({m['takeaway']})", m["name"])
    return status()


def set_guest(sid: str, name: str) -> dict:
    """Also moves what is saved under the old name."""
    name = cc.clean_name(name)
    with _lock:
        if any(m["status"] in ("working", "waiting") for m in get(sid)["moments"]):
            raise ReelProblem("A reel of this guest is being cut. Change the name when it has finished.")
        _update(sid, guest=name)
        for m in get(sid)["moments"]:
            if m.get("cut") and (root() / m["cut"]["file"]).is_file():
                old, dest = root() / m["cut"]["file"], _place(get(sid), m)
                if old == dest:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                cc._when_free(lambda: shutil.move(str(old), dest))
                if _with_captions(old).is_file():
                    shutil.move(str(_with_captions(old)), _with_captions(dest))
                _delete(str(old.relative_to(root())))
                _beside(get(sid), _update(m["id"], cut={**m["cut"], "file": str(dest.relative_to(root())).replace("\\", "/")}))
    return status()


def downloaded(mid: str, drawn: bool = False) -> tuple[Path, str]:
    m, f = get(mid), watch(mid, drawn)
    if not m.get("taken"):
        _update(mid, taken=True)
        _note(f"Downloaded this reel: {m['name']} ({m['seconds']:.0f} seconds, opens with the {m['opens']})", m["name"])
    return f, f.name


def watch(mid: str, drawn: bool = False) -> Path:
    m = get(mid)
    f = root() / m["cut"]["file"] if m.get("cut") else None
    f = _with_captions(f) if f and drawn else f
    if not f or not f.is_file():
        raise ReelProblem("That reel isn't there any more. Cut it again.")
    return f


def free_space(sid: str) -> dict:
    """Delete the downloaded recording. The original is on Drive, and comes again when something is cut."""
    with _lock:
        s = get(sid)
        if any(x["status"] in ("working", "waiting") for x in (s, *s["moments"])):
            raise ReelProblem("It is being used right now. Try again when it has finished.")
        for f in _work(sid).glob("video.*"):
            cc._when_free(f.unlink)
    return status()


def remove(sid: str) -> dict:
    """A podcast off the page. The reels that were cut stay in Saved Reels."""
    with _lock:
        st = load()
        s = next((s for s in st["sources"] if s["id"] == sid), None)
        if not s:
            raise ReelProblem("That isn't on the page any more.")
        if any(x["status"] in ("working", "waiting") for x in (s, *s["moments"])):
            raise ReelProblem("It is still busy with this one. Press Stop first.")
        st["sources"].remove(s)
        save(st)
    shutil.rmtree(_work(sid), ignore_errors=True)
    return status()


def status() -> dict:
    from . import clip_covers_stills as stills
    st = load()
    for s in st["sources"]:
        s["bytes"] = sum(f.stat().st_size for f in (root() / "work" / s["id"]).glob("video.*")) if s["kind"] == "drive" else 0
        s["whole"] = s["seconds"] > PART_S
        for m in s["moments"]:
            m["undo"] = bool(m.pop("before", None))
            for k in ("react", "guest_talks"):
                m.pop(k, None)
            if m.get("cut") and not (root() / m["cut"]["file"]).is_file():
                m["cut"] = None
    busy = {k: bool(_lanes[v]["at"] or _lanes[v]["queue"]) for k, v in (("read", READ), ("cut", CUT))}
    return {"host": cc.host(), "sources": st["sources"], "busy": any(busy.values()), "stopping": {"read": busy["read"] and stopping.asked(READ), "cut": busy["cut"] and stopping.asked(CUT)},
            "unnamed": UNNAMED, "saved": str(saved_dir()), "captions": st.get("captions") is True, "knows_host": _knows(cc.host(), stills)}


def _knows(host: str, stills) -> bool:
    return (cc.root() / "Faces" / f"{host}.json").is_file()


def episodes() -> list[dict]:
    from . import crossep
    here = {s["video"] for s in load()["sources"] if s["kind"] == "episode"}
    return [{"id": e["episode_id"], "guest": e["guest"] or e["episode_id"]} for e in crossep.episodes() if e["can_find"] and e["can_cut"] and e["episode_id"] not in here]
