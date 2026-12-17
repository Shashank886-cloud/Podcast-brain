"""The show's reel editing style, done by the console itself with FFmpeg (Shashank, 2026-12-14: "this is how we edit
our reels", two sample reels).

What the samples do, and what this module makes from a plain 16:9 cut:
  * one person fills the vertical frame: each camera shot is cropped around the face in it (OpenCV's face finder;
    a centre crop when it isn't installed or finds nobody); a two-person shot becomes a top-and-bottom split;
  * a new framing every few seconds: where a pause was cut or a shot runs long, the next part is pushed in closer,
    and every part zooms in slowly while it plays;
  * no dead air: pauses longer than about a third of a second are tightened;
  * a two-second opener: the first speaker on top, the other person below, a two-line hook title over the seam and
    the guest's name tag;
  * a short black end card with the show's logo and handle;
  * music under everything, ducked under the voices, and the loudness phones expect (-14 LUFS).
Captions go on afterwards in the show's own two-line look (captions.py, look "show").

How it fits the cut: when the style is on, the Production Engine's script makes the reel as a clean full-frame 16:9
cut (no captions, no music) and writes style.json next to it (hook title, guest name, music track). The console
turns that into the finished 1080x1920 reel in the same file. The 16:9 cut is kept in work/ as style_source.mp4, so
the style can be made again without cutting.

Speed on an Intel MacBook Air: one extra encode of the reel; the face finder looks at three small frames per shot.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .engine import settings as cfg

W, H = 1080, 1920          # the finished reel
HALF = H // 2              # one half of a split screen (1080x960, 9:8)
FPS = 30
BAND_H, BAND_Y = 608, 400  # b-roll: a 16:9 band across the upper middle, on black, captions below
OPENER_S = 2.4             # the split-screen opener with the hook title
END_S = 2.5                # the end card
PAUSE_S = 0.35             # pauses longer than this are tightened ...
KEEP_PAUSE_S = 0.12        # ... down to this much air
SHOT_MAX_S = 4.5           # a shot longer than this is broken up with a push-in
PUNCH = 1.16               # how much closer a push-in is
DRIFT = 0.035              # the slow zoom inside every part (share of the frame)
SOURCE = "style_source.mp4"
PLAN = "style.json"
TITLE_FONT = "Inter ExtraBold"
TITLE_FONT_FILE = "Inter-ExtraBold.ttf"
FONTS = Path(__file__).with_name("fonts")
DEFAULTS = {"on": True, "handle": "@himeeshmadaan", "logo_text": "HM", "accent": "#F5C518", "host_side": "left",
            "big_words": True}


class StyleProblem(Exception):
    pass


def settings() -> dict:
    return {**DEFAULTS, **(cfg.load().get("reel_style") or {})}


def on() -> bool:
    return bool(settings().get("on"))


def brand_folder() -> Path:
    """The show's logo and end-card sound live here, next to the Music Library."""
    d = config.library() / "Brand"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _brand_file(stem: str, exts: tuple[str, ...]) -> Path | None:
    try:
        return next((p for p in sorted(brand_folder().iterdir()) if p.stem.lower() == stem and p.suffix.lower() in exts), None)
    except OSError:
        return None


def logo() -> Path | None:
    return _brand_file("logo", (".png", ".jpg", ".jpeg", ".webp"))


def end_sound() -> Path | None:
    return _brand_file("end_sound", (".mp3", ".wav", ".m4a", ".aac"))


KINDS = {"logo": (".png", ".jpg", ".jpeg", ".webp"), "end_sound": (".mp3", ".wav", ".m4a", ".aac")}


def assets() -> dict:
    """What the end card has to work with, for Settings."""
    lg, snd = logo(), end_sound()
    return {"folder": str(brand_folder()), "logo": lg.name if lg else "", "end_sound": snd.name if snd else "",
            "faces": _faces_cv() is not None, "big_words_ready": _big_words_ready()}


def _big_words_ready() -> bool:
    from . import reel_words
    return reel_words.available()


async def upload(kind: str, name: str, body) -> dict:
    """The show's logo (a PNG with a see-through background is best) or the end-card sound, from the editor's computer."""
    if kind not in KINDS:
        raise StyleProblem("Only a logo or an end-card sound can be added here.")
    ext = Path(name or "").suffix.lower()
    if ext not in KINDS[kind]:
        raise StyleProblem("That file type won't work here. Use " + ", ".join(e.lstrip(".").upper() for e in KINDS[kind]) + ".")
    for old in brand_folder().glob(f"{kind}.*"):
        old.unlink()
    dest = brand_folder() / f"{kind}{ext}"
    part = dest.with_name(dest.name + ".part")
    size = 0
    with part.open("wb") as fh:
        async for chunk in body:
            fh.write(chunk)
            size += len(chunk)
    if not size:
        part.unlink(missing_ok=True)
        raise StyleProblem("The upload was empty.")
    part.replace(dest)
    return assets()


BROLL_RULES = (
    "B-ROLL (the show's reels cover about a third of their length with pictures of what is being said, shown as a band "
    "with the captions under it). In style.json give \"broll\": a list of moments, each {\"from_s\", \"to_s\" (seconds "
    "in YOUR 16:9 cut, the same timeline as your subtitle file), \"words\" (what is said there), \"search\" (2 to 4 "
    "plain English words for a stock clip that shows it: a thing, place or action, e.g. \"cassette tape player\", "
    "\"city skyline night\", \"man writing journal\"; never abstract words like success or mindset), \"real\" (\"\" "
    "for stock; otherwise the real footage only the show can supply, e.g. \"Tony Robbins on stage or his 1990s "
    "infomercial\", \"cover of the book The AI Advantage\"), \"label\" (a name to show on real footage, e.g. "
    "\"TONY ROBBINS\", or \"\")}. Rules: 1.5 to 4 s each; none in the first 3 s (the opener) or the last 2 s; none "
    "over the host's question; leave the speaker on screen for the key line and the takeaway; mark \"real\" whenever a "
    "named person, book, brand or event is mentioned and a picture of it would help.")


