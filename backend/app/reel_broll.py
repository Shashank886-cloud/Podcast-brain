"""B-roll for the show's reels (Shashank, 2026-12-14): Claude marks the moments in each reel that get b-roll.

Two kinds of moment:
  * stock: a picture of what is being said (a cassette player, a city at night). Filled by itself: first from the
    show's own B-roll Library folder (matched by file name), then from Wikimedia Commons (free licences, no key:
    Pexels and Pixabay both refused him a key). Every Commons clip's licence is checked and its credit saved.
  * real: footage only the show can supply (a named person such as Tony Robbins, a book cover, a company's own
    video). It is asked for on the to-do with a "drop a clip here" box; until it comes, a freely licensed photo
    from Commons stands in if there is one, otherwise the speaker stays on screen.
Any moment can be swapped for the next candidate from reel review. Adding a clip or swapping remakes the reel's
style from the kept 16:9 cut (no new cut).

Everything for one reel lives in its work folder: broll.json (the moments, their candidates and picks),
broll/ (downloaded and supplied clips, thumbnails) and broll_credits.txt.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from . import config

STATE = "broll.json"
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
IMAGE = (".jpg", ".jpeg", ".png", ".webp")
COMMONS = "https://commons.wikimedia.org/w/api.php"
AGENT = "PodcastBrain/1.0 (local reel editor; uses the Commons API to find freely licensed b-roll)"
FREE = re.compile(r"^(cc0|public domain|pd\b|pd-|cc[ -]by(-sa)?[ -]?\d)", re.I)
MIN_S, MAX_S = 1.2, 5.0          # one b-roll moment
_locks: dict[str, threading.Lock] = {}


class BrollProblem(Exception):
    pass


def library() -> Path:
    """The show's own b-roll: drop clips or pictures here, named by what they show (city-night.mp4, cassette.jpg)."""
    d = config.library() / "B-roll Library"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ the moments Claude marked

def moments(plan: dict, dur: float) -> list[dict]:
    """The b-roll moments from style.json, checked: inside the cut, at most MAX_S long, not overlapping."""
    out = []
    for i, m in enumerate(plan.get("broll") or []):
        if not isinstance(m, dict):
            continue
        try:
            a, b = float(m.get("from_s")), float(m.get("to_s"))
        except (TypeError, ValueError):
            continue
        a, b = max(0.0, a), min(dur, b, a + MAX_S)
        if b - a < MIN_S or any(a < o["to_s"] and b > o["from_s"] for o in out):
            continue
        real = str(m.get("real") or "").strip()
        out.append({"n": len(out) + 1, "from_s": round(a, 2), "to_s": round(b, 2), "words": str(m.get("words") or "")[:200],
                    "kind": "real" if real else "stock", "need": real[:200], "search": str(m.get("search") or "")[:80],
                    "label": str(m.get("label") or "")[:40]})
    return out


def load(work: Path) -> list[dict]:
    p = work / STATE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    except ValueError:
        return []


def save(work: Path, ms: list[dict]) -> None:
    (work / STATE).write_text(json.dumps(ms, indent=1, ensure_ascii=False), encoding="utf-8")
    credits = [f"{(m['credit']['title'] + ' by ') if m['credit'].get('title') else 'By '}{m['credit']['author']} ({m['credit']['license']})"
               + (f", {m['credit']['url']}" if m['credit'].get('url') else "")
               for m in ms if (m.get("credit") or {}).get("license")]
    (work / "broll_credits.txt").write_text("\n".join(credits) + ("\n" if credits else ""), encoding="utf-8")


# ------------------------------------------------------------------ finding candidates

def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def library_dirs() -> list[tuple[Path, str]]:
    """The B-roll Library, then the "Back from <app>" folder of each app connected in Settings (tools.py)."""
    from . import tools
    out = [(library(), "your B-roll Library")]
    for t in tools.all_tools():
        if t["how"] == "folder" and t["on"] and {"broll_video", "broll_image"} & set(t["uses"]):
            out.append((Path(t["folders"]["back"]), f"your {t['name']} folder"))
    return out


def from_library(query: str) -> list[dict]:
    want = _words(query)
    if not want:
        return []
    scored = []
    for d, who in library_dirs():
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.suffix.lower() in VIDEO + IMAGE:
                hit = len(want & _words(p.stem.replace("-", " ").replace("_", " ")))
                if hit:
                    scored.append((hit, p, who))
    scored.sort(key=lambda x: (-x[0], x[1].name))
    return [{"source": "library", "file": str(p), "type": "video" if p.suffix.lower() in VIDEO else "image",
             "credit": {"title": p.stem, "author": who, "license": "", "url": ""}} for _, p, who in scored[:3]]


