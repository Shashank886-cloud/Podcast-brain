"""Big words behind the speaker (Shashank, 2026-12-17: "this is good add it", after the sample on Ritu's reel 5).

A few key words of a reel are shown big, in Inter ExtraBold, in the open space of the room, and the speaker stays in
front of them: their head and hair cover a little of the word, so it looks like it sits behind them. Each word is
placed where the speaker hides at most a few percent of it while it is on screen ("Can we do something so the words
are not hidden?"), and it is made smaller rather than covered.

How: the person is cut out of each frame with Google's MediaPipe selfie segmenter (a 250 KB model, Apache-2.0, in
models/), run through OpenCV, which the editing style already installs, so nothing new is set up on the Mac. Which
words, and when, comes from the production script's style.json ("big_words"); the console only does the picture.

Where it goes: after the editing style and before the show's captions, so the captions are drawn exactly as before,
on top. Never during the opener, the b-roll or the end card, and never in the captions' place (reel_style.layout's
rule: nothing overlaps). Speed: one more encode of the reel plus about 15 ms a frame for the cut-out while a word is
on screen, so a minute or two per reel on an Intel MacBook Air.
"""
from __future__ import annotations

import json
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from . import reel_style as rs

MODEL = Path(__file__).with_name("models") / "selfie_segmenter.tflite"
FONT = rs.FONTS / rs.TITLE_FONT_FILE
NET = 256                          # the model looks at 256x256
Q = 4                              # placement is worked out at a quarter of the reel's size
TOP = 130                          # clear of the phone's own buttons at the top
BOTTOM = rs.CAPTION_BOX[1] - 40    # clear of the show's captions
SIDE = 36
MAX_SIZE, MIN_SIZE, STEP = 300, 96, 12
MAX_HIDDEN = 0.06                  # the speaker may cover at most this share of a word
PREFER_Y = 300                     # a word sits high, near the top of the head, when it can
POP_S, FADE_S = 0.13, 0.10
MAX_WORDS_PER_REEL = 12

RULES = (
    "BIG WORDS (a few key words are shown big behind the speaker, the way the show's reels do it). In style.json give "
    "\"big_words\": a list, each {\"word\" (ONE word as it is said, or two short ones joined by a hyphen like "
    "\"SELF-TALK\"; capitals, Roman script, at most 12 letters), \"from_s\", \"to_s\" (seconds in YOUR 16:9 cut, from "
    "when the word is said for 0.6 to 2 s), \"gold\" (true for the most important ones, about half)}. Pick the words "
    "that carry the line (a belief, a number, a feeling, a name), about one every 3 to 6 s; none in the first 3 s (the "
    "opener) or the last 2 s, and none during a b-roll moment.")


class WordsProblem(Exception):
    pass


@lru_cache(maxsize=1)
def _net():
    try:
        import cv2  # noqa: PLC0415
    except ImportError:
        return None
    if not MODEL.exists():
        return None
    try:
        return cv2.dnn.readNet(str(MODEL))
    except Exception:  # noqa: BLE001 - an OpenCV without the TFLite reader: no big words, nothing else changes
        return None


def available() -> bool:
    return _net() is not None


def on() -> bool:
    return bool(rs.settings().get("big_words", True)) and available()


def instructions() -> str:
    return ("\n" + RULES) if bool(rs.settings().get("big_words", True)) else ""


