"""The Reels Cutter's video: the kept pieces of a recording as one raw vertical video (1080x1920).

Raw means: the speaker is kept in the picture and nothing else is done. No captions, titles, music or end card, the sound as it was recorded, the recording's own frame rate. An editor takes it from there.
Shashank, 2027-01-01, on the first test: "the frames cut abruptly, and it is pretty obvious that there was a cut made. And the reel ended on a rather blank note". So where two pieces of the same camera meet,
the next one is framed closer (hide_joins), as if a second camera had taken over, unless a reaction covers the spot; and the last piece stays a moment after its last word.
Shashank, 2027-01-01: "a few shots of Himeesh's reaction to what he has said": where the recording doesn't show him listening, a silent shot of him listening from the same talk is laid over the guest's words.
The framing is that of the show's reels (reel_style.py): every camera shot is cropped around the face in it, and two people side by side stand above each other."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import gpu, stopping
from . import reel_style as rs

W, H = rs.W, rs.H
SURE = ((-0.25, 0.04), (-0.04, 0.35))    # where the quietest point is looked for around a start and an end, when each word's own time is known
ROUGH = ((-0.8, 0.5), (-0.5, 0.8))       # and when only the times of whole lines are
LEAD = 0.1                               # s before the first word of the reel
REST = 1.1                               # s the picture stays after its last word, when nobody speaks there
STAY = 0.8                               # s every picture stays at least
SHIFT = 0.9                              # s the picture may change apart from the sound for that
START = 3.0                              # s: the reel's first seconds,
DEAD = 0.8                               # in which no silence this long stays
HOLD = 0.5                               # s the last picture may stand still when the camera changes that shortly before the end
AWAY = (0.03, 0.07)                      # share of the picture's width a face may be off the middle before the window follows it: a close-up, a small face
CLOSER = 1.2                             # how much closer the picture gets to hide a join
FADE = 0.03                              # s: no click where two pieces meet


class VideoProblem(Exception):
    pass


def probe(video: Path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate:stream_side_data=rotation:format=duration", "-of", "json", str(video)],
                       capture_output=True, text=True, timeout=120)
    d = json.loads(p.stdout or "{}")
    v = next((s for s in d.get("streams") or [] if s.get("codec_type") == "video" and s.get("width")), {})
    a, _, b = str(v.get("avg_frame_rate") or "").partition("/")
    rate = f"{a}/{b or 1}" if a.isdigit() and int(a) and (b or "1").isdigit() and int(b or 1) and 10 <= int(a) / int(b or 1) <= 120 else "30/1"
    return {"w": int(v.get("width") or 0), "h": int(v.get("height") or 0), "rate": rate, "dur": float((d.get("format") or {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams") or [])}


def quiet_point(video: Path, t: float, reach: tuple[float, float]) -> float:
    """The quietest moment near t, so that no word is cut in half. The nearer one wins when two are about as quiet."""
    import numpy as np
    a = max(0.0, t + reach[0])
    p = stopping.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{t + reach[1] - a:.3f}", "-i", str(video), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True)
    x = np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768
    step, wide = 80, 480                                 # every 10 ms, 60 ms long
    at = range(0, len(x) - wide, step)
    if not len(at):
        return max(0.0, t)
    loud = np.array([10 * np.log10(float((x[i:i + wide] ** 2).mean()) + 1e-7) for i in at])
    when = a + (np.arange(len(at)) * step + wide / 2) / 8000
    return round(float(when[int((loud + 12 * np.abs(when - t)).argmin())]), 3)


def snapped(video: Path, parts: list[dict], length: float) -> list[tuple[float, float]]:
    """The pieces as they are cut. "room" on the last one: how long nobody speaks after it."""
    out: list[tuple[float, float]] = []
    for k, p in enumerate(parts):
        first, last = SURE if p.get("sure") else ROUGH
        a, b = quiet_point(video, p["start"], first), min(quiet_point(video, p["end"], last), length)
        if b - a < 0.3:
            a, b = p["start"], min(p["end"], length)
        if k == 0:
            a = max(0.0, a - LEAD)
        if k == len(parts) - 1:
            b = min(max(b, p["end"] + min(REST, p.get("room", 0.0))), length)
        if b - a < 0.3:
            continue
        if out and 0 <= a - out[-1][1] < 0.05:           # one piece after all
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def silences(video: Path, start: float, length: float, least: float) -> list[tuple[float, float]]:
    """Where nothing is heard for at least this many seconds."""
    p = stopping.run(["ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(video), "-vn", "-af", f"silencedetect=-32dB:d={least}", "-f", "null", "-"],
                     capture_output=True, text=True, errors="replace")
    a, b = ([start + float(x) for x in re.findall(rf"silence_{w}:\s*(-?[\d.]+)", p.stderr)] for w in ("start", "end"))
    return list(zip(a, b))


def no_dead_start(video: Path, spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The reel's first seconds without a long silence: a viewer is gone by then. It is measured in the sound, because Whisper stretches a word over the pause before it.
    (Sharry Mann's church reel stood still for 1.2 s after "जब हम", and the next word was said to last 1.6 s.)"""
    a, b = spans[0]
    for x, y in silences(video, a, min(START + 2, b - a), DEAD):
        if a + 0.3 < x < a + START and b - y > 1:
            return [(a, round(x + 0.15, 3)), (round(y - 0.1, 3), b), *spans[1:]]
    return spans