def from_tools(query: str, want: str, fetch=None) -> list[dict]:
    """Stock from every tool the team switched on in Settings for this kind of b-roll. A tool that fails gives nothing."""
    from . import tools
    out = []
    for tid in tools.switched_on("broll_video" if want == "video" else "broll_image"):
        try:
            out += tools.find(tid, want, query, fetch)[:2]
        except Exception:  # noqa: BLE001 - a broken tool never stops the reel
            continue
    return out


def _get(params: dict, fetch=None) -> dict:
    url = COMMONS + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    if fetch:
        return fetch(url)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _plain(v: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", v or "")).strip()[:120]


def from_commons(query: str, want: str = "video", fetch=None) -> list[dict]:
    """Freely licensed files on Wikimedia Commons for a few English words. want: video or image."""
    if not query.strip():
        return []
    p = {"action": "query", "generator": "search", "gsrnamespace": "6", "gsrlimit": "12",
         "gsrsearch": f"{query} filetype:{'video' if want == 'video' else 'bitmap'}"}
    if want == "video":
        p.update({"prop": "videoinfo", "viprop": "url|size|mime|extmetadata|derivatives"})
    else:
        p.update({"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1600"})
    try:
        d = _get(p, fetch)
    except Exception:  # noqa: BLE001 - offline or Commons down: the moment just has no stock candidate
        return []
    out = []
    pages = sorted((d.get("query") or {}).get("pages") or [], key=lambda x: x.get("index", 0))
    for pg in pages:
        info = ((pg.get("videoinfo") or pg.get("imageinfo")) or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic = _plain((meta.get("LicenseShortName") or {}).get("value", ""))
        if not FREE.match(lic):
            continue
        if want == "video":
            dur = float(info.get("duration") or 0)
            if dur and dur < MIN_S:
                continue
            ders = [x for x in info.get("derivatives") or [] if str(x.get("type", "")).startswith("video/")
                    and 300 <= int(x.get("height") or 0) <= 1080]
            src = (min(ders, key=lambda x: abs(int(x.get("height") or 0) - 720))["src"] if ders else info.get("url"))
        else:
            if int(info.get("width") or 0) < 800:
                continue
            src, dur = info.get("thumburl") or info.get("url"), 0
        if not src:
            continue
        out.append({"source": "commons", "url": src, "type": want, "duration": dur,
                    "credit": {"title": re.sub(r"^File:|\.\w+$", "", pg.get("title") or ""),
                               "author": _plain((meta.get("Artist") or {}).get("value", "")) or "unknown",
                               "license": lic, "url": info.get("descriptionurl") or ""}})
        if len(out) >= 4:
            break
    return out


def candidates(m: dict, fetch=None) -> list[dict]:
    if m["kind"] == "real":
        # a stand-in until the show adds the real clip: a freely licensed photo of who or what it is
        return from_commons(m.get("search") or m["need"], "image", fetch)[:2]
    q = m.get("search") or m.get("words") or ""
    return (from_library(q) + from_tools(q, "video", fetch) + from_commons(q, "video", fetch)
            + from_tools(q, "image", fetch) + from_commons(q, "image", fetch))[:8]


# ------------------------------------------------------------------ getting the file

def fetch_file(c: dict, need_s: float, dest_dir: Path, stem: str) -> Path | None:
    """The candidate on disk, trimmed to what the moment needs. Library files are used where they are."""
    if c["source"] in ("library", "made"):
        return Path(c["file"]) if Path(c["file"]).exists() else None
    dest_dir.mkdir(parents=True, exist_ok=True)
    if c.get("download"):
        # some tools (Freepik/Magnific) hand out the real file address only when asked with the key
        from . import tools
        try:
            c = {**c, "url": tools.download_url(c["source"], c)}
        except Exception:  # noqa: BLE001
            return None
    # Python downloads it, FFmpeg only reads the local copy: the FFmpeg build on Shashank's Mac can't check
    # Wikimedia's certificate (2026-12-14: every b-roll download failed with "certificate verify failed").
    raw = dest_dir / f"{stem}.download"
    try:
        _download(c["url"], raw)
    except Exception:  # noqa: BLE001 - this candidate just isn't used; the next one is tried
        raw.unlink(missing_ok=True)
        return None
    try:
        return _local(c, need_s, dest_dir, stem, raw)
    finally:
        raw.unlink(missing_ok=True)


MAX_DOWNLOAD = 400 * 1024 * 1024


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    size = 0
    with urllib.request.urlopen(req, timeout=60) as r, dest.open("wb") as fh:
        while chunk := r.read(1 << 20):
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise OSError("too big for b-roll")
            fh.write(chunk)


def _local(c: dict, need_s: float, dest_dir: Path, stem: str, raw: Path) -> Path | None:
    if c["type"] == "image":
        out = dest_dir / f"{stem}.jpg"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(raw), "-frames:v", "1",
               "-vf", "scale='min(1920,iw)':-2", str(out)]
    else:
        out = dest_dir / f"{stem}.mp4"
        start = max(0.0, min(float(c.get("duration") or 0) * 0.2, float(c.get("duration") or 0) - need_s - 0.5))
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.2f}", "-i", str(raw),
               "-t", f"{need_s + 0.5:.2f}", "-an", "-vf", "scale=-2:720", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "20", "-pix_fmt", "yuv420p", str(out)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if p.returncode == 0 and out.exists() and out.stat().st_size > 1000 else None


