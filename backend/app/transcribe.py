"""Automatic transcription of an episode's video or audio, on this computer, with Whisper.

The result is a machine transcript: it is saved in Original Transcript like a supplied transcript, with a record
that says how it was made, and then follows the usual path (Doc 10 Pathway A3): the Input Manager registers it,
Transcript Intelligence builds the transcript version from it, and the editor accepts it before anything uses it.
Nothing here writes an EID record.

Hinglish: the model is told the speech is Hindi and is given a prompt written the way the workspace's transcripts
are (English words spelled in Devanagari), so the output matches the supplied transcripts instead of switching
script or translating the English parts. Names it should know can be added in Settings.

One transcription runs at a time, in its own process (transcribe_worker.py); the rest wait their turn.
"""
from __future__ import annotations

import datetime
import importlib.util
import json
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import drive, gpu, store
from .engine import settings as engine_settings

WORKER = Path(__file__).with_name("transcribe_worker.py")
MEDIA_KINDS = ("VIDEO", "AUDIO")
MEDIA_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")
# Hindi, with English words written the way they sound in Devanagari, as in the supplied transcripts.
STYLE_PROMPT = ("नमस्ते और वेलकम बैक टू द पॉडकास्ट। आज हम बात करेंगे करियर, फिटनेस, माइंडसेट और गोल्स के बारे में। "
                "ये टॉपिक बहुत इंटरेस्टिंग है, तो चलिए स्टार्ट करते हैं।")
MODELS = {  # quality -> engine -> model
    "best": {"mlx": "mlx-community/whisper-large-v3-mlx", "faster": "large-v3"},
    "fast": {"mlx": "mlx-community/whisper-large-v3-turbo", "faster": "large-v3-turbo"},
}
MODEL_SIZE = {"best": "about 3 GB", "fast": "about 1.6 GB"}
# Whisper's own signs that it is unsure of a part (the same limits it uses to retry a part)
UNSURE_LOGPROB, UNSURE_RATIO, SILENCE_PROB = -1.0, 2.4, 0.6


class TranscribeProblem(Exception):
    pass


# ------------------------------------------------------------------ what this computer can do

def apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def engine() -> str | None:
    forced = os.environ.get("PB_TRANSCRIBE_ENGINE")
    if forced:
        return forced
    if apple_silicon() and importlib.util.find_spec("mlx_whisper"):
        return "mlx"
    if importlib.util.find_spec("faster_whisper"):
        return "faster"
    return None


def status() -> dict:
    e = engine()
    s = engine_settings.load()["transcription"]
    ok = bool(e) and bool(shutil.which("ffmpeg"))
    why = None
    if not shutil.which("ffmpeg"):
        why = "FFmpeg isn't installed on this computer, so the sound can't be read. Ask Claude to install it."
    elif not e:
        why = ("The speech-to-text part isn't installed yet. Close the console and open it again with "
               "Start Podcast Brain.command; it installs it. Or ask Claude to set it up.")
    return {"available": ok, "reason": why, "engine": e, "model": MODELS[s["quality"]].get(e or "faster"),
            "where": ("the Mac's graphics chip" if e == "mlx" else "this computer's graphics card" if e == "faster" and gpu.speech()
                      else "this computer's processor"), "settings": s,
            "model_size": MODEL_SIZE[s["quality"]]}


# ------------------------------------------------------------------ jobs

_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_queue: "queue.Queue[str]" = queue.Queue()
_procs: dict[str, subprocess.Popen] = {}
_worker_started = False


def _now() -> str:
    return datetime.datetime.now(drive.IST).replace(microsecond=0).isoformat()


def job(job_id: str) -> dict | None:
    with _lock:
        j = _jobs.get(job_id)
        return dict(j) if j else None


def jobs_for(ep: str) -> list[dict]:
    with _lock:
        return [dict(j) for j in _jobs.values() if j["episode_id"] == ep]


def active(ep: str) -> dict | None:
    return next((j for j in jobs_for(ep) if j["status"] in ("waiting", "running")), None)


def _update(job_id: str, **kw):
    with _lock:
        _jobs[job_id].update(kw)


