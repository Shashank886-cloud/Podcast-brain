"""Console settings, kept on this computer (data/settings.json), never in the workspace or in git."""
from __future__ import annotations

import json
import re
import os
from pathlib import Path

from ..config import ROOT

AUTO_KINDS = ["IM", "TI", "DISCOVERY", "STATUS_WRITE", "CLAIM_SWEEP", "VERIFY", "DEVELOP", "QC", "REVISION", "MERGE", "PRODUCTION"]
COMPONENTS = ["Input Manager", "Transcript Intelligence", "Content Intelligence", "Reel Intelligence", "Carousel Intelligence",
              "Compilation Intelligence", "Verification Function", "Quality Control", "Production Engine"]
MODELS = ["", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "opus", "sonnet", "haiku"]
# Shashank, 2026-12-11: "in youtube horizontal videos we don't need captions"
NO_CAPTIONS = "none: wide YouTube videos have no captions on screen"
DEFAULTS = {"auto_run": {k: False for k in AUTO_KINDS}, "models": {c: "" for c in COMPONENTS},
            "token_cap_per_episode": 0, "auto_resume_after_limit": True,
            # automatic transcription on this computer (app/transcribe.py)
            "transcription": {"auto": True, "quality": "best", "names": "", "episodes": {}},
            # the show's reel format, for every episode (Shashank, 2026-12-10: "go with A")
            "reel_format": {"aspect_ratio": "9:16", "resolution": "1080x1920", "frame_rate": "same as the source",
                            "file_format": "MP4 (H.264 video, AAC audio)",
                            "layout": "the full 16:9 video, scaled to 1080 pixels wide, centred over a blurred, enlarged copy of "
                                      "itself that fills the 9:16 frame (no cropping of the picture)",
                            "subtitle_style": "burned in: white bold sans-serif with a dark outline, in the lower third, "
                                              "words as spoken",
                            # Shashank, 2026-12-10: music from a free royalty-free library (Pixabay Music)
                            "music": "one calm instrumental track under the whole reel, trimmed or looped to its length, faded "
                                     "in over 1 s and out over 2 s, mixed about 20 dB below the voices and ducked further while "
                                     "anyone speaks (sidechain compression keyed on the speech), never competing with the words"},
            # the show's compilation format (Shashank, 2026-12-11: "A", horizontal for YouTube)
            "compilation_format": {"aspect_ratio": "16:9", "resolution": "1920x1080", "frame_rate": "same as the source",
                                   "file_format": "MP4 (H.264 video, AAC audio)",
                                   "layout": "the episode video full-frame, no cropping and no blurred background",
                                   "subtitle_style": NO_CAPTIONS,
                                   "music": "the same soft background music as the reels"},
            # the caption look the console burns into every finished video (app/captions.py; Shashank, 2026-12-11)
            "captions": {"look": "pop"},
            # the show's reel editing style (app/reel_style.py; Shashank, 2026-12-14, from the show's sample reels)
            "reel_style": {"on": True, "handle": "@himeeshmadaan", "logo_text": "HM", "accent": "#F5C518", "host_side": "left",
                           "big_words": True},
            # how much Claude makes per episode: 0 means no limit (pieces_for)
            "pieces": {"episodes": {}},
            # who is on the show: the host is the same every episode, the guest is typed per episode (people_for)
            "people": {"host": "Himeesh", "episodes": {}},
            # which claims are fact-checked: "all", or "not_guest" (the guest's words are the guest's own view)
            "fact_check": "all"}
FACT_CHECK = ["all", "not_guest", "off"]
TRANSCRIBE_QUALITY = ["best", "fast"]
PIECE_KEYS = ["ideas", "REEL", "CAROUSEL", "COMPILATION", "QUOTE"]
PIECE_MAX = 50


def pieces_for(ep: str) -> dict[str, int]:
    """The editor's limits for one episode: ideas to find, and pieces to make per format. 0 = no limit."""
    saved = (load().get("pieces") or {}).get("episodes", {}).get(ep) or {}
    return {k: int(saved.get(k) or 0) for k in PIECE_KEYS}


def people_for(ep: str) -> dict[str, str]:
    """The host (same every episode) and this episode's guest, as the editor typed them. Empty guest = not given yet."""
    pp = load().get("people") or {}
    return {"host": (pp.get("host") or "Himeesh").strip(), "guest": str(((pp.get("episodes") or {}).get(ep) or {}).get("guest") or "").strip()}


def skips_fact_check(ep: str, eid: dict, claim: dict) -> bool:
    """The editor's rule: anything the guest says is the guest's own view and content for the show, so it isn't
    fact-checked. Only when the setting says so, and only for claims whose speaker is named and isn't the host."""
    mode = load().get("fact_check")
    if mode == "off":  # Shashank, 2026-12-10: "remove fact checking completely, we don't need it"
        return True
    if mode != "not_guest":
        return False
    host = people_for(ep)["host"]
    names = {s["speaker_id"]: s.get("display_name") for s in eid.get("speakers") or []
             if s.get("identification_status") == "IDENTIFIED"}
    who = claim.get("speaker_id")
    return bool(who in names and names[who] != host)


