"""Gets reels ready to cut without the editor having to sort out production details.

The check before cutting (PRE_PRODUCTION QC) stopped Dean's reels for two things the editor shouldn't have to handle by hand:
  * no video format was set: the show now has one (Settings, reel_format, chosen by Shashank on 2026-12-10);
  * trims inside a caption segment were described only in words: the console finds each word's exact time from the
    episode audio (Whisper, on this computer, no Claude plan used) and gives them to Reel Intelligence to record.
Both go to Reel Intelligence as one change request per reel version, so the reel is revised once, checked, and
then the editor approves the revised version."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import change_request, store, timing
from .engine import settings as cfg

PAD_MS = 4000  # listen a little before and after each cut so the words at its edges are caught
MODEL = "large-v3-turbo"


def _source(ep: str, eid: dict) -> Path | None:
    for a in eid.get("source_assets") or []:
        if a.get("asset_role") == "PRIMARY_SOURCE" and a.get("file_location"):
            f = store.episode_dir(ep) / a["file_location"].split(f"{ep}/", 1)[-1]
            if f.exists():
                return f
    return None


def _cache(ep: str) -> Path:
    return store.episode_dir(ep) / "Processed Transcript" / "word_times"


def word_times(ep: str, eid: dict, reel: dict) -> dict[str, list[dict]]:
    """cut_id -> [{"word", "start_ms", "end_ms"}] in episode time, for every cut of the reel. Cached per cut."""
    src = _source(ep, eid)
    if not src or not shutil.which("ffmpeg"):
        return {}
    spans = timing.timings(eid)
    out = {}
    model = None
    for cid in reel.get("cut_ids") or []:
        f = _cache(ep) / f"{cid}.json"
        if f.exists():
            out[cid] = json.loads(f.read_text(encoding="utf-8"))
            continue
        rs = (spans.get(cid) or {}).get("ranges") or []
        if not rs:
            continue
        start = max(0, min(r["start_ms"] for r in rs) - PAD_MS)
        end = max(r["end_ms"] or r["start_ms"] for r in rs) + PAD_MS
        import numpy as np
        p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start / 1000:.3f}", "-to", f"{end / 1000:.3f}",
                            "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, timeout=600)
        if p.returncode != 0 or not p.stdout:
            continue
        audio = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768.0
        if model is None:
            from faster_whisper import WhisperModel
            model = WhisperModel(MODEL, device="cpu", compute_type="int8")
        segs, _ = model.transcribe(audio, word_timestamps=True, beam_size=5, condition_on_previous_text=False)
        words = [{"word": w.word.strip(), "start_ms": start + int(w.start * 1000), "end_ms": start + int(w.end * 1000)}
                 for s in segs for w in (s.words or [])]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
        out[cid] = words
    return out


KINDS = {"reels": ("reel_id", "reel_format", "reel"), "compilations": ("compilation_id", "compilation_format", "compilation")}


def request_text(issues: list[str], kind: str = "reels") -> str:
    _, key, word = KINDS[kind]
    f = cfg.load()[key]
    fmt = (f"Set the show's {word} format (the editor's standard for every {word}): aspect_ratio {f['aspect_ratio']}; export_settings "
           f"resolution {f['resolution']}, frame rate {f['frame_rate']}, file format {f['file_format']}, layout: {f['layout']}, "
           f"subtitle style: {f['subtitle_style']}. ")
    times = ("Record exact numeric in and out times (milliseconds in the episode) for every cut and every trim inside a "
             "segment, taken from word_times in the records file (each word's start_ms and end_ms, read from the audio). "
             "Mark those boundaries as found from the audio. ")
    rest = "Also fix these from the check before cutting where they are yours to fix: " + "; ".join(issues)
    text = f"(Set up by the console from the editor's {word} format choice and the check before cutting.) " + fmt + times
    return (text + rest)[:1490]


def pending(eid: dict) -> list[tuple[dict, list[str]]]:
    """Reels and compilations whose check before cutting stopped them on their current version, with its issues.
    A compilation waits until the editor has chosen the compilation format (Settings)."""
    out = []
    for kind, (idf, key, _) in KINDS.items():
        if not cfg.load().get(key):
            continue
        for r in eid.get(kind) or []:
            v = r.get("object_version")
            pre = [q for q in eid.get("qc_records") or [] if q.get("object_id") == r[idf] and q.get("qc_type") == "EVALUATION_SUMMARY"
                   and q.get("evaluation_stage") == "PRE_PRODUCTION" and q.get("object_version") == v]
            if pre and pre[-1].get("qc_outcome") in ("HUMAN_REVIEW_REQUIRED", "REVISION_REQUIRED"):
                out.append((r, [str(x) for x in pre[-1].get("issues") or []]))
    return out


def prepare(ep: str, log=lambda text: None) -> list[str]:
    """For each stopped reel without a request on its current version: find the word times, then ask for the revision."""
    eid = store.load_eid(ep)
    open_ = change_request.open_for(ep, eid)
    done = []
    for r, issues in pending(eid):
        oid = r.get("reel_id") or r.get("compilation_id")
        if oid in open_:
            continue
        log(f"Finding the exact cut times for {oid} from the episode audio.")
        word_times(ep, eid, r)
        change_request.record(ep, oid, request_text(issues, "reels" if r.get("reel_id") else "compilations"))
        done.append(oid)
    return done