def _media_path(ep: str, file_name: str) -> Path:
    p = (store.episode_dir(ep) / "Source Media" / file_name).resolve()
    if p.parent != (store.episode_dir(ep) / "Source Media").resolve() or not p.is_file():
        raise TranscribeProblem("That file isn't one of this episode's video or audio files.")
    if p.suffix.lower() not in MEDIA_EXT:
        raise TranscribeProblem("Only video and audio files can be transcribed.")
    return p


def made_from(ep: str) -> dict[str, dict]:
    """sha256 of a media file -> import record of the transcript already made from it."""
    out = {}
    for r in drive.imported_files(ep):
        t = r.get("transcription")
        if r.get("kind") == "TRANSCRIPT" and t and t.get("media_sha256"):
            out[t["media_sha256"]] = r
    return out


def start(ep: str, file_name: str, *, background: bool = True, again: bool = False) -> dict:
    st = status()
    if not st["available"]:
        raise TranscribeProblem(st["reason"])
    media = _media_path(ep, file_name)
    digest = store.sha256(media)
    with _lock:
        for j in _jobs.values():
            if j["episode_id"] == ep and j["file_name"] == file_name and j["status"] in ("waiting", "running"):
                raise TranscribeProblem("This file is already being transcribed.")
    done = made_from(ep).get(digest)
    if done and not again:
        raise TranscribeProblem(f"This file was already transcribed: {done['file_name']}.")
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {"job_id": job_id, "episode_id": ep, "file_name": file_name, "media_sha256": digest,
                         "status": "waiting", "stage": "waiting", "done": 0, "total": None, "eta_seconds": None,
                         "message": "Waiting for the transcription before it to finish.", "engine": st["engine"],
                         "model": st["model"], "started_at": _now(), "result": None}
    if background:
        _ensure_worker()
        _queue.put(job_id)
    else:
        _run(job_id)
    return job(job_id)


def cancel(job_id: str) -> dict:
    j = job(job_id)
    if not j:
        raise TranscribeProblem("No such transcription.")
    if j["status"] not in ("waiting", "running"):
        raise TranscribeProblem("This transcription has already ended.")
    _update(job_id, status="stopped", stage="stopped", message="Stopped. Nothing was saved.")
    p = _procs.get(job_id)
    if p and p.poll() is None:
        p.terminate()
    return job(job_id)


def choice(ep: str) -> str:
    """How this episode gets its transcript: "auto" (the console writes it) or "own" (the editor adds one).
    Episodes without a choice of their own follow the Settings switch."""
    t = engine_settings.load()["transcription"]
    return t["episodes"].get(ep) or ("auto" if t["auto"] else "own")


def set_choice(ep: str, value: str) -> dict:
    if value not in ("auto", "own"):
        raise TranscribeProblem("Choose either: write it automatically, or I'll add a transcript myself.")
    engine_settings.save({"transcription": {"episodes": {ep: value}}})
    stopped = started = None
    if value == "own":
        stopped = stop_for(ep, "Stopped because you chose to add your own transcript. Nothing was saved.")
    else:  # media already here and no transcript yet: start on it now
        files = drive.folder_files(ep)
        media = [f for f in files if f["folder"] == "Source Media" and Path(f["file_name"]).suffix.lower() in MEDIA_EXT]
        if media and not any(f["folder"] == "Original Transcript" for f in files) and not active(ep) and status()["available"]:
            try:
                started = start(ep, media[-1]["file_name"])["job_id"]
            except TranscribeProblem:
                pass
    return {"episode_id": ep, "choice": value, "stopped": stopped, "started": started}


def stop_for(ep: str, why: str) -> str | None:
    """Stop this episode's automatic transcription, if one is waiting or running."""
    j = active(ep)
    if not j:
        return None
    cancel(j["job_id"])
    _update(j["job_id"], message=why)
    return j["job_id"]


def after_transcript_added(ep: str, file_name: str):
    """The editor added their own transcript: an automatic one for the same episode is no longer wanted."""
    return stop_for(ep, f"Stopped because you added your own transcript ({file_name}). Nothing was saved.")


def after_import(ep: str, kind: str, file_name: str):
    """Called when a video or audio import finishes: transcribe it if this episode is set to "write it automatically"
    and it has no transcript yet."""
    if kind not in MEDIA_KINDS or choice(ep) != "auto" or not status()["available"]:
        return None
    has_transcript = any(f["folder"] == "Original Transcript" for f in drive.folder_files(ep))
    if has_transcript or active(ep):
        return None
    try:
        return start(ep, file_name)
    except TranscribeProblem:
        return None


