"""The Reels Cutter's video: the kept pieces of a recording as one raw vertical video (1080x1920).

Raw means: the speaker is kept in the picture and nothing else is done. No captions, titles, music or end card, the sound as it was recorded, the recording's own frame rate. An editor takes it from there.
Shashank, 2027-01-01, on the first test: "the frames cut abruptly, and it is pretty obvious that there was a cut made. And the reel ended on a rather blank note". So where two pieces of the same camera meet,
the framing changes (frames), as if a second camera had taken over, unless a reaction covers the spot; and the last piece stays a moment after its last word.
Shashank, 2027-01-01: "a few shots of Himeesh's reaction to what he has said": where the recording doesn't show him listening, a silent shot of him listening from the same talk is laid over the guest's words.
Shashank, 2027-01-01, with a finished reel of theirs (reel4_v17): "take a look at how the frames of this reel work, along with the spacing that is left out for captions in certain frames, we need to make sure it is
incorporated in the raw data ... the guest and himeesh always in the center". Measured there: the picture goes back and forth between the whole screen with a close-up, and a band (BAND) with a wider picture and black above and
below it, where the captions stand. It begins with the whole screen and ends with the band, and changes at cuts, or between two phrases when a shot is long."""
from __future__ import annotations

import copy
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
BAND = (368, 908)                        # the picture band of the show's reels: where it begins from above, and its height; black above and below, where captions stand
LOW = 0.67                               # a chin below this share of the height would be under the captions: that shot is framed a little closer and lower, or shown in the band
CLOSER = 1.2                             # how much closer the picture gets to hide a join between two bands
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
            out[-1].seen = [(t, f) for t, f in seen if a + 0.03 <= t < b - 0.03]
    return steady(out)


def follow(seen: list[tuple[float, list[dict]]], who: str, a: float, b: float, close: float = 1.0) -> list[tuple[float, float]]:
    """Where the window goes when somebody moves about within one shot: [(second, middle of the picture)], empty when it can stay. It stands still, goes over to the new place at once and stands still
    again, as a camera operator does. (Sharry Mann, 2027-01-01: he leaned aside, and half his face was outside.)"""
    half = 9 / 16 * 9 / 16 / 2 / close                           # of the window, as a share of a 16:9 picture's width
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
        if kept and k == len(stays) - 1 and b - s[0][0] < 1.2 and abs(middle(s) - middle(kept[-1])) < half - 0.21 * big:
            continue                                     # the picture changes in a moment anyway, and the whole face stays in it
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
        for i, x in enumerate(sh.people):
            names = [fs[i].get("who", "") for fs in two]
            x["who"] = max(("host", "guest"), key=names.count) if any(names) else ""
        if sh.people[0]["who"] == sh.people[1]["who"]:   # both can't be him
            sh.people[0]["who"] = sh.people[1]["who"] = ""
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


def one_each(found: list[rs.Shot], speaks: list[tuple[float, float, str]]) -> list[rs.Shot]:
    """A shot of both shows the one who speaks, in the middle, and goes over to the other when they take over. Only where nobody knows who is who, they stand above each other.
    speaks: [(from, to, host or guest)], in the reel."""
    out: list[rs.Shot] = []
    for s in found:
        if s.kind != "pair" or not all(x.get("who") for x in s.people):
            out.append(s)
            continue
        turns: list[list] = []
        for a, b, who in speaks:
            a, b = max(a, s.start), min(b, s.end)
            if b - a > STAY and not (turns and turns[-1][1] == who):
                turns.append([a, who])
        turns = turns or [[s.start, "guest"]]
        for k, (a, who) in enumerate(turns):
            him = next(x for x in s.people if x["who"] == who)
            x = rs.Shot(s.start if k == 0 else a, turns[k + 1][0] if k + 1 < len(turns) else s.end, "single", him["cx"], him["cy"], him["s"])
            x.who, x.wide = who, True
            out.append(x)
    return out