def _thumb(f: Path, dest: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(f), "-frames:v", "1", "-vf", "scale=320:-2", str(dest)],
                   capture_output=True, timeout=120)


def settle(m: dict, work: Path) -> dict:
    """Put a file on the moment: the clip the show added, else the picked candidate, else the next one that downloads."""
    d = work / "broll"
    m.pop("file", None)
    if m.get("supplied") and Path(m["supplied"]).exists():
        m.update(file=m["supplied"], type="image" if Path(m["supplied"]).suffix.lower() in IMAGE else "video",
                 credit={"title": "your clip", "author": "added by you", "license": "", "url": ""}, status="supplied")
    else:
        cands = m.get("candidates") or []
        start = int(m.get("pick") or 0)
        for k in list(range(start, len(cands))) + list(range(0, start)):
            f = fetch_file(cands[k], m["to_s"] - m["from_s"], d, f"m{m['n']}_c{k}")
            if f:
                m.update(file=str(f), type=cands[k]["type"], credit=cands[k]["credit"], pick=k,
                         status="made" if cands[k]["source"] == "made" else "stand-in" if m["kind"] == "real" else "found")
                break
        else:
            made = None if m["kind"] == "real" or m.get("no_ai") else _make_with_ai(m, work)
            if made:
                m.setdefault("candidates", []).append(made)
                m.update(file=made["file"], type="video", credit=made["credit"], pick=len(m["candidates"]) - 1, status="made")
            else:
                m.update(status="waiting" if m["kind"] == "real" else "none", credit={})
    if m.get("file"):
        d.mkdir(parents=True, exist_ok=True)
        _thumb(Path(m["file"]), d / f"thumb_{m['n']}.jpg")
    return m


def _make_with_ai(m: dict, work: Path) -> dict | None:
    """Nothing found anywhere: an AI video tool the team switched on makes the clip, within its limit: Google Flow
    first (the day's Flow credits), then Veo (billed, monthly limit).
    Made once: the clip is kept as a candidate, so a remake or swap never pays for it again."""
    from . import tools
    for tid in tools.switched_on("ai_video"):
        dest = work / "broll" / f"m{m['n']}_made_{tid}.mp4"
        try:
            got = tools.make_video(tid, m.get("search") or m.get("words") or "", m["to_s"] - m["from_s"], dest)
        except Exception:  # noqa: BLE001
            got = None
        if got:
            return {"source": "made", "file": str(got["file"]), "type": "video", "duration": got["seconds"],
                    "credit": {"title": m.get("search") or "", "author": tools.one(tid)["name"],
                               "license": "AI-made, " + (got.get("cost_text") or f"about ${got['cost']:.2f}"), "url": ""}}
    return None