def _ensure_worker():
    global _worker_started
    with _lock:
        if _worker_started:
            return
        _worker_started = True
    threading.Thread(target=_loop, daemon=True).start()


def _loop():
    while True:
        job_id = _queue.get()
        if job(job_id)["status"] == "waiting":
            _run(job_id)


STAGE_WORDS = {
    "audio": "Getting the sound ready.",
    "model": "Loading the speech model.",
    "download": "Downloading the speech model. This happens only once ({size}); after that it works offline.",
    "saving": "Saving the transcript.",
}


def _mins(s: float) -> str:
    m = max(1, round(s / 60))
    return f"{m} minute{'s' if m != 1 else ''}"


def _listen_words(done: float, total: float, eta: float | None) -> str:
    text = f"Writing down what is said: {int(done // 60)} of {max(1, round(total / 60))} minutes done"
    return text + (f", about {_mins(eta)} left." if eta else ".")


def _run(job_id: str):
    j = job(job_id)
    ep = j["episode_id"]
    staging = drive.staging_dir()
    out = staging / f"transcribe_{job_id}.json"
    s = engine_settings.load()["transcription"]
    prompt = STYLE_PROMPT + ((" " + s["names"].strip()) if s.get("names", "").strip() else "")
    worker = os.environ.get("PB_TRANSCRIBE_WORKER") or str(WORKER)  # tests use a stand-in
    cmd = [sys.executable, worker, "--media", str(_media_path(ep, j["file_name"])), "--out", str(out),
           "--engine", j["engine"], "--model", j["model"], "--language", "hi", "--prompt", prompt]
    _update(job_id, status="running", stage="audio", message=STAGE_WORDS["audio"], running_since=time.monotonic())
    err_tail = []
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        _procs[job_id] = p
        threading.Thread(target=lambda: err_tail.extend(p.stderr.read().splitlines()[-15:]), daemon=True).start()
        listen_t0 = None
        for line in p.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            st = ev.get("stage")
            if job(job_id)["status"] == "stopped":
                break
            if st == "listen":
                total, done = ev.get("total") or 0, ev.get("done") or 0
                now = time.monotonic()
                if listen_t0 is None:
                    listen_t0 = (now, done)
                rate = (done - listen_t0[1]) / (now - listen_t0[0]) if now - listen_t0[0] > 20 and done > listen_t0[1] else None
                eta = (total - done) / rate if rate else None
                _update(job_id, stage="listen", done=done, total=total, eta_seconds=round(eta) if eta else None,
                        message=_listen_words(done, total, eta))
            elif st in STAGE_WORDS:
                _update(job_id, stage=st, total=ev.get("total") or job(job_id)["total"],
                        message=STAGE_WORDS[st].format(size=MODEL_SIZE[s["quality"]]))
            elif st == "error":
                err_tail.append(ev.get("message") or "")
        p.wait()
        if job(job_id)["status"] == "stopped":
            return
        if p.returncode != 0 or not out.exists():
            raise TranscribeProblem(_explain(err_tail, p.returncode))
        _update(job_id, stage="saving", message=STAGE_WORDS["saving"])
        result = save(ep, j, json.loads(out.read_text(encoding="utf-8")))
        _update(job_id, status="done", stage="done", result=result, message=result["message"])
    except TranscribeProblem as e:
        _update(job_id, status="failed", stage="failed", message=str(e), detail="\n".join(err_tail)[-1500:])
    except Exception as e:  # unexpected: say so plainly, keep the detail for the hover text
        _update(job_id, status="failed", stage="failed", message=f"The transcription stopped unexpectedly: {e}",
                detail="\n".join(err_tail)[-1500:])
    finally:
        _procs.pop(job_id, None)
        out.unlink(missing_ok=True)


def _explain(err: list[str], code: int | None) -> str:
    text = "\n".join(err).lower()
    if "ffmpeg could not read" in text:
        return "The sound in this file couldn't be read. Check that the file plays, then try again."
    if any(k in text for k in ("connection", "resolve", "offline", "huggingface", "max retries", "proxy")):
        return ("The speech model couldn't be downloaded. It is needed once, from the internet "
                "(Hugging Face). Connect to the internet and press Transcribe again.")
    if "memory" in text or code in (-9, 137):
        return ("The computer ran out of memory. Close other apps, or pick Faster in Settings "
                "(it uses a smaller model), then try again.")
    return "The transcription stopped with an error. Hover here for the technical detail, or ask Claude to look."