def raised(s: rs.Shot) -> float:
    """How much closer a shot fills the screen so that the chin stays above the captions: 1 when it does anyway, 0 when that would cut the hair or the face, or be too tight.
    The lowest the chin comes in this stretch counts (but one single look doesn't), not where it usually is."""
    big = [max(f, key=lambda x: x["s"]) for t, f in getattr(s, "seen", []) if f and s.start <= t < s.end]
    chins = sorted([x["cy"] + 0.55 * x["s"] for x in big], reverse=True) or [s.cy + 0.55 * s.s]
    chin = chins[1] if len(chins) > 3 else chins[0]
    top = min([x["cy"] - 0.75 * x["s"] for x in big] or [s.cy - 0.75 * s.s])
    if chin <= LOW:
        return 1.0
    close = round((1 - LOW) / max(0.01, 1 - chin) + 0.005, 2)
    return close if close <= 1.12 and top >= 1 - 1 / close - 0.01 and 9 / 16 * 9 / 16 / 2 / close > 0.23 * s.s else 0.0


SPLIT = (2.5, 4.0, 5.5)  # s one framing stays in a long shot: at least, best, at most


def frames(found: list[rs.Shot], joins: list[float], breaks: list[float], covered: list[tuple[float, float]]) -> tuple[list[rs.Shot], list[float]]:
    """Which shots fill the screen and which are in the band (s.band), with long shots divided at breaks (where a phrase begins). Where two pieces of the same camera meet, the framing always
    changes, or the person would jump; covered: where the host is seen listening, which hides that too. Returns the shots and the joins hidden this way."""
    out: list[rs.Shot] = []
    hidden: list[float] = []
    band, since, forced = False, 0.0, False

    def add(s: rs.Shot, a: float, b: float) -> None:
        x = copy.copy(s)
        x.start, x.end, x.band = a, b, band
        out.append(x)

    def free(x: float) -> bool:                          # not right beside a listening shot, but behind it is fine
        return not any(c - 1 < x < c + 0.1 or d - 0.1 < x < d + 1 for c, d in covered)

    for i, s in enumerate(found):
        only = s.kind != "pair" and (s.kind == "none" or getattr(s, "wide", False) or s.cy + 0.55 * s.s > LOW + 0.05)
        before, was = band, found[i - 1] if i else None
        jump = bool(was) and was.kind == s.kind == "single" and (was.who == s.who or not was.who or not s.who) and abs(was.cx - s.cx) < 0.12 and abs(was.s - s.s) < 0.12 \
            and any(abs(s.start - j) < 0.05 for j in joins) and not any(c - 0.05 <= s.start <= d for c, d in covered)
        if jump or (was and s.start - since >= (1.2 if forced else SPLIT[0])):
            band = not band
        if s.who == "host" and s.end - s.start < 3 and not jump:
            band = False                                 # a short look at him fills the screen
        if s.kind == "pair":
            band = False                                 # they stand above each other and fill the screen
        last = i == len(found) - 1 and s.kind == "single"
        if only or (last and was and not jump and s.end - s.start < 3.5):    # the last words stand in the band, as in the show's reels
            band = True
        if jump:
            hidden.append(s.start)
        if band != before:
            since = s.start
        forced = only                                    # it had to be the band: the next camera may fill the screen sooner
        t = s.start
        while s.kind == "single" and not only:
            lo, hi = max(since + SPLIT[0], t + 1.2), min(since + SPLIT[2], s.end - 1.5)
            if s.end - since <= SPLIT[2] or hi <= lo:
                break
            x = min((x for x in breaks if lo <= x <= hi and free(x)), key=lambda x: abs(x - since - SPLIT[1]), default=None)
            if x is None:
                x = min(max(since + SPLIT[1], lo), hi)
            if last and band and s.end - x < 4.5:
                break                                    # no going back to the whole screen just for the end
            add(s, t, x)
            band, since, t = not band, x, x
        if last and not band and s.end - t >= 3.5:       # the last words stand in the band
            x = min((x for x in breaks if max(t + 1.5, s.end - 5) <= x <= s.end - 1.8 and free(x)), key=lambda x: abs(x - s.end + 3), default=None)
            if x:
                add(s, t, x)
                band, t = True, x
        add(s, t, s.end)
    for was, s in zip([None, *out], out):                # where he lowers his head, the whole screen has no room for the captions
        if s.kind == "single" and not s.band and not raised(s):
            s.band = True
        if was and s.band and was.band and was.kind == s.kind == "single" and was.who == s.who and abs(was.cx - s.cx) < 0.12 and abs(was.s - s.s) < 0.12 and not any(c - 0.05 <= s.start <= d for c, d in covered):
            s.near = not getattr(was, "near", False)     # the same camera again: a little closer, so the picture still changes
    for s in out:                                        # the middle of where somebody is in just this stretch
        seen = [(t, f) for t, f in getattr(s, "seen", []) if s.start <= t < s.end]
        path = follow(seen, s.who, s.start, s.end, 1.0 if s.band or s.kind != "single" else raised(s) or 1.0)
        if path and s.band:
            s.cx, path = sum(x for _, x in path) / len(path), []
        elif not path and s.kind == "single" and not getattr(s, "wide", False):
            xs = [f[0]["cx"] for _, f in seen if len(f) == 1]
            s.cx = sum(xs) / len(xs) if xs else s.cx
        s.path = path
    return out, hidden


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