def _ffmpeg(args: list, cwd: Path, what: str) -> None:
    p = stopping.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)], capture_output=True, cwd=cwd)
    if p.returncode:
        raise VideoProblem(f"{what} {p.stderr.decode('utf-8', 'replace').strip()[-300:]}")


def changes(video: Path, start: float = 0.0, length: float | None = None) -> list[float]:
    """Every moment where the camera changes. (reel_style.shot_changes leaves out the second of two quick ones, and a crop then misses a face for some frames.)"""
    start = max(0.0, start)
    p = stopping.run(["ffmpeg", "-nostdin", "-hide_banner", *(["-ss", f"{start:.3f}", "-t", f"{length:.3f}"] if length else []), "-i", str(video), "-an", "-vf",
                      "scale=320:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"], capture_output=True, text=True, errors="replace")
    out, was = [], -9.0
    for x in (float(x) + (start if length else 0.0) for x in re.findall(r"pts_time:\s*([\d.]+)", p.stderr)):
        if x - was > 0.13:                               # a soft change is several frames in a row
            out.append(round(x, 4))
        was = x
    return out


def smooth(video: Path, spans: list[tuple[float, float]]) -> list[float]:
    """For each place where two pieces meet: by how much the picture changes later (or earlier, below 0) than the sound. Where the recording changes its camera just before or after
    such a place, another picture would flash up for some frames. As an editor does, the picture then changes a little apart from the sound, so that every shot stays at least STAY."""
    out = []
    for (_, b), (a, _) in zip(spans, spans[1:]):
        before, after = [x - b for x in changes(video, b - 2, 4)], [x - a for x in changes(video, a - 2, 4)]
        best, got = -1.0, 0.0
        for k in range(0, int(SHIFT / 0.04) + 1):
            for d in ((k * 0.04, -k * 0.04) if k else (0.0,)):
                last = d - max([x for x in before if x < d - 0.001], default=-2.0)
                first = min([x for x in after if x > d + 0.001], default=2.0) - d
                good = min(last, first, STAY)
                if good > best + 0.001:
                    best, got = good, d
        out.append(round(got, 3))
    return out


def ending(video: Path, span: tuple[float, float], said: float) -> tuple[tuple[float, float], float]:
    """The last piece without a picture that flashes up at its very end, and for how long its last picture stands still. said: where its last word ends."""
    a, b = span
    new = [c for c in changes(video, b - STAY, STAY) if c > a + STAY]
    late = next((c for c in new if c > said), None)
    if late:                                             # nobody speaks any more: the reel is over when the camera changes
        b = late - 0.02
    early = next((c for c in new if c < b), None)        # in the middle of the last word
    return (a, b), round(b - early + 0.02, 3) if early and b - early <= HOLD else 0.0