def instructions(work: Path) -> str:
    """The editing-style part of a reel's production instructions (replaces the music part)."""
    from . import music
    from . import reel_words
    tracks = "\n".join(f"- {t['path']}" for t in music.tracks()) or "- (none: leave music_track empty)"
    return ("\n\nTHE SHOW'S EDITING STYLE IS ADDED BY THE CONSOLE (the editor's standard for every reel). Your script "
            "makes ONLY the cut: join the reel's cuts in order as ONE full-frame 16:9 video at the source's own size "
            "and frame rate (no crop, no blurred background, no scaling to 9:16, no captions, no text, no music, no "
            "fades except 1-2 frames at joins), H.264 + AAC, and write it as the reel's output file in the output "
            "folder. After your script, the console turns it into the finished 1080x1920 reel in that same file: speaker "
            "crop, push-ins, tightened pauses, the opener, the end card, music and captions. So your validation "
            "script runs on the FINISHED file: check it is 1080x1920 with audio and lasts between 5 s and the cuts' total "
            "length plus 5 s (pauses are tightened, so it is usually a little shorter than the cuts).\n"
            f"Also write {work / PLAN} (JSON) with: \"title\": two short lines for the hook title shown in the first two "
            "seconds, in capitals, 1 to 3 words each, the reel's promise in the show's words (e.g. [\"WHAT MILLIONAIRES\", "
            "\"BELIEVE DIFFERENTLY\"] or [\"MANIFESTATION\", \"≠ MAGIC\"]), Roman script only; \"guest_name\": the guest's "
            "name as the episode gives it; \"guest_role\": two to four words on who they are, or \"\"; \"first_speaker\": "
            "\"host\" or \"guest\" (who speaks first in the reel); \"music_track\": the one path below whose mood fits "
            "this reel best (prefer one the episode's other reels did not use), or \"\"; \"broll\": the b-roll moments "
            "(see below); \"big_words\": the words shown big behind the speaker (see below).\n" + tracks + "\n" + BROLL_RULES
            + reel_words.instructions())


# ------------------------------------------------------------------ looking at the cut

def _run(cmd: list[str], cwd: Path | None = None, timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def probe(video: Path) -> dict:
    p = _run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(video)], timeout=60)
    d = json.loads(p.stdout or "{}")
    v = next((s for s in d.get("streams") or [] if s.get("codec_type") == "video"), {})
    return {"w": int(v.get("width") or 0), "h": int(v.get("height") or 0), "dur": float((d.get("format") or {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams") or [])}


def silences(video: Path, noise_db: int = -35, least: float = PAUSE_S) -> list[tuple[float, float]]:
    p = _run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={least}",
              "-f", "null", "-"])
    out, start = [], None
    for m in re.finditer(r"silence_(start|end): (-?[\d.]+)", p.stderr):
        if m.group(1) == "start":
            start = max(0.0, float(m.group(2)))
        elif start is not None:
            out.append((start, float(m.group(2))))
            start = None
    return out


def keep_spans(dur: float, quiet: list[tuple[float, float]], air: float = KEEP_PAUSE_S) -> list[tuple[float, float]]:
    """The parts of the cut to keep: everything but the middle of each long pause (a little air is left at both
    ends of it, so words aren't clipped). Silence at the very start and end goes almost entirely."""
    cut = []
    for s, e in quiet:
        e = min(e, dur)
        if s <= 0.05:
            cut.append((0.0, max(0.0, e - 0.05)))
        elif e >= dur - 0.05:
            cut.append((s + 0.08, dur))
        elif e - s >= PAUSE_S:
            cut.append((s + air / 2, e - air / 2))
    keep, t = [], 0.0
    for s, e in sorted(cut):
        if s - t > 0.05:
            keep.append((round(t, 3), round(s, 3)))
        t = max(t, e)
    if dur - t > 0.05:
        keep.append((round(t, 3), round(dur, 3)))
    return keep


def shot_changes(video: Path, threshold: float = 0.3) -> list[float]:
    p = _run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-an", "-vf",
              f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"])
    ts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]
    out = []
    for t in ts:   # one change per moment: a dissolve shows up as several frames in a row
        if not out or t - out[-1] > 0.4:
            out.append(t)
    return out


def _faces_cv():
    try:
        import cv2  # noqa: PLC0415
    except ImportError:
        return None
    path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    c = cv2.CascadeClassifier(str(path))
    return (cv2, c) if not c.empty() else None


def faces_at(video: Path, t: float, work: Path) -> list[dict]:
    """Faces in one frame, as shares of the frame: cx, cy (centre) and s (height)."""
    found = _faces_cv()
    if not found:
        return []
    cv2, clf = found
    png = work / "style_face.png"
    _run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2", str(png)], timeout=120)
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE) if png.exists() else None
    if img is None:
        return []
    h, w = img.shape[:2]
    hits = clf.detectMultiScale(cv2.equalizeHist(img), scaleFactor=1.1, minNeighbors=6, minSize=(int(h * 0.08), int(h * 0.08)))
    return [{"cx": (x + fw / 2) / w, "cy": (y + fh / 2) / h, "s": fh / h} for x, y, fw, fh in hits]


@dataclass
class Shot:
    start: float
    end: float
    kind: str = "single"                         # single: one person; pair: two people side by side; none: nobody found
    cx: float = 0.5
    cy: float = 0.4
    s: float = 0.0
    people: list[dict] = field(default_factory=list)   # pair: the two faces, left first

    def look(self) -> tuple:
        return (self.kind, round(self.cx, 1), round(self.s * 4) / 4 if self.s else 0)