# ------------------------------------------------------------------ the transcript file

def _ts(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def unsure(seg: dict) -> bool:
    return ((seg.get("avg_logprob") is not None and seg["avg_logprob"] < UNSURE_LOGPROB)
            or (seg.get("compression_ratio") or 0) > UNSURE_RATIO)


def clean(segments: list[dict]) -> tuple[list[dict], int]:
    """Drop what Whisper itself says is silence it filled in, and runs of the same line said over and over
    (Whisper's known way of failing on music or silence). Returns the kept segments and how many were dropped."""
    kept, dropped = [], 0
    for s in segments:
        text = (s.get("text") or "").strip()
        if not text:
            dropped += 1
            continue
        if (s.get("no_speech_prob") or 0) > SILENCE_PROB and (s.get("avg_logprob") or 0) < UNSURE_LOGPROB:
            dropped += 1
            continue
        if len(kept) >= 2 and kept[-1]["text"] == text and kept[-2]["text"] == text:
            dropped += 1
            continue
        kept.append({**s, "text": text})
    return kept, dropped


def render(segments: list[dict]) -> str:
    """One line per part: [start – end] text. Timestamps let Transcript Intelligence keep timing evidence."""
    return "".join(f"[{_ts(s['start'])} – {_ts(s['end'])}] {s['text']}\n" for s in segments)


def save(ep: str, j: dict, data: dict) -> dict:
    segs, dropped = clean(data.get("segments") or [])
    if not segs:
        raise TranscribeProblem("Whisper heard no speech in this file. Check that it is the right file and that it has sound.")
    flagged = [{"start": round(s["start"], 1), "end": round(s["end"], 1), "text": s["text"]} for s in segs if unsure(s)]
    stem = Path(j["file_name"]).stem
    name = drive.safe_name(f"{stem} - automatic transcript.txt", "automatic transcript.txt")
    part = drive.staging_dir() / f"transcript_{j['job_id']}.part"
    part.write_text(render(segs), encoding="utf-8")
    model_words = "best accuracy" if "turbo" not in data["model"] else "faster"
    info = {
        "method": "Automatic transcription on this computer (Whisper)",
        "engine": {"mlx": "MLX Whisper", "faster": "faster-whisper"}.get(data["engine"], data["engine"]),
        "model": data["model"], "quality": model_words, "language_hint": "hi (Hinglish, English words in Devanagari)",
        "media_file": j["file_name"], "media_sha256": j["media_sha256"],
        "duration_seconds": data.get("duration_seconds"), "elapsed_seconds": data.get("elapsed_seconds"),
        "parts": len(segs), "unsure_parts": flagged, "dropped_parts": dropped,
        "checked_by_a_person": False,
        "note": ("Machine transcript. Not checked by a person. Names, jargon, overlapping speech and English "
                 "sentences may be wrong; parts listed in unsure_parts are where Whisper itself was least sure."),
    }
    job_rec = {"episode_id": ep, "kind": "TRANSCRIPT", "file_id": None,
               "link": f"Made on this computer by Whisper from Source Media/{j['file_name']}"}
    try:
        record = drive._check_and_store(job_rec, part, name, via="automatic transcription on this computer",
                                        extra={"transcription": info})
    except drive.ImportProblem as e:
        part.unlink(missing_ok=True)
        raise TranscribeProblem(str(e))
    n = len(flagged)
    record["message"] = (f"Transcript ready: {record['file_name']}. "
                         + (f"{n} part{'s' if n != 1 else ''} sounded unclear and {'are' if n != 1 else 'is'} marked for the transcript check. "
                            if n else "")
                         + "It is a first draft: you accept it on the Run page before anything uses it.")
    return record


def transcription_note(ep: str, file_name: str) -> dict | None:
    """The transcription record of a transcript file, if the console made it."""
    imp = store.episode_dir(ep) / "Original Transcript" / f"{file_name}.import.json"
    if not imp.exists():
        return None
    try:
        return json.loads(imp.read_text(encoding="utf-8")).get("transcription")
    except ValueError:
        return None