def join(video: Path, spans: list[tuple[float, float]], info: dict, dest: Path, shifts: list[float] | None = None, hold: float = 0.0) -> None:
    """The pieces one after the other, in the picture's own shape. shifts: see smooth. hold: for how many seconds the last picture stands still, instead of what the recording shows there."""
    args, fl, move = [], [], [0.0, *(shifts or [0.0] * (len(spans) - 1)), 0.0]
    for i, (a, b) in enumerate(spans):
        va, vb = a + move[i], b + move[i + 1]
        at, n = max(0.0, min(a, va) - 0.2), b - a
        args += ["-ss", f"{at:.3f}", "-t", f"{max(b, vb) - at + 0.5:.3f}", "-i", video]
        still = hold if i == len(spans) - 1 else 0.0
        stays = f",tpad=stop_mode=clone:stop_duration={still:.3f}" if still else ""
        fl.append(f"[{i}:v:0]fps={info['rate']},trim=start={va - at:.3f}:duration={vb - va - still:.3f},setpts=PTS-STARTPTS{stays},setsar=1,format=yuv420p[v{i}]")
        fl.append(f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,atrim=start={a - at:.3f}:duration={n:.3f},asetpts=PTS-STARTPTS,afade=t=in:d={FADE},afade=t=out:st={max(0, n - FADE):.3f}:d={FADE}[a{i}]")
    fl += ["".join(f"[{k}{i}]" for i in range(len(spans))) + f"concat=n={len(spans)}:v={int(k == 'v')}:a={int(k == 'a')}[{k}]" for k in ("v", "a")]
    _ffmpeg([*args, "-filter_complex", ";".join(fl), "-map", "[v]", "-map", "[a]", *gpu.h264("veryfast", 12), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", dest], dest.parent, "The pieces couldn't be cut out.")


def _faces(video: Path, d: Path, gap: float, start: float = 0.0, length: float | None = None) -> list[tuple[float, list[dict]]] | None:
    """Who is in the picture, every gap seconds: [(second, [{cx, cy, s, who}])], as shares of the picture. who: host, guest (surely not the host) or "". None when this computer can't tell."""
    from . import clip_covers as cc
    from . import clip_covers_stills as stills
    if not stills.works():
        return None
    from PIL import Image
    d.mkdir(parents=True, exist_ok=True)
    eyes, host, out = stills._Eyes(), stills._memory().get(cc.host()), []
    for t, f in stills._pull(video, d, gap, False, start, length):
        stopping.check()
        with Image.open(f) as im:
            found = eyes.faces(im)
        some = []
        for x in found:
            bx, by, bw, bh = x["box"]
            like = None if host is None else stills._like([x], host)
            some.append({"cx": bx + bw / 2, "cy": by + bh / 2, "s": bh, "who": "" if like is None else "host" if like >= stills.SAME else "guest" if like < stills.OTHER else ""})
        out.append((t, [x for x in some if x["s"] >= 0.55 * max(y["s"] for y in some) and x["s"] > 0.06]))
        f.unlink(missing_ok=True)
    return out


def shots(video: Path, joins: list[float], length: float, work: Path) -> list[rs.Shot]:
    """Every camera shot with the faces in it. Where two pieces meet, a new one begins: the speaker has moved meanwhile."""
    at = [t for t in joins if 0.1 < t < length - 0.1]
    at += [t for t in changes(video) if 0.1 < t < length - 0.1 and all(abs(t - j) > 0.07 for j in at)]
    bounds = [0.0, *sorted(at), length]
    seen = _faces(video, work / "faces", 0.4)
    out = []
    for a, b in zip(bounds, bounds[1:]):
        stopping.check()
        some = [f for t, f in seen or [] if a + 0.03 <= t < b - 0.03]
        if seen is not None and not some and b - a > 0.1:    # shorter than the time between two looks
            some = [f for _, f in _faces(video, work / "faces", 1.0, (a + b) / 2 - 0.02, 0.1) or []]
        out.append(rs.read_shot(video, a, b, work) if seen is None else read(a, b, some))
        if seen is None:
            out[-1].who = ""
        elif out[-1].kind == "single":
            out[-1].path = follow([(t, f) for t, f in seen if a + 0.03 <= t < b - 0.03], out[-1].who, a, b)
    return steady(out)


def follow(seen: list[tuple[float, list[dict]]], who: str, a: float, b: float) -> list[tuple[float, float]]:
    """Where the window goes when somebody moves about within one shot: [(second, middle of the picture)], empty when it can stay. It stands still, goes over to the new place at once and stands still
    again, as a camera operator does. (Sharry Mann, 2027-01-01: he leaned aside, and half his face was outside.)"""
    half = 9 / 16 * 9 / 16 / 2                           # of the window, as a share of a 16:9 picture's width
    big = sorted(max(f["s"] for f in fs) for _, fs in seen if fs)
    big = big[len(big) // 2] if big else 0.0
    off = min(AWAY[1], max(AWAY[0], half - 0.21 * big))       # as long as the whole face (0.21: half its width, from its height) is inside, the window stands still: each move slides the background
    at = [(t, max(some, key=lambda f: f["s"])["cx"]) for t, fs in seen if (some := [f for f in fs if f["who"] in (who, "")] or ([] if who else fs))]
    stays: list[list[tuple[float, float]]] = []
    for t, x in at:
        xs = [y for _, y in stays[-1]] + [x] if stays else [x]
        if stays and max(xs) - min(xs) <= 2 * off:
            stays[-1].append((t, x))
        else:
            stays.append([(t, x)])
    middle = lambda s: (min(x for _, x in s) + max(x for _, x in s)) / 2  # noqa: E731
    kept: list[list[tuple[float, float]]] = []
    for k, s in enumerate(stays):
        if kept and k < len(stays) - 1 and s[-1][0] - s[0][0] < 0.7 and abs(middle(s) - middle(kept[-1])) < half - 0.21 * big and abs(middle(stays[k + 1]) - middle(kept[-1])) <= 2 * off:
            continue                                     # there and back at once, and the face stays in the picture
        if kept and k == len(stays) - 1 and b - s[0][0] < 1.2 and abs(middle(s) - middle(kept[-1])) < half - 0.12 * big:
            continue                                     # the camera changes in a moment anyway
        if kept and abs(middle(s) - middle(kept[-1])) <= off:        # nearly the same place
            kept[-1] = kept[-1] + s
        else:
            kept.append(s)
    if len(kept) < 2:                                    # halfway between the two ends, so neither is at the edge
        usual = sorted(x for _, x in at)[len(at) // 2] if at else 0.0
        return [(a, middle(kept[0])), (b, middle(kept[0]))] if kept and abs(middle(kept[0]) - usual) > 0.02 else []
    out = [(a, middle(kept[0]))]
    for was, s in zip(kept, kept[1:]):
        gone, there = was[-1][0], s[0][0]
        if there - gone < MOVE:
            gone, there = max(out[-1][0], there - MOVE), there
        out += [(gone, middle(was)), (there, middle(s))]
    return [*out, (b, middle(kept[-1]))]


def read(a: float, b: float, seen: list[list[dict]]) -> rs.Shot:
    """What one camera shot shows: one person, two side by side, or nobody."""
    sh = rs.Shot(a, b, "none")
    sh.who = ""
    some = [fs for fs in seen if fs]
    if not some:
        return sh
    middle = lambda xs: sorted(xs)[len(xs) // 2]  # noqa: E731
    two = [sorted(sorted(fs, key=lambda f: -f["s"])[:2], key=lambda f: f["cx"]) for fs in some if len(fs) >= 2]
    two = [fs for fs in two if fs[1]["cx"] - fs[0]["cx"] > 0.25]
    if len(two) * 2 > len(some):
        sh.kind, sh.who = "pair", "both"
        sh.people = [{k: middle([fs[i][k] for fs in two]) for k in ("cx", "cy", "s")} for i in (0, 1)]
        return sh
    best = [max(fs, key=lambda f: f["s"]) for fs in some]
    sh.kind = "single"
    sh.cx, sh.cy, sh.s = (middle([f[k] for f in best]) for k in ("cx", "cy", "s"))
    names = [f["who"] for f in best if f["who"]]
    sh.who = max(set(names), key=names.count) if names else ""
    return sh


def steady(found: list[rs.Shot]) -> list[rs.Shot]:
    """The same camera gives the same picture each time it comes back, and a moment without a face keeps the last one's place."""
    for i, s in enumerate(found):
        if s.kind == "single":
            was = next((o for o in reversed(found[:i]) if o.kind == "single" and abs(o.cx - s.cx) < 0.04 and abs(o.cy - s.cy) < 0.06 and abs(o.s - s.s) < 0.08), None)
            if was:
                s.cx, s.cy = was.cx, was.cy
        elif s.kind == "none" and s.end - s.start < 1 and i and found[i - 1].kind == "single":
            s.kind, s.cx, s.cy, s.who = "single", found[i - 1].cx, found[i - 1].cy, found[i - 1].who
    return found


def hide_joins(found: list[rs.Shot], joins: list[float], covered: list[float]) -> list[float]:
    """Where two pieces meet and the camera didn't change, the same person jumps. From there the picture is closer, until the next real change of camera or the next such place.
    covered: where a reaction begins. Returns the places that were hidden this way."""
    done, closer = [], False
    for was, s in zip(found, found[1:]):
        same = was.kind == s.kind == "single" and (was.who == s.who or not was.who or not s.who) and abs(was.cx - s.cx) < 0.12 and abs(was.s - s.s) < 0.12
        if not same:
            closer = False
        elif any(abs(s.start - j) < 0.05 for j in joins) and not any(c - 0.05 <= s.start <= c + REACT for c in covered):
            closer = not closer
            done.append(s.start)
        s.closer = closer
    return done


# ------------------------------------------------------------------ the host listening

REACT = 2.0              # s: how long he is seen
LEAST = 1.2              # s: and at least, where the recording shows him no longer
MOVE = 0.45              # s the window takes to go over to somebody who moved
APART = 7.0              # s between two
MOST = 3


def spots(parts: list[dict], spans: list[tuple[float, float]], react: list[float], found: list[rs.Shot]) -> list[float]:
    """Where in the reel the host is shown listening: where two pieces of the guest meet, which also hides the jump, and right after the lines Claude named. Only while the guest speaks, and not where he is in the picture already."""
    length = sum(b - a for a, b in spans)
    guest, joins, lines, t, was = [], [], [], 0.0, None
    for a, b in spans:
        who = next((p["who"] for p in parts if p["start"] - 1 <= (a + b) / 2 <= p["end"] + 1), "")
        if who == "guest":
            guest.append((t, t + b - a))
            if was == "guest":
                joins.append(t - 0.7)
                guest[-2:] = [(guest[-2][0], guest[-1][1])]
            lines += [t + x - a + 0.1 for x in react if a < x <= b]
        was, t = who, t + b - a
    seen = [(s.start, s.end) for s in found if s.who in ("host", "both")]
    out: list[float] = []
    for x in joins + lines:
        if len(out) < min(MOST, max(1, round(length / 12))) and any(a + 2.5 <= x and x + REACT <= b - 0.3 for a, b in guest) and x + REACT <= length - 2.5 \
                and all(abs(x - y) >= APART for y in out) and all(x + REACT + 1.5 <= a or x >= b + 1.5 for a, b in seen):
            out.append(round(x, 3))
    return sorted(out)


def listening(video: Path, stretches: list[tuple[float, float]], near: float, n: int, work: Path, used: list[tuple[float, float]] = ()) -> list[dict]:
    """Shots of the host alone in the picture while only the guest speaks, the nearest in time first: [{at, len, cx, cy}]. His real pictures from this talk, silent. used: what the reel shows already.
    Where he is never alone, a shot of both is taken, with the window on him only."""
    out: list[dict] = []
    both: list[dict] = []
    todo, looked = sorted(stretches, key=lambda x: abs((x[0] + x[1]) / 2 - near)), 0.0
    for a, b in todo:
        if len(out) >= n or looked > 240:                # not through the whole podcast for two seconds
            break
        b = min(b, a + 90)
        looked += b - a
        seen = [*(_faces(video, work / "listening", 0.4, a, b - a) or []), (1e9, [])]
        for alone, to in ((True, out), (False, both)):
            run: list = []
            for t, fs in seen:
                him = next((f for f in fs if f["who"] == "host"), None)
                ok = him and (len(fs) == 1 if alone else len(fs) > 1 and all(f is him or abs(f["cx"] - him["cx"]) > 0.25 for f in fs))
                if ok and (not run or (t - run[-1][0] < 0.7 and abs(him["cx"] - run[-1][1]["cx"]) < 0.08)):
                    run.append((t, him))
                    continue
                if run and run[-1][0] - run[0][0] >= LEAST - 0.45:
                    mid = sorted(f["cx"] for _, f in run)[len(run) // 2], sorted(f["cy"] for _, f in run)[len(run) // 2]
                    x, y = run[0][0], run[-1][0]         # the camera shot goes on a little before and after these looks
                    turns = changes(video, x - 0.5, y - x + 1)
                    x, y = max([c for c in turns if c <= x], default=x) + 0.06, min([c for c in turns if c > y], default=y) - 0.06
                    long = min(REACT, y - x)
                    begin = round((x + y - long) / 2, 3)
                    if long >= LEAST and all(begin + long <= c or begin >= d for c, d in used):
                        to.append({"at": begin, "len": round(long, 3), "cx": mid[0], "cy": mid[1]})
                run = [(t, him)] if ok else []
    return (out + both)[:n]


def _over_time(values: list[tuple[float, int]], half: float) -> str:
    """An FFmpeg expression for a number that jumps: [(until this second, the number)]."""
    out = str(values[-1][1])
    for until, v in reversed(values[:-1]):
        out = f"if(lt(t,{until - half:.4f}),{v},{out})"
    return out


def _box(crop: str) -> tuple[int, int, int, int]:
    return tuple(int(x) for x in crop.removeprefix("crop=").split(":"))


def framing(found: list[rs.Shot], sw: int, sh: int, rate: str, heard: list[dict] | None = None, first: str = "") -> str:
    """One filter for the whole reel: the window moves to the next face exactly on the frame where the picture changes, so sound and picture can't drift apart.
    heard: the host listening, [{to: second in the reel, cx, cy}], each its own input. first: what cleans those, as the rest was cleaned already."""
    a, _, b = rate.partition("/")
    half = 0.5 * int(b) / int(a)                         # s: half a frame, so rounding never moves a change to the next frame
    one = [(s.end, _box(rs._crop_single(sw, sh, s.cx, s.cy, 1.0, 9 / 16))) for s in found]

    def moves(zoom: float) -> str:
        """What is added to the window's left edge while it follows somebody."""
        out = ""
        for s in found:
            path, to = getattr(s, "path", None) or [], lambda x: _box(rs._crop_single(sw, sh, x, s.cy, zoom, 9 / 16))[2]  # noqa: B023
            for (t, x), (u, y) in zip(path, path[1:]):
                d, e = to(x) - to(s.cx), to(y) - to(s.cx)
                if u - t > 0.001 and (d or e):
                    out += f"+gte(t,{t - half:.4f})*lt(t,{u - half:.4f})*({d}+{e - d}*(t-{t - half:.4f})/{u - t:.4f})"
        return out
    w, h = one[0][1][:2]
    crop = lambda boxes, n, add="": f"crop={boxes[0][1][0]}:{boxes[0][1][1]}:'{_over_time([(t, x[2]) for t, x in boxes], half)}{add}':'{_over_time([(t, x[3]) for t, x in boxes], half)}',scale={W}:{n}:flags=lanczos,setsar=1"  # noqa: E731
    pairs = [s for s in found if s.kind == "pair"]
    over, last = "", "main" if heard else "v"
    for k, x in enumerate(heard or []):
        out = "v" if k == len(heard) - 1 else f"m{k}"
        over += (f";[{k + 1}:v]{first}fps={rate},{rs._crop_single(sw, sh, x['cx'], x['cy'], 1.0, 9 / 16)},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p,trim=duration={x.get('len', REACT):.3f},setpts=PTS-STARTPTS+{x['to']:.4f}/TB[h{k}]"
                 f";[{last if k else 'main'}][h{k}]overlay=0:0:eof_action=pass:enable='between(t,{x['to'] - half:.4f},{x['to'] + x.get('len', REACT) - half:.4f})',format=yuv420p[{out}]")
        last = out
    name = "main" if heard else "v"
    near = [s for s in found if getattr(s, "closer", False)]
    start = "[0:v]"
    if near:                                             # a crop can't change its size on the way, so the closer picture is a second one on top
        box = [(s.end, _box(rs._crop_single(sw, sh, s.cx, s.cy, CLOSER, 9 / 16))) for s in found]
        when = "+".join(f"between(t,{s.start - half:.4f},{s.end - half:.4f})" for s in near)
        over = f";[{name}0][near]overlay=0:0:enable='{when}',format=yuv420p[{name}]" + over
        start = f"[0:v]split[all][in];[in]{crop(box, H, moves(CLOSER))}[near];[all]"
        name += "0"
    if not pairs:
        return f"{start}{crop(one, H, moves(1.0))},format=yuv420p[{name}]{over}"
    halves = [[(s.end, _box(rs._crop_half(sw, sh, (s if s.kind == "pair" else pairs[0]).people[k]))) for s in found] for k in (0, 1)]
    when = "+".join(f"between(t,{s.start - half:.4f},{s.end - half:.4f})" for s in pairs)
    return (f"{start}split=3[x][y][z];[x]{crop(one, H, moves(1.0))}[one];[y]{crop(halves[0], rs.HALF)}[top];[z]{crop(halves[1], rs.HALF)}[low];"
            f"[top][low]vstack[two];[one][two]overlay=0:0:enable='{when}',format=yuv420p[{name}]{over}")


def cut(video: Path, parts: list[dict], work: Path, dest: Path, say=lambda text: None, *, react: list[float] | None = None, stretches: list[tuple[float, float]] | None = None) -> dict:
    """The pieces of this recording as one raw vertical video at dest. react: seconds of the recording after which the host may be seen listening; None: no such shots. stretches: where only the guest speaks."""
    work.mkdir(parents=True, exist_ok=True)
    info = probe(video)
    if not info["w"] or not info["h"]:
        raise VideoProblem("This file has no picture.")
    if not info["audio"]:
        raise VideoProblem("This video has no sound.")
    say("Cutting out the moment…")
    spans = snapped(video, parts, info["dur"] or 1e9)
    if not spans:
        raise VideoProblem("This moment isn't in the video: its times are after the end.")
    spans = no_dead_start(video, spans)
    spans[-1], hold = ending(video, spans[-1], parts[-1]["end"])
    wide, shifts = work / "wide.mp4", smooth(video, spans)
    join(video, spans, info, wide, shifts, hold)
    got = probe(wide)
    clean, first, heard, wanted, edges = wide, "", [], [], []
    if got["w"] > got["h"]:
        say("Finding the speaker in every shot…")
        clean, c = rs.clean_source(wide, {k: got[k] for k in ("w", "h", "dur", "audio")}, work)     # black bars and a logo burned into a corner
        got = {**got, **{k: v for k, v in probe(clean).items() if k in ("w", "h")}}
        first = (f"crop={':'.join(map(str, c['bars']))}," if c.get("bars") else "") + (f"delogo=x={c['logo'][0]}:y={c['logo'][1]}:w={c['logo'][2]}:h={c['logo'][3]}," if c.get("logo") else "")
        t = 0.0
        for (a, b), d in zip(spans, shifts):
            t += b - a
            edges.append(t + d)
        found = shots(clean, edges, got["dur"], work)
        wanted = spots(parts, spans, react, found) if react is not None else []
        if wanted and stretches:
            say("Looking for shots of the host listening…")
            heard = [{"to": to, **x} for to, x in zip(wanted, listening(video, stretches, spans[-1][1], len(wanted), work, spans))]
    else:
        found = [rs.Shot(0.0, got["dur"], "none")]       # filmed upright already
        found[0].who = ""
    stopping.check()
    say("Making it vertical…")
    hidden = hide_joins(found, edges, [x["to"] for x in heard])
    (work / "framing.txt").write_text(framing(found, got["w"], got["h"], info["rate"], heard, first), encoding="utf-8")
    a, _, b = info["rate"].partition("/")
    tmp, more = work / "raw.mp4", []
    for x in heard:
        more += ["-ss", f"{x['at']:.3f}", "-t", f"{REACT + 0.5}", "-i", video]
    _ffmpeg(["-i", clean, *more, *rs.filter_script_args("framing.txt"), "-map", "[v]", "-map", "0:a:0", *gpu.h264("fast", 16), "-g", round(int(a) / int(b)), "-c:a", "copy", "-movflags", "+faststart", tmp],
            work, "The vertical video couldn't be written.")
    done = probe(tmp)
    dest.parent.mkdir(parents=True, exist_ok=True)
    from .clip_covers import _when_free
    _when_free(lambda: tmp.replace(dest))                # the page may be playing the old one
    return {"seconds": round(done["dur"], 1), "shots": len(found), "found": sum(s.kind != "none" for s in found), "upright": info["h"] > info["w"], "small": min(info["w"], info["h"]) < 1000,
            "spans": spans, "first": found[0].who, "listening": [x["to"] for x in heard], "hidden": hidden, "unseen": round(_unseen(found, heard, done["dur"]), 1)}


def _unseen(found: list[rs.Shot], heard: list[dict], length: float) -> float:
    """The longest stretch of the reel, in seconds, in which the host isn't in the picture."""
    most, was = 0.0, 0.0
    for a, b in sorted([*((s.start, s.end) for s in found if s.who in ("host", "both")), *((x["to"], x["to"] + x.get("len", REACT)) for x in heard), (length, length)]):
        most, was = max(most, a - was), max(was, b)
    return most


# ------------------------------------------------------------------ its captions

def in_reel(words: list[dict], spans: list[tuple[float, float]]) -> list[dict]:
    """The recording's words [{start, end, text}] at their time in the reel, as captions.py wants them: [{start, end, word}]."""
    out, t = [], 0.0
    for a, b in spans:
        out += [{"start": round(max(0.0, w["start"] - a) + t, 3), "end": round(min(w["end"], b) - a + t, 3), "word": w["text"]} for w in words if a <= (w["start"] + w["end"]) / 2 < b]
        t += b - a
    return out


def cues(words: list[dict], most: int = 7) -> list[dict]:
    """Caption lines of a few words: a new one after a sentence, a pause or a comma once it is long enough."""
    out: list[list[dict]] = []
    for w in words:
        was = out[-1] if out else None
        if not was or len(was) >= most or w["start"] - was[-1]["end"] > 0.45 or was[-1]["word"][-1:] in ".?!।" or (was[-1]["word"][-1:] == "," and len(was) >= 3):
            out.append([])
        out[-1].append(w)
    for k in range(len(out) - 1, 0, -1):                 # no single word left over from the sentence before it
        if len(out[k]) == 1 and len(out[k - 1]) <= most and out[k - 1][-1]["word"][-1:] not in ".?!।" and out[k][0]["start"] - out[k - 1][-1]["end"] < 0.45:
            out[k - 1] += out.pop(k)
    return [{"start": c[0]["start"], "end": c[-1]["end"], "text": " ".join(w["word"] for w in c)} for c in out]


def srt(lines: list[dict]) -> str:
    return "\n".join(f"{k}\n{rs._srt_time(c['start'])} --> {rs._srt_time(c['end'])}\n{c['text']}\n" for k, c in enumerate(lines, 1))