def _drop_pictures(seen: list[list[dict]]) -> list[list[dict]]:
    """A face that sits in exactly the same place in frame after frame is a picture (a poster or book cover behind the
    guest), not a person: real faces move a little. On Ritu's REL_0005 the face on the poster behind her was framed
    instead of her own (2026-12-15)."""
    if len(seen) < 3:
        return seen

    def same(a: dict, b: dict) -> bool:
        return abs(a["cx"] - b["cx"]) < 0.006 and abs(a["cy"] - b["cy"]) < 0.006 and abs(a["s"] - b["s"]) < 0.01

    out = []
    for fs in seen:
        keep = [f for f in fs if sum(any(same(f, g) for g in other) for other in seen) < 3]
        out.append(keep)
    return out


def read_shot(video: Path, start: float, end: float, work: Path) -> Shot:
    # a frame every 3 s or so (3 to 12 of them): a long shot of one guest needs more than three looks
    n = max(3, min(12, round((end - start) / 3)))
    seen = [faces_at(video, start + (end - start) * (k + 1) / (n + 1), work) for k in range(n)]
    seen = _drop_pictures(seen)
    sh = Shot(start, end)
    two = [fs for fs in seen if len(fs) >= 2]
    if len(two) >= 2:
        fs = sorted(sorted(two[0], key=lambda f: -f["s"])[:2], key=lambda f: f["cx"])
        if fs[1]["cx"] - fs[0]["cx"] > 0.25 and min(f["s"] for f in fs) > 0.6 * max(f["s"] for f in fs):
            sh.kind, sh.people = "pair", fs
            return sh
    best = [max(fs, key=lambda f: f["s"]) for fs in seen if fs]
    if not best:
        sh.kind = "none"
        return sh
    mid = sorted(best, key=lambda f: f["cx"])[len(best) // 2]
    sh.cx, sh.cy, sh.s = mid["cx"], mid["cy"], mid["s"]
    return sh


def read_shots(video: Path, dur: float, work: Path) -> list[Shot]:
    cuts = [t for t in shot_changes(video) if 0.2 < t < dur - 0.2]
    bounds = [0.0, *cuts, dur]
    return [read_shot(video, a, b, work) for a, b in zip(bounds, bounds[1:]) if b - a > 0.05]


# ------------------------------------------------------------------ cleaning the cut: black bars and a corner logo

def letterbox(video: Path, w: int, h: int, dur: float) -> tuple[int, int, int, int] | None:
    """Black bars burned into the picture (top/bottom or sides): the crop that removes them, or None."""
    seen: dict[str, int] = {}
    for f in (0.15, 0.35, 0.55, 0.75, 0.9):
        p = _run(["ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{dur * f:.2f}", "-i", str(video), "-t", "1", "-an",
                  "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"], timeout=120)
        m = re.findall(r"crop=(\d+:\d+:\d+:\d+)", p.stderr)
        if m:
            seen[m[-1]] = seen.get(m[-1], 0) + 1
    if not seen:
        return None
    cw, ch, cx, cy = (int(v) for v in max(seen, key=seen.get).split(":"))
    if seen[max(seen, key=seen.get)] < 3 or (cw >= w * 0.97 and ch >= h * 0.97) or cw < w * 0.5 or ch < h * 0.5:
        return None
    return cw, ch, cx, cy


def corner_logo(video: Path, w: int, h: int, dur: float, work: Path,
                crop: tuple[int, int, int, int] | None = None) -> tuple[int, int, int, int] | None:
    """A logo burned into a corner of the episode video (the published YouTube edit carries the show's HM mark):
    pixels that stay the same across frames from different shots. Returns its box (x, y, w, h) in the cut, or None."""
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except ImportError:
        return None
    pre = f"crop={crop[0]}:{crop[1]}:{crop[2]}:{crop[3]}," if crop else ""
    if crop:
        w, h = crop[0], crop[1]
    # one frame from the middle of each shot, then only frames that really look different: a wall that a fixed
    # camera always shows is still in all of its own frames, but not across different cameras
    changes = [t for t in shot_changes(video) if 0.2 < t < dur - 0.2]
    bounds = [0.0, *changes, dur]
    times = [(a + b) / 2 for a, b in zip(bounds, bounds[1:]) if b - a > 0.3][:24]
    frames = []
    for i, t in enumerate(times):
        png = work / "style_logo.png"
        _run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
              "-frames:v", "1", "-vf", pre + "scale=640:-2,format=gray", str(png)], timeout=120)
        img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE) if png.exists() else None
        if img is not None and all(np.abs(img.astype(np.int16) - f).mean() > 22 for f in frames):
            frames.append(img.astype(np.int16))
    if len(frames) < 5:      # too few different pictures to tell a logo from a coincidence
        return None
    stack = np.stack(frames)
    still = (stack.max(axis=0) - stack.min(axis=0)) < 18          # unchanged in every frame ...
    mean = stack.mean(axis=0).astype(np.uint8)
    edges = cv2.dilate((np.abs(cv2.Laplacian(mean, cv2.CV_16S, ksize=3)) > 40).astype(np.uint8), np.ones((3, 3), np.uint8))
    still = still & (edges > 0)                                    # ... and sharp-edged: a mark, not a plain wall
    fh, fw = still.shape
    best = None
    for (y0, y1, x0, x1) in ((0, fh // 4, fw * 3 // 4, fw), (0, fh // 4, 0, fw // 4),
                             (fh * 3 // 4, fh, fw * 3 // 4, fw), (fh * 3 // 4, fh, 0, fw // 4)):
        zone = still[y0:y1, x0:x1]
        share = zone.mean()
        if not 0.002 < share < 0.25:                               # nothing there, or a wall that never changes
            continue
        ys, xs = np.nonzero(zone)
        box = (x0 + xs.min(), y0 + ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
        if box[2] > 0.14 * fw or box[3] > 0.14 * fh:   # a logo is small; a big still patch is furniture
            continue
        if not best or zone.sum() > best[1]:
            best = (box, zone.sum())
    if not best:
        return None
    k = w / fw
    bx, by, bw, bh = best[0]
    pad = int(2 * k) + 6   # the mark's soft edge blends into the picture and never looks still
    x, y = max(1, int(bx * k) - pad), max(1, int(by * k) - pad)
    return x, y, min(w - x - 2, int(bw * k) + 2 * pad), min(h - y - 2, int(bh * k) + 2 * pad)


def clean_source(src: Path, info: dict, work: Path, log: Path | None = None) -> tuple[Path, dict]:
    """The cut without black bars or a burned-in corner logo, so neither ends up in a crop next to the show's own
    titles (Shashank, 2026-12-14: the source's HM mark sat on top of the name tag, "avoid such overlaps")."""
    w, h, dur = info["w"], info["h"], info["dur"]
    bars = letterbox(src, w, h, dur)
    vf, cw, ch = [], w, h
    if bars:
        cw, ch = bars[0], bars[1]
        vf.append(f"crop={bars[0]}:{bars[1]}:{bars[2]}:{bars[3]}")
    mark = corner_logo(src, w, h, dur, work, bars)   # its box is in the picture without the bars
    if mark:
        x, y, bw, bh = mark
        x, y = max(1, x), max(1, y)
        bw, bh = min(bw, cw - x - 2), min(bh, ch - y - 2)
        if bw > 4 and bh > 4:
            vf.append(f"delogo=x={x}:y={y}:w={bw}:h={bh}")
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== cleaning the cut: black bars {bars or 'none'}; corner logo {mark or 'none'} ===\n")
    if not vf:
        return src, info
    out = work / "style_clean.mp4"
    p = _run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-vf", ",".join(vf), "-c:v", "libx264",
              "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)], timeout=6 * 3600)
    if p.returncode != 0 or not out.exists():
        return src, info
    return out, {**probe(out), "bars": bars, "logo": mark}


# ------------------------------------------------------------------ planning the parts

@dataclass
class Part:
    src: float        # start in the 16:9 cut
    dur: float
    shot: Shot
    zoom: float = 1.0


def plan_parts(keep: list[tuple[float, float]], shots: list[Shot]) -> list[Part]:
    parts: list[Part] = []
    for a, b in keep:
        for sh in shots:
            s, e = max(a, sh.start), min(b, sh.end)
            if e - s < 0.04:
                continue
            n = max(1, round((e - s) / 3.2)) if e - s > SHOT_MAX_S else 1
            step = (e - s) / n
            for k in range(n):
                parts.append(Part(round(s + k * step, 3), round(step, 3), sh))
    for i in range(1, len(parts)):   # a sliver of a shot (a fraction of a second) keeps the framing before it
        if parts[i].dur < 0.4:
            parts[i].shot = parts[i - 1].shot
    zoom, prev = 1.0, None
    for p in parts:
        if prev is not None and p.shot is prev.shot and p.dur < 0.4:
            pass                                    # a sliver: same framing as the part before
        elif prev is not None and p.shot is prev.shot:
            zoom = 1.0 if zoom > 1.0 else PUNCH      # a jump cut or a long shot: punch in, then back out
        elif prev is None or p.shot is not prev.shot:
            zoom = 1.0
        p.zoom = zoom if p.shot.kind != "pair" else 1.0
        prev = p
    return parts


def timeline_map(keep: list[tuple[float, float]]):
    """Source time in the 16:9 cut -> time in the tightened reel (None inside a removed pause)."""
    def f(t: float) -> float | None:
        acc = 0.0
        for a, b in keep:
            if t < a:
                return acc if a - t < 0.2 else None
            if t <= b:
                return acc + (t - a)
            acc += b - a
        return acc if keep and t - keep[-1][1] < 0.3 else None
    return f


def retime_srt(text: str, keep: list[tuple[float, float]], skip_until: float = 0.0) -> str:
    """The subtitle file, timed to the tightened reel; captions under the opener are left out (its title says it)."""
    from .captions import read_srt, _ass_time  # noqa: F401
    f = timeline_map(keep)
    out = []
    for c in read_srt(text):
        s, e = f(c["start"]), f(c["end"])
        if s is None:
            s = next((f(a) for a, b in keep if a >= c["start"]), None)
        if e is None:
            e = next((f(b) for a, b in reversed(keep) if b <= c["end"]), None)
        if s is None or e is None or e - s < 0.15:
            continue
        s = max(s, skip_until)
        if e - s < 0.3:
            continue
        out.append((s, e, " ".join(c["words"])))
    return "".join(f"{i}\n{_srt_time(s)} --> {_srt_time(e)}\n{w}\n\n" for i, (s, e, w) in enumerate(out, 1))


def _srt_time(t: float) -> str:
    ms = max(0, round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


# ------------------------------------------------------------------ the picture

def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def _crop_single(sw: int, sh: int, cx: float, cy: float, zoom: float, aspect: float) -> str:
    """A crop of the source, aspect = width/height, centred on the face and keeping it in the upper part."""
    ch = min(sh, sw / aspect) / zoom
    cw = ch * aspect
    x = min(max(0, cx * sw - cw / 2), sw - cw)
    y = min(max(0, cy * sh - ch * 0.38), sh - ch)
    return f"crop={_even(cw)}:{_even(ch)}:{int(x)}:{int(y)}"


def _drift(frames: int) -> str:
    """A slow, smooth zoom in over the part (perspective moves the corners by fractions of a pixel)."""
    k = f"{DRIFT / 2:.4f}*in/{max(1, frames)}"
    return (f"perspective=x0='W*{k}':y0='H*{k}':x1='W-W*{k}':y1='H*{k}':x2='W*{k}':y2='H-H*{k}':x3='W-W*{k}':y3='H-H*{k}'"
            ":interpolation=linear:eval=frame")


def _part_video(i: int, p: Part, sw: int, sh: int) -> str:
    frames = max(1, round(p.dur * FPS))
    if p.shot.kind == "pair":
        top, bottom = p.shot.people   # left person on top
        chain = (f"[{i}:v]split[p{i}a][p{i}b];"
                 f"[p{i}a]{_crop_half(sw, sh, top)},scale={W}:{HALF}:flags=lanczos[p{i}t];"
                 f"[p{i}b]{_crop_half(sw, sh, bottom)},scale={W}:{HALF}:flags=lanczos[p{i}u];"
                 f"[p{i}t][p{i}u]vstack,")
    else:
        chain = f"[{i}:v]{_crop_single(sw, sh, p.shot.cx, p.shot.cy, p.zoom, 9 / 16)},scale={W}:{H}:flags=lanczos,"
    return chain + f"setsar=1,fps={FPS},{_drift(frames)},trim=duration={p.dur:.3f},setpts=PTS-STARTPTS[v{i}]"


def _crop_half(sw: int, sh: int, face: dict) -> str:
    """One person of a two-shot, in a 9:8 box for half of a split screen."""
    ch = min(sh, sw * 0.5 * 8 / 9) * 0.95
    cw = ch * 9 / 8
    ch = min(ch, cw * 8 / 9)
    x = min(max(0, face["cx"] * sw - cw / 2), sw - cw)
    y = min(max(0, face["cy"] * sh - ch * 0.42), sh - ch)
    return f"crop={_even(cw)}:{_even(ch)}:{int(x)}:{int(y)}"


def _half_of(sh: Shot, sw: int, shh: int, which: int = 0) -> str:
    """A 9:8 box of a shot for the opener: its person, or one of its pair."""
    if sh.kind == "pair":
        return _crop_half(sw, shh, sh.people[which])
    return _crop_single(sw, shh, sh.cx, sh.cy, 1.0, 9 / 8)


# ------------------------------------------------------------------ titles, name tag, end card (one ASS file)

def _ass_colour(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _esc(t: str) -> str:
    return str(t or "").replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


TITLE_SIZE, TAG_SIZE, ROLE_SIZE = 84, 34, 22


def _text_w(text: str, size: int) -> int:
    """A generous width for a line of Inter ExtraBold in capitals."""
    return int(len(text) * size * 0.72) + 24


def _hits(a: tuple, b: tuple, gap: int = 12) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + gap and bx < ax + aw + gap and ay < by + bh + gap and by < ay + ah + gap


def title_size(title: list[str]) -> int:
    """The title's text size: as big as the samples, smaller only when a long line would run off the screen."""
    size = TITLE_SIZE
    while title and size > 36 and max(_text_w(t, size) for t in title) > W - 80:
        size -= 2
    return size


# where the show's captions sit (captions.py, look "show": bottom-left at 29% from the bottom, two lines)
CAPTION_BOX = (round(W * 0.075), H - round(H * 0.29) - 130, W - 2 * round(W * 0.075), 130)
LABEL_H = 76   # a name on real footage, bottom left of the b-roll band


def label_box(text: str) -> tuple[int, int, int, int]:
    return (50, BAND_Y + BAND_H - 30 - LABEL_H, min(_text_w(text, 64), W - 100), LABEL_H)


def layout(plan: dict, guest_half: str | None) -> dict[str, tuple[int, int, int, int]]:
    """Where everything drawn over the opener goes, as boxes (x, y, w, h). The name tag takes the first place that
    keeps clear of the title and of the screen edges; nothing ever overlaps (test_layout_never_overlaps)."""
    boxes: dict[str, tuple[int, int, int, int]] = {"captions": CAPTION_BOX}
    title = [_esc(x).upper() for x in (plan.get("title") or []) if _esc(x)][:2]
    if title:
        fs = title_size(title)
        tw = max(_text_w(t, fs) for t in title)
        top = HALF - 30 - fs * len(title) - 10
        boxes["title"] = ((W - tw) // 2, top, tw, HALF + 16 - top)
    name, role = _esc(plan.get("guest_name")).upper(), _esc(plan.get("guest_role")).upper()
    if name and guest_half:
        nw = max(_text_w(name, TAG_SIZE), _text_w(role, ROLE_SIZE) if role else 0)
        nh = 62 + (44 if role else 0)
        y0 = 0 if guest_half == "top" else HALF
        for x, y in ((W - 50 - nw, y0 + 60), (50, y0 + 60), (W - 50 - nw, y0 + HALF - 60 - nh), (50, y0 + HALF - 60 - nh)):
            box = (x, y, nw, nh)
            if not any(_hits(box, b) for b in boxes.values()):
                boxes["tag"] = box
                break
    return boxes


def overlay_ass(plan: dict, opener: float, guest_half: str | None, total: float, st: dict,
                labels: list[tuple[float, float, str]] | None = None) -> str:
    from .captions import _ass_time
    accent = _ass_colour(st.get("accent") or DEFAULTS["accent"])
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Title,{TITLE_FONT},{TITLE_SIZE},&H00FFFFFF,&H00FFFFFF,&H70000000,&H90000000,0,0,0,0,100,100,2,0,1,2,4,2,40,40,0,1\n"
            f"Style: Tag,{TITLE_FONT},{TAG_SIZE},&H00000000,&H00000000,{accent},{accent},0,0,0,0,100,100,1,0,3,10,0,9,40,40,0,1\n"
            f"Style: Role,{TITLE_FONT},{ROLE_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,1,0,3,8,0,9,40,40,0,1\n"
            f"Style: Logo,{TITLE_FONT},170,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,-4,0,1,0,0,5,40,40,0,1\n"
            f"Style: Handle,{TITLE_FONT},38,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,1,0,1,0,0,5,40,40,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    title = [_esc(x).upper() for x in (plan.get("title") or []) if _esc(x)][:2]
    if opener > 0 and title:
        a, b = _ass_time(0), _ass_time(opener)
        y = HALF - 30 if len(title) == 2 else HALF
        fs = title_size(title)
        # A dark band behind the title, down to the edge of the top half. Episode videos often have their own title
        # burned in at the bottom of the frame, right where ours goes ("The Journey From Clarity to Execution" under
        # "RIGHT TEAM CHAHIYE…" on Ritu's REL_0005, 2026-12-15): the band covers it. Its top edge fades in.
        top = HALF - 30 - fs * len(title) - 70
        steps = [(top + k * 12, f"{0xE0 - k * 0x20:02X}") for k in range(6)]
        for y0, alpha in steps:
            ev.append(f"Dialogue: 1,{a},{b},Title,,0,0,0,,{{\\an7\\pos(0,{y0})\\1c&H000000&\\1a&H{alpha}&\\bord0\\shad0"
                      f"\\fad(120,120)\\p1}}m 0 0 l {W} 0 {W} 12 0 12{{\\p0}}")
        ev.append(f"Dialogue: 1,{a},{b},Title,,0,0,0,,{{\\an7\\pos(0,{top + 72})\\1c&H000000&\\1a&H00&\\bord0\\shad0"
                  f"\\fad(120,120)\\p1}}m 0 0 l {W} 0 {W} {HALF - top - 72} 0 {HALF - top - 72}{{\\p0}}")
        if len(title) == 2:
            ev.append(f"Dialogue: 2,{a},{b},Title,,0,0,0,,{{\\an2\\pos({W // 2},{y - fs})\\fs{fs}\\fad(120,120)}}{title[0]}")
            ev.append(f"Dialogue: 2,{a},{b},Title,,0,0,0,,{{\\an2\\pos({W // 2},{y})\\fs{fs}\\1c{accent}\\fad(120,120)}}{title[1]}")
            # the line under the coloured words draws itself in, left to right
            ev.append(f"Dialogue: 2,{a},{b},Title,,0,0,0,,{{\\an7\\pos({W // 2 - 300},{y + 6})\\1c{accent}\\bord0\\shad0"
                      f"\\clip(0,0,{W // 2 - 300},{H})\\t(250,900,\\clip(0,0,{W // 2 + 300},{H}))\\fad(0,120)\\p1}}"
                      f"m 0 0 l 600 0 600 8 0 8{{\\p0}}")
        else:
            ev.append(f"Dialogue: 2,{a},{b},Title,,0,0,0,,{{\\an2\\pos({W // 2},{y})\\fs{fs}\\fad(120,120)}}{title[0]}")
    name, role = _esc(plan.get("guest_name")).upper(), _esc(plan.get("guest_role")).upper()
    tag = layout(plan, guest_half).get("tag") if opener > 0 else None
    if tag and name:
        a, b = _ass_time(0.15), _ass_time(opener)
        x, top, nw, _ = tag
        right = x + nw >= W - 60
        an, px = ("\\an9", x + nw) if right else ("\\an7", x)
        ev.append(f"Dialogue: 3,{a},{b},Tag,,0,0,0,,{{{an}\\pos({px},{top})\\fad(150,100)}}{name}")
        if role:
            ev.append(f"Dialogue: 3,{a},{b},Role,,0,0,0,,{{{an}\\pos({px},{top + 62})\\fad(150,100)}}{role}")
    for a0, b0, text in labels or []:   # a name on real footage, bottom left of the band
        ev.append(f"Dialogue: 2,{_ass_time(a0 + 0.15)},{_ass_time(b0)},Title,,0,0,0,,{{\\an1\\pos(50,{BAND_Y + BAND_H - 30})"
                  f"\\fs64\\fad(150,100)}}{_esc(text).upper()}")
    if not logo():
        a, b = _ass_time(total - END_S + 0.05), _ass_time(total)
        ev.append(f"Dialogue: 1,{a},{b},Logo,,0,0,0,,{{\\an5\\pos({W // 2},{H // 2 - 40})\\fad(200,0)}}{_esc(st.get('logo_text') or 'HM')}")
    if st.get("handle"):
        a, b = _ass_time(total - END_S + 0.05), _ass_time(total)
        ev.append(f"Dialogue: 1,{a},{b},Handle,,0,0,0,,{{\\an5\\pos({W // 2},{H // 2 + 90})\\fad(200,0)}}{_esc(st['handle'])}")
    return head + "\n".join(ev) + "\n"


# ------------------------------------------------------------------ putting it together

def read_plan(work: Path) -> dict:
    p = work / PLAN
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _other_shot(shots: list[Shot], first: Shot) -> Shot | None:
    """For the opener: the longest shot of the other person (a different camera from the first shot)."""
    cands = [s for s in shots if s.kind == "single" and (abs(s.cx - first.cx) > 0.15 or not first.s
                                                         or abs(s.s - first.s) / max(s.s, first.s) > 0.3)]
    # a studio camera comes back again and again; an insert (an illustration, a clip) is seen once: prefer the camera
    # the reel returns to most, then its longest shot
    def seen(c: Shot) -> int:
        return sum(1 for o in shots if o.kind == "single" and abs(o.cx - c.cx) < 0.08 and o.s and c.s
                   and abs(o.s - c.s) / max(o.s, c.s) < 0.25)
    return max(cands, key=lambda s: (seen(s) > 1, seen(s), s.end - s.start), default=None)


def filter_script_args(name: str) -> list[str]:
    """FFmpeg 7 replaced -filter_complex_script with -/filter_complex, and FFmpeg 8 and later no longer accept the old
    one: Shashank's Mac has FFmpeg 9.1, where every styled reel failed with 'Unrecognized option' (2026-12-14)."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-version"], capture_output=True, text=True, timeout=30).stdout
        major = int(re.search(r"ffmpeg version n?(\d+)", out).group(1))
    except (OSError, subprocess.SubprocessError, AttributeError, ValueError):
        major = 7
    return ["-/filter_complex", name] if major >= 7 else ["-filter_complex_script", name]


def make(dest: Path, work: Path, srt_text: str | None, log: Path | None = None) -> dict:
    """Turns the 16:9 cut at dest into the finished reel (same file). Returns what it did and the retimed subtitles."""
    work.mkdir(parents=True, exist_ok=True)
    src = work / SOURCE
    if dest.exists() and (not src.exists() or dest.stat().st_mtime > src.stat().st_mtime):
        shutil.copy2(dest, src)
    if not src.exists():
        raise StyleProblem("There is no 16:9 cut to style.")
    info = probe(src)
    sw, sh, dur = info["w"], info["h"], info["dur"]
    if not sw or not sh or dur <= 0:
        raise StyleProblem(f"{src.name} has no picture.")
    if sh > sw:
        raise StyleProblem("The cut is already vertical, so the style can't crop it. The script should make a 16:9 cut.")
    if not info["audio"]:
        raise StyleProblem(f"{src.name} has no sound.")
    st, plan = settings(), read_plan(work)
    src, info = clean_source(src, info, work, log)
    sw, sh = info["w"], info["h"]
    keep = keep_spans(dur, silences(src))
    shots = read_shots(src, dur, work)
    parts = plan_parts(keep, shots)
    if not parts:
        raise StyleProblem("Nothing is left of the cut after tightening the pauses.")
    content = sum(p.dur for p in parts)
    opener = min(OPENER_S, content) if content > OPENER_S + 3 else 0.0
    total = content + END_S

    inputs: list[str] = []
    for p in parts:
        inputs += ["-ss", f"{p.src:.3f}", "-t", f"{p.dur + 0.1:.3f}", "-i", str(src)]
    n = len(parts)
    fl = [_part_video(i, p, sw, sh) for i, p in enumerate(parts)]
    fade = 0.012
    for i, p in enumerate(parts):
        fl.append(f"[{i}:a]atrim=duration={p.dur:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
                  f"afade=t=in:d={fade},afade=t=out:st={max(0, p.dur - fade):.3f}:d={fade}[a{i}]")
    fl.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[body][voice]")

    # the opener: the first speaker on top, the other person below
    first = parts[0].shot
    guest_half = None
    if opener:
        host_first = (plan.get("first_speaker") or "host") != "guest"
        if first.kind == "pair":
            fl.append(f"[body]null[opened]")
            guest_left = (st.get("host_side") or "left") != "left"
            guest_half = "top" if guest_left else "bottom"
        else:
            other = _other_shot(shots, first)
            if other:
                mid = other.start + max(0.0, (other.end - other.start - opener) / 2)
                inputs += ["-ss", f"{parts[0].src:.3f}", "-t", f"{opener + 0.1:.3f}", "-i", str(src),
                           "-ss", f"{mid:.3f}", "-t", f"{opener + 0.1:.3f}", "-i", str(src)]
                t_in, o_in = n, n + 1
                n += 2
                fl.append(f"[{t_in}:v]{_half_of(first, sw, sh)},scale={W}:{HALF}:flags=lanczos,setsar=1,fps={FPS}[ot];"
                          f"[{o_in}:v]{_half_of(other, sw, sh)},scale={W}:{HALF}:flags=lanczos,setsar=1,fps={FPS}[ob];"
                          f"[ot][ob]vstack,trim=duration={opener:.3f},setpts=PTS-STARTPTS[op];"
                          f"[body][op]overlay=0:0:eof_action=pass:enable='lt(t,{opener:.3f})'[opened]")
                guest_half = "bottom" if host_first else "top"
            else:
                fl.append(f"[body]null[opened]")
    else:
        fl.append(f"[body]null[opened]")

    # b-roll: a band of picture over the speaker, captions stay below (reel_broll.py)
    from . import reel_broll
    labels: list[tuple[float, float, str]] = []
    try:
        moments = reel_broll.prepare(work, plan, dur, log)
    except Exception as e:  # noqa: BLE001 - b-roll is a layer on top: never lose the reel for it
        moments = []
        if log:
            with log.open("a", encoding="utf-8") as fh:
                fh.write(f"\n=== b-roll skipped: {e} ===\n")
    tmap, cur, k = timeline_map(keep), "opened", 0
    broll_shown: list[tuple[float, float]] = []
    for m in moments:
        a, b = tmap(m["from_s"]), tmap(m["to_s"])
        if not m.get("file") or a is None or b is None:
            continue
        a, b = max(a, opener + 0.2), min(b, content - 0.3)
        if b - a < 1.0:
            continue
        if m["type"] == "image":
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{b - a:.3f}", "-i", m["file"]]
        else:
            inputs += ["-stream_loop", "-1", "-t", f"{b - a:.3f}", "-i", m["file"]]
        frames = max(1, round((b - a) * FPS))
        fl.append(f"[{n}:v]scale={W}:{BAND_H}:force_original_aspect_ratio=increase,crop={W}:{BAND_H},setsar=1,fps={FPS},"
                  f"{_drift(frames)},trim=duration={b - a:.3f},pad={W}:{H}:0:{BAND_Y}:black,format=yuv420p,"
                  f"setpts=PTS-STARTPTS+{a:.3f}/TB[br{k}];"
                  f"[{cur}][br{k}]overlay=0:0:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[bro{k}]")
        broll_shown.append((round(a, 3), round(b, 3)))
        if m.get("label"):
            labels.append((a, b, m["label"]))
        cur, n, k = f"bro{k}", n + 1, k + 1
    fl.append(f"[{cur}]null[withbroll]")

    # the end card
    lg = logo()
    fl.append(f"color=c=black:s={W}x{H}:r={FPS}:d={END_S}[endbg]")
    if lg:
        inputs += ["-loop", "1", "-t", f"{END_S}", "-i", str(lg)]
        fl.append(f"[{n}:v]scale=520:-2,format=rgba[lg];[endbg][lg]overlay=(W-w)/2:(H-h)/2-60:shortest=1,fps={FPS}[endv]")
        n += 1
    else:
        fl.append("[endbg]null[endv]")
    fl.append("[withbroll][endv]concat=n=2:v=1:a=0,format=yuv420p[pic]")
    (work / "style_overlay.ass").write_text(overlay_ass(plan, opener, guest_half, total, st, labels), encoding="utf-8")
    fonts = work / "style_fonts"
    fonts.mkdir(exist_ok=True)
    shutil.copy2(FONTS / TITLE_FONT_FILE, fonts / TITLE_FONT_FILE)
    fl.append("[pic]ass=style_overlay.ass:fontsdir=style_fonts[vout]")

    # sound: the voices, then the end card; music under all of it, ducked while anyone speaks; -14 LUFS
    fl.append(f"[voice]apad=pad_dur={END_S}[vpad]")
    track = str(plan.get("music_track") or "").strip()
    from . import music
    if track and not Path(track).exists():
        track = ""
    if not track and music.on():
        track = next((t["path"] for t in music.tracks()), "")
    snd = end_sound()
    mix_in = ["[vpad]"]
    if track:
        inputs += ["-stream_loop", "-1", "-i", track]
        fl.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={total:.3f},volume=-17dB,"
                  f"afade=t=in:d=0.8,afade=t=out:st={total - 1.6:.3f}:d=1.6[mus];"
                  "[vpad]asplit[vkey][vmix];[mus][vkey]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[duck]")
        mix_in = ["[vmix]", "[duck]"]
        n += 1
    if snd:
        inputs += ["-i", str(snd)]
        ms = round((content + 0.05) * 1000)
        fl.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[sting]")
        mix_in.append("[sting]")
        n += 1
    if len(mix_in) > 1:
        fl.append("".join(mix_in) + f"amix=inputs={len(mix_in)}:duration=first:normalize=0[mixed]")
    else:
        fl.append(f"{mix_in[0]}anull[mixed]")
    fl.append(f"[mixed]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,atrim=duration={total:.3f}[aout]")

    script = work / "style_filter.txt"
    script.write_text(";\n".join(fl), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".styling.mp4")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", *inputs, *filter_script_args(script.name), "-map", "[vout]", "-map", "[aout]",
           "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    p = _run(cmd, cwd=work, timeout=6 * 3600)
    summary = {"parts": len(parts), "shots": len(shots), "pairs": sum(s.kind == "pair" for s in shots),
               "faces_found": sum(s.kind != "none" for s in shots), "cut_s": round(dur, 2), "reel_s": round(total, 2),
               "pauses_tightened_s": round(dur - content, 2), "opener": bool(opener), "music": Path(track).name if track else "",
               "logo": lg.name if lg else "", "end_sound": snd.name if snd else "", "title": plan.get("title") or [],
               "broll": {"moments": len(moments), "shown": k, "waiting_for_you": sum(m.get("status") == "waiting" for m in moments)}}
    summary.update({"opener_s": round(opener, 3), "content_s": round(content, 3), "broll_shown": broll_shown})
    (work / "style_plan.json").write_text(json.dumps({**summary, "keep": keep, "parts": [
        {"src": pt.src, "dur": pt.dur, "kind": pt.shot.kind, "zoom": pt.zoom, "cx": round(pt.shot.cx, 3)} for pt in parts]}, indent=1), encoding="utf-8")
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== the show's editing style on {dest.name}: exit {p.returncode} ===\n{json.dumps(summary)}\n{p.stderr[-2500:]}\n")
    if p.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise StyleProblem(f"FFmpeg could not make the styled reel: {p.stderr.strip()[-500:]}")
    tmp.replace(dest)
    summary["srt"] = retime_srt(srt_text, keep, opener) if srt_text else None
    summary["keep"] = keep
    return summary


def finish(output: Path, work: Path, made: list[Path], srt_text: str | None, log: Path | None = None) -> list[dict]:
    """After the script: style each new 16:9 reel cut, then put the show's captions on it."""
    from . import captions
    done, styled, st = [], [], settings()
    vids = [v for v in made if v.suffix.lower() in captions.VIDEO_EXT and ".captioning" not in v.name and ".styling" not in v.name
            and ".words" not in v.name]
    for v in vids:
        if not captions.wide(v):
            done.append({"file": v.name, "skipped": "already vertical: the script made its own layout"})
            continue
        own = v.with_suffix(".srt")
        text = own.read_text(encoding="utf-8", errors="replace") if own.exists() else (srt_text if len(vids) == 1 else None)
        if text:   # timed to the 16:9 cut: kept, so the style can be made again
            (work / "style_source.srt").write_text(text, encoding="utf-8")
        try:
            r = make(v, work, text, log)
        except StyleProblem as e:
            done.append({"file": v.name, "failed": str(e)})
            continue
        retimed = r.pop("srt", None)
        # big words behind the speaker: before the captions, so the show's captions go on top exactly as before
        from . import reel_words
        try:
            r["big_words"] = reel_words.add(v, work, read_plan(work), r, st.get("accent") or DEFAULTS["accent"], log)
        except Exception as e:  # noqa: BLE001 - a layer on top: never lose the reel for it
            r["big_words"] = {"words": 0, "failed": str(e)[:300]}
            if log:
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(f"\n=== big words skipped: {e} ===\n")
        r.pop("keep", None)
        if retimed:
            own.write_text(retimed, encoding="utf-8")
        done.append({"file": v.name, "style": r})
        styled.append(v)
    caps = captions.finish(output, work, styled, None, log, key="show") if styled and captions.available() else []
    return done + caps


def restyle(output: Path, work: Path, log: Path | None = None) -> list[dict]:
    """Make the style again from the kept 16:9 cut (after a new logo, music or setting), without cutting again."""
    src = work / SOURCE
    vids = [p for p in output.glob("*.mp4") if ".styling" not in p.name and ".captioning" not in p.name
            and ".words" not in p.name]
    if not src.exists() or len(vids) != 1:
        raise StyleProblem("There is no kept 16:9 cut for this reel.")
    srt_src = work / "style_source.srt"
    text = srt_src.read_text(encoding="utf-8") if srt_src.exists() else None
    shutil.copy2(src, vids[0])
    return finish(output, work, vids, text, log)