def head(s: rs.Shot) -> tuple[float, float]:
    """Where the hair begins and the chin ends in this stretch, as shares of the picture's height. One single look up or down doesn't count."""
    big = [max(f, key=lambda x: x["s"]) for t, f in getattr(s, "seen", []) if f and s.start <= t < s.end] if s.kind == "single" and not getattr(s, "wide", False) else []
    tops, chins = sorted(x["cy"] - 0.85 * x["s"] for x in big), sorted((x["cy"] + 0.55 * x["s"] for x in big), reverse=True)
    one = 1 if len(big) > 3 else 0
    return (tops[one], chins[one]) if big else (s.cy - 0.85 * s.s, s.cy + 0.55 * s.s)


def _banded(s: rs.Shot, sw: int, sh: int, x: float, close: float) -> str:
    """The crop for the band: the face in its upper part, but never so that the hair is cut off."""
    aspect = W / BAND[1]
    tall = min(1.0, sw / aspect / sh) / close                        # of the picture's height
    top = head(s)[0] - 0.02
    return rs._crop_single(sw, sh, x, min(s.cy, max(0.0, top) + 0.38 * tall), close, aspect)


def _window(s: rs.Shot, sw: int, sh: int) -> tuple[str, float]:
    """Which view a shot has: (full, pair or band, how close)."""
    if s.kind == "pair":
        return "pair", 1.0
    if not getattr(s, "band", False):
        return "full", (raised(s) or 1.0) if s.kind == "single" else 1.0
    wide = min(sh, sw * BAND[1] / W) * W / BAND[1] / 2 / sw          # half the band's width, as a share of the picture's
    close = max(1.0, wide / max(0.05, min(s.cx, 1 - s.cx)))          # closer, so that somebody at the side still stands in the middle
    if getattr(s, "wide", False):
        close = max(close, 0.22 / max(0.05, s.s))                    # somebody far away
    top, chin = head(s)
    most = max(1.0, 0.98 / max(0.2, chin - top))                     # the whole head stays in it, with its hair
    return "band", round(min(close * ((CLOSER if s.s < 0.4 else 1.05) if getattr(s, "near", False) else 1.0), 1.7, most), 2)


def _full(s: rs.Shot, sw: int, sh: int, x: float, close: float) -> str:
    """The crop that fills the screen; a closer one is the lower part of the picture, which brings the chin up."""
    if close <= 1:
        return rs._crop_single(sw, sh, x, s.cy, 1.0, 9 / 16)
    return rs._crop_single(sw, sh, x, 2.0, close, 9 / 16)