def person(rgb256):
    """How sure the model is that each pixel is the speaker (256x256, 0..1), sharpened so hair edges stay crisp."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    net = _net()
    net.setInput(cv2.dnn.blobFromImage(rgb256, 1 / 255.0, (NET, NET)))
    m = np.squeeze(net.forward()).astype(np.float32)
    if m.ndim == 3:
        m = m[0] if m.shape[0] < 5 else m[..., 0]
    return np.clip((m - 0.3) / 0.4, 0, 1)


# ------------------------------------------------------------------ which words, when

def _clean(word) -> str:
    w = "".join(c for c in str(word or "").upper() if c.isalnum() or c in "-'&%₹$")
    return w[:14]


def pick(plan: dict, summary: dict) -> list[dict]:
    """The plan's big words on the finished reel's timeline, kept away from the opener, b-roll and end card."""
    keep = [tuple(k) for k in summary.get("keep") or []]
    if not keep:
        return []
    tmap = rs.timeline_map(keep)
    opener, content = float(summary.get("opener_s") or 0), float(summary.get("content_s") or 0)
    busy = [(float(a), float(b)) for a, b in summary.get("broll_shown") or []]
    out: list[dict] = []
    for w in plan.get("big_words") or []:
        if not isinstance(w, dict):
            continue
        word = _clean(w.get("word"))
        try:
            a, b = tmap(float(w.get("from_s"))), tmap(float(w.get("to_s")))
        except (TypeError, ValueError):
            continue
        if not word or a is None or b is None:
            continue
        a, b = max(a, opener + 0.15), min(b, a + 2.2, content - 0.25)
        if b - a < 0.45 or any(a < y + 0.1 and x < b + 0.1 for x, y in busy):
            continue
        if out and a < out[-1]["b"] + 0.1:          # one word at a time
            a = out[-1]["b"] + 0.1
            if b - a < 0.45:
                continue
        out.append({"word": word, "a": round(a, 3), "b": round(b, 3), "gold": bool(w.get("gold"))})
        if len(out) >= MAX_WORDS_PER_REEL:
            break
    return out


# ------------------------------------------------------------------ where each word goes

@lru_cache(maxsize=64)
def _glyph(word: str, size: int):
    """The word's letters (full size, 'L'), cropped to their box, with where its box starts relative to the anchor."""
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
    f = ImageFont.truetype(str(FONT), size)
    x0, y0, x1, y1 = f.getbbox(word)
    img = Image.new("L", (x1 - x0 + 2, y1 - y0 + 2), 0)
    ImageDraw.Draw(img).text((1 - x0, 1 - y0), word, font=f, fill=255)
    return img


def place(word: str, masks: list, W: int = rs.W, H: int = rs.H) -> dict | None:
    """The biggest size, and a spot, where the speaker covers at most MAX_HIDDEN of the word in any of its frames.
    masks: the speaker in each frame of the word (256x256, 0..1). None when nowhere works."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    if not masks:
        return None
    qw, qh = W // Q, H // Q
    union = np.zeros((qh, qw), np.float32)
    for m in masks[::2] or masks:
        union = np.maximum(union, (cv2.resize(m, (qw, qh), interpolation=cv2.INTER_LINEAR) > 0.5).astype(np.float32))
    union = cv2.dilate(union, np.ones((3, 3), np.uint8))       # a little room for the frames in between
    for size in range(MAX_SIZE, MIN_SIZE - 1, -STEP):
        g = _glyph(word, size)
        if g.width > W - 2 * SIDE:
            continue
        t = (np.asarray(g.resize((max(1, g.width // Q), max(1, g.height // Q)))) > 100).astype(np.float32)
        n = float(t.sum())
        if n < 1:
            return None
        hid = cv2.matchTemplate(union, t, cv2.TM_CCORR) / n      # share hidden, for every top-left corner
        th, tw = t.shape
        ys, xs = np.mgrid[0:hid.shape[0], 0:hid.shape[1]]
        ok = ((hid <= MAX_HIDDEN) & (ys * Q >= TOP) & ((ys + th) * Q <= BOTTOM)
              & (xs * Q >= SIDE) & ((xs + tw) * Q <= W - SIDE))
        if not ok.any():
            continue
        cost = np.abs((ys + th / 2) * Q - PREFER_Y) + 0.5 * np.abs((xs + tw / 2) * Q - W / 2) + hid * 400
        cost[~ok] = np.inf
        y, x = np.unravel_index(int(np.argmin(cost)), cost.shape)
        return {"size": size, "x": int(x * Q), "y": int(y * Q), "w": g.width, "h": g.height,
                "hidden": round(float(hid[y, x]), 3)}
    return None


# ------------------------------------------------------------------ the picture

def _frames(video: Path, a: float, b: float, size: tuple[int, int]):
    """The reel's frames from a to b, as RGB arrays of the given size."""
    import numpy as np  # noqa: PLC0415
    w, h = size
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(video),
                        "-vf", f"scale={w}:{h}:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=600)
    raw = p.stdout
    n = len(raw) // (w * h * 3)
    return [np.frombuffer(raw, np.uint8, w * h * 3, k * w * h * 3).reshape(h, w, 3) for k in range(n)]