def path() -> Path:
    return Path(os.environ.get("PB_SETTINGS") or ROOT / "data" / "settings.json")


def load() -> dict:
    s = _load()
    s["compilation_format"]["subtitle_style"] = NO_CAPTIONS   # his rule, whatever an older settings file says
    return s


def _load() -> dict:
    s = json.loads(json.dumps(DEFAULTS))
    p = path()
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            saved = {}
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(s.get(k), dict):
                s[k].update({kk: vv for kk, vv in v.items() if kk in s[k]})
            elif k in s:
                s[k] = v
    return s


def save(new: dict) -> dict:
    s = load()
    for k, v in (new or {}).items():
        if k == "auto_run" and isinstance(v, dict):
            s["auto_run"].update({kk: bool(vv) for kk, vv in v.items() if kk in AUTO_KINDS})
        elif k == "models" and isinstance(v, dict):
            for c, m in v.items():
                if c in COMPONENTS:
                    if m not in MODELS and not str(m).startswith("claude-"):
                        raise ValueError(f"{m} is not a Claude model name.")
                    s["models"][c] = m
        elif k == "token_cap_per_episode":
            s[k] = max(0, int(v or 0))
        elif k == "auto_resume_after_limit":
            s[k] = bool(v)
        elif k == "transcription" and isinstance(v, dict):
            t = s["transcription"]
            if "auto" in v:
                t["auto"] = bool(v["auto"])
            if "quality" in v:
                if v["quality"] not in TRANSCRIBE_QUALITY:
                    raise ValueError("Transcription quality is either best or fast.")
                t["quality"] = v["quality"]
            if "names" in v:
                t["names"] = str(v["names"] or "")[:600]
            if isinstance(v.get("episodes"), dict):  # per episode: "auto" (write it) or "own" (I'll add mine)
                for ep, choice in v["episodes"].items():
                    if choice not in ("auto", "own"):
                        raise ValueError("The transcript choice is either auto or own.")
                    t["episodes"][str(ep)] = choice
        elif k == "captions" and isinstance(v, dict) and "look" in v:
            from .. import captions as cap
            if v["look"] not in cap.LOOKS:
                raise ValueError("That isn't one of the caption looks.")
            s["captions"]["look"] = v["look"]
        elif k == "reel_style" and isinstance(v, dict):
            rs = s["reel_style"]
            for f in ("on", "big_words"):
                if f in v:
                    rs[f] = bool(v[f])
            for f, most in (("handle", 40), ("logo_text", 6)):
                if f in v:
                    rs[f] = str(v[f] or "").strip()[:most]
            if "accent" in v:
                if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(v["accent"] or "")):
                    raise ValueError("The accent colour is a hex colour like #F5C518.")
                rs["accent"] = str(v["accent"]).upper()
            if "host_side" in v:
                if v["host_side"] not in ("left", "right"):
                    raise ValueError("The host sits on the left or the right.")
                rs["host_side"] = v["host_side"]
        elif k == "fact_check":
            if v not in FACT_CHECK:
                raise ValueError("Fact-checking is either all or not_guest.")
            s[k] = v
        elif k == "people" and isinstance(v, dict):
            pp = s["people"]
            if "host" in v:
                host = str(v["host"] or "").strip()
                if not host:
                    raise ValueError("The host needs a name.")
                pp["host"] = host[:80]
            for ep, one in (v.get("episodes") or {}).items():
                if not isinstance(one, dict):
                    raise ValueError("The guest is a name.")
                pp["episodes"][str(ep)] = {"guest": str(one.get("guest") or "").strip()[:120]}
        elif k == "pieces" and isinstance(v, dict) and isinstance(v.get("episodes"), dict):
            for ep, lim in v["episodes"].items():
                if not isinstance(lim, dict):
                    raise ValueError("Piece limits are a number for each kind of piece.")
                clean = {}
                for kk, n in lim.items():
                    if kk not in PIECE_KEYS:
                        raise ValueError(f"{kk} is not a kind of piece.")
                    try:
                        n = int(n or 0)
                    except (TypeError, ValueError):
                        raise ValueError("Each limit is a whole number (0 for no limit).")
                    if not 0 <= n <= PIECE_MAX:
                        raise ValueError(f"Each limit is between 0 (no limit) and {PIECE_MAX}.")
                    clean[kk] = n
                s["pieces"]["episodes"][str(ep)] = {**s["pieces"]["episodes"].get(str(ep), {}), **clean}
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s