def prepare(work: Path, plan: dict, dur: float, log: Path | None = None, fetch=None) -> list[dict]:
    """The reel's b-roll, ready for the style: picks kept from before (a remake keeps the editor's swaps and clips)."""
    old = {(m["from_s"], m["to_s"]): m for m in load(work)}
    ms = []
    for m in moments(plan, dur):
        prev = old.get((m["from_s"], m["to_s"]))
        if prev:
            m.update({k: prev[k] for k in ("candidates", "pick", "supplied") if k in prev})
        if "candidates" not in m:
            m["candidates"] = candidates(m, fetch)
        ms.append(settle(m, work))
    save(work, ms)
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write("\n=== b-roll ===\n" + "\n".join(f"{m['n']}: {m['from_s']}-{m['to_s']} s {m['kind']} "
                                                     f"'{m.get('need') or m.get('search')}': {m['status']}" for m in ms) + "\n")
    return ms


# ------------------------------------------------------------------ what the editor does with it

def lock(work: Path) -> threading.Lock:
    return _locks.setdefault(str(work), threading.Lock())


def swap(work: Path, n: int) -> dict:
    ms = load(work)
    m = next((x for x in ms if x["n"] == n), None)
    if not m:
        raise BrollProblem("There's no such b-roll moment in this reel.")
    if not m.get("candidates"):
        raise BrollProblem("There's nothing else to swap in for this moment. Add your own clip instead.")
    m.pop("supplied", None)
    m["pick"] = (int(m.get("pick") or 0) + 1) % len(m["candidates"])
    settle(m, work)
    save(work, ms)
    return m


async def supply(work: Path, n: int, name: str, body) -> dict:
    """The show's own clip for a moment (real footage, or a better stock shot)."""
    ext = Path(name or "").suffix.lower()
    if ext not in VIDEO + IMAGE:
        raise BrollProblem("Use a video (MP4, MOV) or a picture (JPG, PNG).")
    ms = load(work)
    m = next((x for x in ms if x["n"] == n), None)
    if not m:
        raise BrollProblem("There's no such b-roll moment in this reel.")
    d = work / "broll"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"yours_{n}{ext}"
    part = dest.with_name(dest.name + ".part")
    size = 0
    with part.open("wb") as fh:
        async for chunk in body:
            fh.write(chunk)
            size += len(chunk)
    if not size:
        part.unlink(missing_ok=True)
        raise BrollProblem("The upload was empty.")
    part.replace(dest)
    m["supplied"] = str(dest)
    settle(m, work)
    save(work, ms)
    return m


def remake(output: Path, work: Path, log: Path | None = None, background: bool = True) -> None:
    """Make the reel's style again (after a swap or an added clip), one at a time per reel."""
    from . import reel_style

    def go():
        lk = lock(work)
        with lk:
            (work / "broll_status.json").write_text(json.dumps({"state": "working"}), encoding="utf-8")
            try:
                reel_style.restyle(output, work, log)
                state = {"state": "done"}
            except Exception as e:  # noqa: BLE001
                state = {"state": "failed", "why": str(e)[:300]}
            (work / "broll_status.json").write_text(json.dumps(state), encoding="utf-8")
    if background:
        threading.Thread(target=go, daemon=True).start()
    else:
        go()


def status(work: Path) -> dict:
    p = work / "broll_status.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"state": "done"}
    except ValueError:
        return {"state": "done"}


def _from(m: dict) -> str:
    """Where the moment's picture came from, in plain words."""
    if m.get("status") == "supplied" or not m.get("file"):
        return ""
    cands = m.get("candidates") or []
    k = int(m.get("pick") or 0)
    src = cands[k]["source"] if k < len(cands) else ""
    if src in ("library", "made"):
        return (cands[k].get("credit") or {}).get("author") or ""
    if src == "commons":
        return "Wikimedia Commons"
    from . import tools
    try:
        return tools.one(src)["name"]
    except tools.ToolProblem:
        return src


def view(work: Path) -> dict:
    """For reel review and the to-do: each moment in plain words."""
    out = []
    for m in load(work):
        out.append({"from": _from(m), "n": m["n"], "from_s": m["from_s"], "to_s": m["to_s"], "words": m.get("words") or "", "kind": m["kind"],
                    "need": m.get("need") or "", "search": m.get("search") or "", "status": m.get("status") or "none",
                    "credit": m.get("credit") or {}, "swaps": max(0, len(m.get("candidates") or []) - 1),
                    "thumb": (work / "broll" / f"thumb_{m['n']}.jpg").exists()})
    credits = (work / "broll_credits.txt").read_text(encoding="utf-8").strip() if (work / "broll_credits.txt").exists() else ""
    return {"moments": out, "credits": credits, "status": status(work)}