def _layer(word: str, size: int, scale: float):
    """The word at this size (and pop-in scale) with its soft shadow, as two 'L' arrays on the same canvas."""
    import numpy as np  # noqa: PLC0415
    from PIL import Image, ImageFilter  # noqa: PLC0415
    g = _glyph(word, max(8, int(round(size * scale))))
    pad = size // 6
    canvas = Image.new("L", (g.width + 2 * pad, g.height + 2 * pad), 0)
    canvas.paste(g, (pad, pad))
    small = canvas.resize((max(1, canvas.width // 4), max(1, canvas.height // 4)))
    shadow = small.filter(ImageFilter.GaussianBlur(3)).resize(canvas.size)
    return np.asarray(canvas, np.uint16), (np.asarray(shadow, np.uint16) * 150) // 255, pad


def add(video: Path, work: Path, plan: dict, summary: dict, accent: str, log: Path | None = None) -> dict:
    """Draws the plan's big words behind the speaker in the finished (not yet captioned) reel, in place."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    t0 = time.time()
    if not on():
        return {"words": 0, "why": "off" if available() else "the cut-out model can't be loaded"}
    words = pick(plan, summary)
    info = rs.probe(video)
    W, H = info["w"], info["h"]
    if not words or (W, H) != (rs.W, rs.H):
        return {"words": 0}
    fps = rs.FPS
    placed, skipped = [], []
    for w in words:
        masks = [person(f) for f in _frames(video, w["a"], w["b"], (NET, NET))]
        spot = place(w["word"], masks, W, H)
        if not spot:
            skipped.append(w["word"])
            continue
        placed.append({**w, **spot, "f0": int(round(w["a"] * fps)), "masks": masks})
    if not placed:
        return {"words": 0, "skipped": skipped}

    gold = np.array([int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], np.uint16)
    white = np.array([255, 255, 255], np.uint16)
    tmp = video.with_name(video.stem + ".words.mp4")
    dec = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-i", str(video), "-map", "0:v", "-map", "1:a?", "-c:v", "libx264",
                            "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                            str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    size = W * H * 3
    i = 0
    try:
        while True:
            raw = dec.stdout.read(size)
            if len(raw) < size:
                break
            t = i / fps
            cur = next((p for p in placed if p["a"] <= t < p["b"]), None)
            if cur is not None:
                frame = np.frombuffer(raw, np.uint8).reshape(H, W, 3).copy()
                age, left = t - cur["a"], cur["b"] - t
                k = min(1.0, age / POP_S)
                scale = 0.86 + 0.14 * (1 - (1 - k) ** 3)
                fade = min(1.0, left / FADE_S)
                txt, sh, pad = _layer(cur["word"], cur["size"], scale)
                cx, cy = cur["x"] + cur["w"] / 2, cur["y"] + cur["h"] / 2      # the pop grows from the middle
                x0, y0 = int(round(cx - txt.shape[1] / 2)), int(round(cy - txt.shape[0] / 2))
                xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + txt.shape[1]), min(H, y0 + txt.shape[0])
                if xb > xa and yb > ya:
                    txt = txt[ya - y0:yb - y0, xa - x0:xb - x0]
                    sh = sh[ya - y0:yb - y0, xa - x0:xb - x0]
                    m = cur["masks"][min(len(cur["masks"]) - 1, i - cur["f0"])]
                    full = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR)[ya:yb, xa:xb]
                    front = (full * 255).astype(np.uint16)[..., None]          # the speaker, in front
                    a_txt = (txt[..., None] * int(fade * 255)) // 255
                    a_sh = (sh[..., None] * int(fade * 255)) // 255
                    region = frame[ya:yb, xa:xb].astype(np.uint16)
                    col = gold if cur["gold"] else white
                    out = region * (255 - a_sh) // 255
                    out = (out * (255 - a_txt) + col * a_txt) // 255
                    out = (out * (255 - front) + region * front) // 255
                    frame[ya:yb, xa:xb] = out.astype(np.uint8)
                raw = frame.tobytes()
            enc.stdin.write(raw)
            i += 1
    finally:
        enc.stdin.close()
        dec.stdout.close()
        dec.wait()
        err = enc.stderr.read().decode(errors="replace")
        enc.wait()
    if enc.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise WordsProblem(f"FFmpeg could not add the big words: {err.strip()[-400:]}")
    tmp.replace(video)
    done = {"words": len(placed), "skipped": skipped, "seconds": round(time.time() - t0, 1),
            "placed": [{k: p[k] for k in ("word", "a", "b", "size", "x", "y", "w", "h", "hidden", "gold")} for p in placed]}
    (work / "big_words.json").write_text(json.dumps(done, indent=1), encoding="utf-8")
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== big words behind the speaker on {video.name} ===\n{json.dumps(done)}\n")
    return done
