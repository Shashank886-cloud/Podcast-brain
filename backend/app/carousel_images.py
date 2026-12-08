"""Carousel images from the episode video: a still from the moment each slide talks about, with the slide's
own words set on it, as ready-to-post 1080x1350 PNGs in three looks.

Nothing here writes to the dossier. The words come from the slide records exactly as they are (only the
**bold** marks are turned into emphasis); the stills come from the episode video at the slide's own
transcript times. Three candidate stills are grabbed per slide and the clearest is used until the
editor swaps it. Everything lands in Final Deliverables/Carousel images/<carousel> v<version>/.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

from . import change_request, store, timing
from .actions import _lock, now_ist
from .media import PLAYABLE
from .review import _claim_row
from .todo import Namer

W, H = 1080, 1350
STYLES = ("Bold", "Minimal", "Warm")
CANDIDATES = (0.2, 0.5, 0.8)  # where in the slide's stretch of the episode the three stills come from
FONTS = Path(__file__).parent / "fonts"
DEVA = re.compile(r"[ऀ-ॿ]")
VIDEO_EXT = PLAYABLE[:5]

LOOKS = {
    "Bold": {"bg": (16, 14, 26), "head": (255, 255, 255), "accent": (178, 172, 255), "body": (236, 234, 245),
             "foot": (200, 197, 214), "head_font": ("Manrope", "ExtraBold"), "emph_font": ("Inter", "Bold")},
    "Minimal": {"bg": (255, 255, 255), "head": (21, 19, 31), "accent": (91, 83, 214), "body": (74, 71, 96),
                "foot": (128, 125, 145), "head_font": ("Manrope", "ExtraBold"), "emph_font": ("Inter", "SemiBold")},
    "Warm": {"bg": (245, 237, 227), "head": (59, 42, 30), "accent": (194, 84, 27), "body": (92, 74, 60),
             "foot": (140, 118, 100), "head_font": ("Lora", "Bold"), "emph_font": ("Inter", "SemiBold")},
}


class CarouselProblem(Exception):
    pass


# ---------- where things are ----------

def _carousel(eid: dict, cid: str) -> dict:
    c = next((c for c in eid.get("carousels") or [] if c.get("carousel_id") == cid), None)
    if not c:
        raise KeyError(cid)
    return c


def folder(ep: str, c: dict) -> Path:
    return store.episode_dir(ep) / "Final Deliverables" / "Carousel images" / f"{c['carousel_id']} v{c.get('object_version')}"


def episode_video(ep: str) -> Path | None:
    """The episode video in Source Media: an imported VIDEO first, else any video file there."""
    src = store.episode_dir(ep) / "Source Media"
    if not src.is_dir():
        return None
    for rec in sorted(src.glob("*.import.json")):
        try:
            r = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if r.get("kind") == "VIDEO" and (src / r.get("file_name", "")).is_file():
            return src / r["file_name"]
    vids = sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT)
    return vids[0] if vids else None


def _rel(ep: str, p: Path) -> str:
    return str(p.relative_to(store.episode_dir(ep)))


def _state(d: Path) -> dict:
    f = d / "carousel.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _save_state(d: Path, st: dict) -> None:
    (d / "carousel.json").write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------- stills ----------

def moments(eid: dict, c: dict) -> dict[str, list[int]]:
    """Slide id -> three times (ms) inside the first stretch of the episode the slide draws on."""
    t = timing.timings(eid)
    out = {}
    for sid in c.get("slide_ids") or []:
        rs = (t.get(sid) or {}).get("ranges") or []
        if not rs:
            continue
        s, e = rs[0]["start_ms"], rs[0]["end_ms"]
        e = e if e is not None and e > s else s + 6000
        out[sid] = [int(s + (e - s) * f) for f in CANDIDATES]
    return out


def grab(video: Path, ms: int, dest: Path) -> bool:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise CarouselProblem("FFmpeg isn't installed on this computer, so stills can't be taken from the video.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run([exe, "-v", "error", "-y", "-ss", f"{ms / 1000:.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale='min(1600,iw)':-2", "-q:v", "2", str(dest)], capture_output=True, timeout=120)
    return p.returncode == 0 and dest.exists() and dest.stat().st_size > 0


def clarity(path: Path) -> dict:
    """How sharp and how well lit a still is. Sharpness is the average edge strength; a very dark or very
    bright frame counts for less."""
    g = Image.open(path).convert("L")
    g.thumbnail((480, 480))
    sharp = ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).mean[0]
    light = ImageStat.Stat(g).mean[0]
    score = sharp * (0.35 if light < 40 or light > 225 else 1.0)
    return {"score": round(score, 2), "light": round(light, 1), "dark": light < 40}


# ---------- words ----------

def runs(text: str) -> list[tuple[str, bool]]:
    """'a **b** c' -> [('a ', False), ('b', True), (' c', False)]."""
    parts = re.split(r"\*\*", text or "")
    return [(p, i % 2 == 1) for i, p in enumerate(parts) if p]


def _quoted(direction: str, key: str) -> tuple[str, list[str]]:
    m = re.search(key + r":([^|]*)", direction or "")
    seg = m.group(1) if m else ""
    return seg, re.findall(r"'([^']{3,})'", seg)


def split_slide(s: dict) -> dict:
    """Headline, body paragraphs, and the footer line the slide's own direction asks for (a disclaimer or
    attribution set as the last line), taken out of the body so it can sit at the foot."""
    paras = [p.strip() for p in (s.get("body_text") or "").split("\n") if p.strip()]
    foot = []
    vd = s.get("visual_direction") or ""
    dis, _ = _quoted(vd, "DISCLAIMER")
    att, att_q = _quoted(vd, "ATTRIBUTION")
    if "footer" in dis and ("last" in dis) and paras:
        foot.append(paras.pop())
    if "footer" in att:
        for q in att_q:
            hit = next((p for p in paras if re.sub(r"\*\*", "", p).strip() == q.strip()), None)
            if hit:
                paras.remove(hit)
                foot.insert(0, hit)
    return {"headline": s.get("headline") or "", "body": paras, "foot": [re.sub(r"\*\*", "", f) for f in foot]}


# ---------- drawing ----------

_font_cache: dict = {}


def font(family: str, weight: str, size: int, text: str = "") -> ImageFont.FreeTypeFont:
    if DEVA.search(text or ""):
        family = "NotoSansDevanagari"
    key = (family, weight, size)
    if key not in _font_cache:
        f = ImageFont.truetype(str(FONTS / f"{family}.ttf"), size)
        names = [n.decode() if isinstance(n, bytes) else n for n in f.get_variation_names()]
        f.set_variation_by_name(weight if weight in names else names[min(len(names) - 1, 3)])
        _font_cache[key] = f
    return _font_cache[key]


def _wrap(paragraph: str, width: int, size: int, fam: tuple, emph_fam: tuple, draw: ImageDraw.ImageDraw):
    """Lay out one paragraph as lines of (word, emphasised, font, x)."""
    words = []
    for text, em in runs(paragraph):
        for w in re.findall(r"\S+|\s+", text):
            words.append((w, em))
    lines, line, x = [], [], 0
    space = draw.textlength(" ", font=font(*fam, size))
    for w, em in words:
        if w.isspace():
            if line:
                x += space
            continue
        f = font(*(emph_fam if em else fam), size, w)
        wl = draw.textlength(w, font=f)
        if line and x + wl > width:
            lines.append(line)
            line, x = [], 0
        line.append((w, em, f, x))
        x += wl
    if line:
        lines.append(line)
    return lines


def _block(parts: list[tuple[str, tuple, tuple, int, float]], width: int, draw, heads: int = 1):
    """parts: (text, family, emphasis family, size, line height) -> laid-out lines and total height."""
    out, total = [], 0
    for i, (text, fam, efam, size, lh) in enumerate(parts):
        ls = _wrap(text, width, size, fam, efam, draw)
        out.append((ls, size, lh))
        gap = 0.18 if i + 1 < heads else 0.55
        total += int(len(ls) * size * lh) + (int(size * gap) if i < len(parts) - 1 else 0)
    return out, total


def _fit(head: str, body: list[str], width: int, height: int, look: dict, draw, big: tuple, small: tuple):
    """Largest sizes (headline, body) that fit the box; the last try is at the smallest readable size."""
    hmax, hmin = big
    bmax, bmin = small
    steps = 10
    for i in range(steps + 1):
        hs = int(hmax - (hmax - hmin) * i / steps)
        bs = int(bmax - (bmax - bmin) * i / steps)
        heads = [h for h in head.split("\n") if h.strip()] or [""]
        parts = [(h, look["head_font"], look["head_font"], hs, 1.12) for h in heads] + \
                [(p, ("Inter", "Regular"), look["emph_font"], bs, 1.36) for p in body]
        laid, total = _block(parts, width, draw, len(heads))
        if total <= height:
            return laid, total, True
    return laid, total, False


def _draw_block(draw, laid, x0, y0, look, head_colour, body_colour, heads: int = 1):
    y = y0
    for idx, (lines, size, lh) in enumerate(laid):
        is_head = idx < heads
        base = head_colour if is_head else body_colour
        for line in lines:
            for w, em, f, x in line:
                draw.text((x0 + x, y), w, font=f, fill=look["accent"] if em else base)
            y += int(size * lh)
        y += int(size * (0.18 if is_head and idx + 1 < heads else 0.55))
    return y


def _cover(img: Image.Image, w: int, h: int, focus_y: float = 0.4) -> Image.Image:
    r = max(w / img.width, h / img.height)
    im = img.resize((max(w, round(img.width * r)), max(h, round(img.height * r))), Image.LANCZOS)
    left = (im.width - w) // 2
    top = int((im.height - h) * focus_y)
    return im.crop((left, top, left + w, top + h))


def _rounded(img: Image.Image, radius: int) -> Image.Image:
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(m)
    return out


def _gradient(w: int, h: int, colour, start: float, end_alpha: int) -> Image.Image:
    g = Image.new("L", (1, h))
    for y in range(h):
        t = max(0.0, (y / h - start) / (1 - start))
        g.putpixel((0, y), int(end_alpha * min(1.0, t ** 0.9)))
    alpha = g.resize((w, h))
    layer = Image.new("RGBA", (w, h), colour + (0,))
    layer.putalpha(alpha)
    return layer


def _footer(draw, look, n: int, total: int, foot: list[str], y: int, pad: int):
    f = font("Inter", "Medium", 26)
    page = f"{n}/{total}"
    draw.text((W - pad - draw.textlength(page, font=f), y), page, font=f, fill=look["foot"])
    if foot:
        text = "  ·  ".join(foot)
        lines = _wrap(text, W - 2 * pad - 110, 26, ("Inter", "Medium"), ("Inter", "Medium"), draw)
        yy = y - (len(lines) - 1) * 34
        for line in lines:
            for w, _, ff, x in line:
                draw.text((pad + x, yy), w, font=ff, fill=look["foot"])
            yy += 34
        return (len(lines) - 1) * 34
    return 0


def render(style: str, still: Path | None, slide: dict, n: int, total: int) -> tuple[Image.Image, bool]:
    """One slide in one look. Returns the image and whether the words fit at a readable size."""
    look = LOOKS[style]
    parts = split_slide(slide)
    canvas = Image.new("RGB", (W, H), look["bg"])
    draw = ImageDraw.Draw(canvas)
    pad = 84
    photo = Image.open(still).convert("RGB") if still else Image.new("RGB", (1600, 900), (60, 58, 70))
    foot_lines = len(_wrap("  ·  ".join(parts["foot"]), W - 2 * pad - 110, 26, ("Inter", "Medium"), ("Inter", "Medium"), draw)) \
        if parts["foot"] else 0
    foot_room = 40 + 34 * foot_lines + (24 if foot_lines else 0)
    heads = max(1, len([h for h in parts["headline"].split("\n") if h.strip()]))

    if style == "Bold":
        canvas.paste(_cover(photo, W, H, 0.3))
        canvas = canvas.convert("RGBA")
        canvas.alpha_composite(_gradient(W, H, look["bg"], 0.22, 236))
        canvas = canvas.convert("RGB")
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((pad, pad, pad + 64, pad + 10), fill=look["accent"])
        box_h = int(H * 0.56) - foot_room
        laid, used, fits = _fit(parts["headline"], parts["body"], W - 2 * pad, box_h, look, draw, (86, 50), (36, 25))
        _draw_block(draw, laid, pad, H - pad - foot_room - used, look, look["head"], look["body"], heads)
    elif style == "Minimal":
        ph = 600
        canvas.paste(_rounded(_cover(photo, W - 2 * 64, ph, 0.35), 28), (64, 64), _rounded(_cover(photo, W - 2 * 64, ph, 0.35), 28))
        draw.rectangle((pad, 64 + ph + 52, pad + 48, 64 + ph + 58), fill=look["accent"])
        top = 64 + ph + 92
        laid, used, fits = _fit(parts["headline"], parts["body"], W - 2 * pad, H - top - pad - foot_room, look, draw,
                                (68, 42), (32, 24))
        _draw_block(draw, laid, pad, top, look, look["head"], look["body"], heads)
    else:  # Warm
        ph = 690
        canvas.paste(_cover(photo, W, ph, 0.35))
        canvas = canvas.convert("RGBA")
        fade = Image.new("RGBA", (W, H), look["bg"] + (0,))
        fade.alpha_composite(_gradient(W, 260, look["bg"], 0.0, 255), (0, ph - 260))
        canvas.alpha_composite(fade)
        canvas = canvas.convert("RGB")
        draw = ImageDraw.Draw(canvas)
        top = ph - 40
        laid, used, fits = _fit(parts["headline"], parts["body"], W - 2 * pad, H - top - pad - foot_room, look, draw,
                                (72, 44), (32, 24))
        _draw_block(draw, laid, pad, top, look, look["head"], look["body"], heads)

    _footer(draw, look, n, total, parts["foot"], H - pad + 26 - 30, pad)
    return canvas, fits


# ---------- the words check ----------

def word_checks(eid: dict, c: dict, slide: dict, fits: dict[str, bool], still: dict | None) -> list[dict]:
    nm = Namer(eid)
    out = []
    if not all(fits.values()):
        bad = [s for s, ok in fits.items() if not ok]
        out.append({"tone": "red", "text": f"Too many words to fit at a readable size in {', '.join(bad)}. Shorten the slide."})
    for txt in [slide.get("headline") or "", slide.get("body_text") or ""]:
        if txt.count("**") % 2:
            out.append({"tone": "amber", "text": "The bold marks don't pair up, so part of the text may be emphasised by mistake."})
            break
    claims = {x["claim_id"]: x for x in eid.get("factual_claims") or []}
    signed = {a["object_id"] for a in eid.get("approvals") or []
              if a.get("approval_status") == "APPROVED" and a.get("approval_type") == "FACTUAL_VERIFICATION"}
    pres = {p["claim_id"]: p for p in slide.get("claim_presentations") or []}
    for cid in dict.fromkeys((slide.get("claim_ids") or []) + list(pres)):
        if cid in claims:
            row = _claim_row(claims[cid], pres.get(cid), nm, cid in signed)
            if row["tone"] != "green":
                out.append({"tone": row["tone"], "text": f"“{row['said']}”: {row['verdict']}"})
    if still and still.get("dark"):
        out.append({"tone": "amber", "text": "The picture is dark. Swap in another still."})
    return out


# ---------- what the screen shows ----------

def status(ep: str, cid: str) -> dict:
    eid = store.load_eid(ep)
    c = _carousel(eid, cid)
    v = c.get("object_version")
    d = folder(ep, c)
    st = _state(d)
    video = episode_video(ep)
    slides_by = {s["slide_id"]: s for s in eid.get("slides") or []}
    t = timing.timings(eid)
    aprs = {a["approval_type"] for a in eid.get("approvals") or [] if a.get("approval_status") == "APPROVED"
            and a.get("object_id") == cid and str(a.get("object_version")) == str(v)}
    asked = change_request.open_for(ep, eid).get(cid)
    rows = []
    sids = [s for s in c.get("slide_ids") or [] if s in slides_by]
    for n, sid in enumerate(sids, 1):
        s = slides_by[sid]
        info = (st.get("slides") or {}).get(sid) or {}
        cands = info.get("candidates") or []
        pick = info.get("pick", 0)

        def url(rel):
            f = store.episode_dir(ep) / rel
            return {"path": rel, "v": int(f.stat().st_mtime)} if f.exists() else None
        rng = ((t.get(sid) or {}).get("ranges") or [None])[0]
        rows.append({"id": sid, "n": n, "headline": re.sub(r"\*\*", "", s.get("headline") or ""),
                     "when": timing.range_text(rng) if rng else None,
                     "candidates": [{**(url(x["path"]) or {}), "ms": x["ms"], "at": timing.clock(x["ms"]),
                                     "score": x["score"], "dark": x["dark"]} for x in cands],
                     "pick": pick,
                     "images": {sty: url(info["images"][sty]) for sty in STYLES if info.get("images", {}).get(sty)},
                     "checks": info.get("checks") or []})
    made = bool(st.get("made_at"))
    reds = sum(1 for r in rows for ch in r["checks"] if ch["tone"] == "red")
    ambers = sum(1 for r in rows for ch in r["checks"] if ch["tone"] == "amber")
    notes = []
    if "EDITORIAL" not in aprs:
        notes.append({"tone": "amber", "text": "These words aren't approved yet. Approve the carousel before you post it."})
    elif "PUBLICATION" not in aprs:
        notes.append({"tone": "amber", "text": "Approved, but not marked OK to post yet."})
    else:
        notes.append({"tone": "green", "text": "Approved and OK to post."})
    if asked:
        notes.append({"tone": "amber", "text": "You asked for changes. Make the images again once Claude has revised the carousel."})
    return {
        "carousel_id": cid, "version": v, "video": video.name if video else None,
        "can_make": bool(video) and bool(shutil.which("ffmpeg")),
        "why_not": None if video else "Add the episode video under Media first. The stills come from it.",
        "made": made, "made_at": st.get("made_at"), "styles": list(STYLES), "style": st.get("style", "Bold"),
        "folder": _rel(ep, d), "slides": rows, "notes": notes,
        "summary": (None if not made else
                    "Every slide passed the words check." if not reds and not ambers else
                    f"{reds} slide problem{'s' if reds != 1 else ''} to fix and {ambers} to look at." if reds else
                    f"{ambers} thing{'s' if ambers != 1 else ''} to look at before you post."),
        "ready": made and not reds,
    }


def _render_slide(ep: str, eid: dict, c: dict, d: Path, st: dict, sid: str, n: int, total: int) -> None:
    s = next(x for x in eid.get("slides") or [] if x["slide_id"] == sid)
    info = st["slides"].setdefault(sid, {})
    cands = info.get("candidates") or []
    pick = info.get("pick", 0)
    still = store.episode_dir(ep) / cands[pick]["path"] if cands else None
    fits, images = {}, {}
    for sty in STYLES:
        img, ok = render(sty, still, s, n, total)
        out = d / sty / f"{c['carousel_id']}_slide_{n:02d}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, "PNG", compress_level=6)
        fits[sty], images[sty] = ok, _rel(ep, out)
    info["images"] = images
    info["checks"] = word_checks(eid, c, s, fits, cands[pick] if cands else None)


def make(ep: str, cid: str, style: str | None = None) -> dict:
    """Grab the stills (once per carousel version) and draw every slide in every look."""
    eid = store.load_eid(ep)
    c = _carousel(eid, cid)
    video = episode_video(ep)
    if not video:
        raise CarouselProblem("Add the episode video under Media first. The stills come from it.")
    d = folder(ep, c)
    with _lock:
        d.mkdir(parents=True, exist_ok=True)
        st = _state(d)
        st.setdefault("slides", {})
        times = moments(eid, c)
        sids = [s for s in c.get("slide_ids") or [] if any(x["slide_id"] == s for x in eid.get("slides") or [])]
        for sid in sids:
            info = st["slides"].setdefault(sid, {})
            if info.get("candidates"):
                continue
            cands = []
            for i, ms in enumerate(times.get(sid) or []):
                p = d / "_stills" / f"{sid}_{'abc'[i]}.jpg"
                if grab(video, ms, p):
                    cands.append({"path": _rel(ep, p), "ms": ms, **clarity(p)})
            info["candidates"] = cands
            info["pick"] = max(range(len(cands)), key=lambda i: cands[i]["score"]) if cands else 0
        for n, sid in enumerate(sids, 1):
            _render_slide(ep, eid, c, d, st, sid, n, len(sids))
        st.update({"carousel_id": cid, "version": c.get("object_version"), "video": video.name,
                   "made_at": now_ist(), "style": style if style in STYLES else st.get("style", "Bold")})
        _save_state(d, st)
    return status(ep, cid)


def pick(ep: str, cid: str, sid: str, idx: int) -> dict:
    eid = store.load_eid(ep)
    c = _carousel(eid, cid)
    d = folder(ep, c)
    with _lock:
        st = _state(d)
        info = (st.get("slides") or {}).get(sid)
        if not info or not info.get("candidates"):
            raise CarouselProblem("Make the images first, then swap stills.")
        if not 0 <= idx < len(info["candidates"]):
            raise CarouselProblem("That still isn't one of this slide's choices.")
        info["pick"] = idx
        sids = [s for s in c.get("slide_ids") or [] if s in st["slides"]]
        _render_slide(ep, eid, c, d, st, sid, sids.index(sid) + 1, len(sids))
        _save_state(d, st)
    return status(ep, cid)


def set_style(ep: str, cid: str, style: str) -> dict:
    if style not in STYLES:
        raise CarouselProblem(f"Choose one of {', '.join(STYLES)}.")
    eid = store.load_eid(ep)
    d = folder(ep, _carousel(eid, cid))
    with _lock:
        st = _state(d)
        st["style"] = style
        if st.get("slides"):
            _save_state(d, st)
    return status(ep, cid)


def zip_bytes(ep: str, cid: str, style: str) -> tuple[bytes, str]:
    eid = store.load_eid(ep)
    c = _carousel(eid, cid)
    d = folder(ep, c) / style
    files = sorted(d.glob("*.png")) if style in STYLES and d.is_dir() else []
    if not files:
        raise CarouselProblem("Make the images first.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(f, f.name)
    return buf.getvalue(), f"{cid}_v{c.get('object_version')}_{style}.zip"