def framing(found: list[rs.Shot], sw: int, sh: int, rate: str, heard: list[dict] | None = None, first: str = "") -> str:
    """One filter for the whole reel: the window moves to the next face exactly on the frame where the picture changes, so sound and picture can't drift apart.
    heard: the host listening, [{to: second in the reel, cx, cy}], each its own input. first: what cleans those, as the rest was cleaned already."""
    a, _, b = rate.partition("/")
    half = 0.5 * int(b) / int(a)                         # s: half a frame, so rounding never moves a change to the next frame
    views: dict[tuple[str, float], list[rs.Shot]] = {}
    for s in found:
        views.setdefault(_window(s, sw, sh), []).append(s)

    def chain(mine: list[rs.Shot], box, n: int, follows: bool) -> str:
        """The window over the whole reel: each shot's own place, and what lies between them doesn't matter (another view is on top there)."""
        at = [(s.end, _box(box(s, s.cx))) for s in mine]
        add = ""
        for s in mine if follows else []:
            path, home = getattr(s, "path", None) or [], _box(box(s, s.cx))[2]
            for (t, x), (u, y) in zip(path, path[1:]):
                d, e = _box(box(s, x))[2] - home, _box(box(s, y))[2] - home
                if u - t > 0.001 and (d or e):
                    add += f"+gte(t,{t - half:.4f})*lt(t,{u - half:.4f})*({d}+{e - d}*(t-{t - half:.4f})/{u - t:.4f})"
        return (f"crop={at[0][1][0]}:{at[0][1][1]}:'{_over_time([(t, x[2]) for t, x in at], half)}{add}':'{_over_time([(t, x[3]) for t, x in at], half)}',scale={W}:{n}:flags=lanczos,setsar=1")

    keys, steps = list(views), []
    for k, key in enumerate(keys):
        kind, close = key
        mine = views[key]
        if kind == "pair":
            steps.append(f"[i{k}]split[u{k}][l{k}];[u{k}]{chain(mine, lambda s, _: rs._crop_half(sw, sh, s.people[0]), rs.HALF, False)}[t{k}];"
                         f"[l{k}]{chain(mine, lambda s, _: rs._crop_half(sw, sh, s.people[1]), rs.HALF, False)}[b{k}];[t{k}][b{k}]vstack,format=yuv420p[v{k}]")
        elif kind == "band":
            steps.append(f"[i{k}]{chain(mine, lambda s, x: _banded(s, sw, sh, x, close), BAND[1], False)},pad={W}:{H}:0:{BAND[0]}:black,format=yuv420p[v{k}]")  # noqa: B023
        else:
            steps.append(f"[i{k}]{chain(mine, lambda s, x: _full(s, sw, sh, x, close), H, True)},format=yuv420p[v{k}]")  # noqa: B023
    last = "v0"
    for k, key in enumerate(keys[1:], 1):
        when = "+".join(f"between(t,{s.start - half:.4f},{s.end - half:.4f})" for s in views[key])
        steps.append(f"[{last}][v{k}]overlay=0:0:enable='{when}',format=yuv420p[o{k}]")
        last = f"o{k}"
    for k, x in enumerate(heard or []):
        long = x.get("len", REACT)
        steps.append(f"[{k + 1}:v]{first}fps={rate},{rs._crop_single(sw, sh, x['cx'], x['cy'], 1.0, 9 / 16)},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p,trim=duration={long:.3f},setpts=PTS-STARTPTS+{x['to']:.4f}/TB[h{k}]")
        steps.append(f"[{last}][h{k}]overlay=0:0:eof_action=pass:enable='between(t,{x['to'] - half:.4f},{x['to'] + long - half:.4f})',format=yuv420p[w{k}]")
        last = f"w{k}"
    split = f"split={len(keys)}" + "".join(f"[i{k}]" for k in range(len(keys))) if len(keys) > 1 else "null[i0]"
    return ";".join([f"[0:v]{split}", *steps, f"[{last}]null[v]"])


def cut(video: Path, parts: list[dict], work: Path, dest: Path, say=lambda text: None, *, react: list[float] | None = None, stretches: list[tuple[float, float]] | None = None,
        words: list[dict] | None = None) -> dict:
    """The pieces of this recording as one raw vertical video at dest. react: seconds of the recording after which the host may be seen listening; None: no such shots. stretches: where only the guest speaks.
    words: what is said in the recording, [{start, end, text}]: the framing changes between two phrases."""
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
        found = one_each(shots(clean, edges, got["dur"], work), _speaks(parts, spans))
        wanted = spots(parts, spans, react, found) if react is not None else []
        if wanted and stretches:
            say("Looking for shots of the host listening…")
            heard = [{"to": to, **x} for to, x in zip(wanted, listening(video, stretches, spans[-1][1], len(wanted), work, spans))]
    else:
        found = [rs.Shot(0.0, got["dur"], "none")]       # filmed upright already
        found[0].who = ""
    stopping.check()
    say("Making it vertical…")
    hidden = []
    if got["w"] > got["h"]:
        found, hidden = frames(found, edges, [c["start"] for c in cues(in_reel(words or [], spans))], [(x["to"], x["to"] + x.get("len", REACT)) for x in heard])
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


def _speaks(parts: list[dict], spans: list[tuple[float, float]]) -> list[tuple[float, float, str]]:
    """Who speaks when, in the reel."""
    out, t = [], 0.0
    for a, b in spans:
        out += [(max(p["start"], a) - a + t, min(p["end"], b) - a + t, p["who"]) for p in parts if min(p["end"], b) - max(p["start"], a) > 0.1]
        t += b - a
    return out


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
        if not was or len(was) >= most + (w["word"][-1:] in ",.?!।") or w["start"] - was[-1]["end"] > 0.45 or was[-1]["word"][-1:] in ".?!।" or (was[-1]["word"][-1:] == "," and len(was) >= 3):
            out.append([])
        out[-1].append(w)
    for k in range(len(out) - 1, 0, -1):                 # no single word left over from the sentence before it
        if len(out[k]) == 1 and len(out[k - 1]) <= most and out[k - 1][-1]["word"][-1:] not in ".?!।" and out[k][0]["start"] - out[k - 1][-1]["end"] < 0.45:
            out[k - 1] += out.pop(k)
    for k in range(len(out) - 1, 0, -1):                 # a line too short to be read joins the one before it
        if (out[k + 1][0]["start"] if k + 1 < len(out) else out[k][-1]["end"] + 0.5) - out[k][0]["start"] < (1.1 if k + 1 == len(out) else 0.7) and len(out[k - 1]) + len(out[k]) <= most + 1 + (k + 1 == len(out)) and out[k][0]["start"] - out[k - 1][-1]["end"] < 0.45:
            out[k - 1] += out.pop(k)
    return [{"start": c[0]["start"], "end": c[-1]["end"], "text": " ".join(w["word"] for w in c), "at": [w["start"] for w in c]} for c in out]


def tidy(lines: list[dict]) -> list[dict]:
    """A caption that begins with the last word or two of the sentence before gives them back: "... pata chalti / hai. Definitely ...".
    back: how many words that are, where Claude said so; else the full stop tells."""
    out: list[dict] = []
    for c in (dict(c) for c in lines):
        ws, at, n = c["text"].split(), when(c), c.pop("back", 0)
        was = out[-1] if out else None
        n = min(len(ws), n or next((i for i, w in enumerate(ws[:2], 1) if w[-1] in ".?!"), 0))
        if was and n and len(at) == len(ws) and was.get("at") and was["text"][-1:] not in ".?!" and bool(was.get("other")) == bool(c.get("other")) and at[0] - was["end"] < 0.45 and len(was["text"].split()) + n <= 10:
            was.update(at=[*(when(was) or was["at"]), *at[:n]], text=" ".join([was["text"], *ws[:n]]), end=at[n] if n < len(ws) else c["end"])
            if c.get("unsure") and n == len(ws):
                was["unsure"] = True
            c.update(text=" ".join(ws[n:]), at=at[n:], start=at[n] if n < len(ws) else c["end"])
        if c["text"]:
            out.append(c)
    return out


def when(line: dict) -> list[float]:
    """When each word of a caption line is said. A line that was typed anew may have more or fewer words than were heard: then they are spread over the same moments."""
    at, n = line.get("at") or [], len(line["text"].split())
    if len(at) < 2 or n < 2:
        return at[:1] if n == 1 else []
    if n == len(at):
        return at
    marks = [*at, line["end"]]
    out = []
    for i in range(n):
        x = i * len(at) / n
        out.append(round(marks[int(x)] + (x - int(x)) * (marks[int(x) + 1] - marks[int(x)]), 3))
    return out


def srt(lines: list[dict]) -> str:
    return "\n".join(f"{k}\n{rs._srt_time(c['start'])} --> {rs._srt_time(c['end'])}\n{c['text']}\n" for k, c in enumerate(lines, 1))
