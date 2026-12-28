"""Import an episode file from a public Google Drive link ("Anyone with the link").

Downloads stream to a staging folder outside the workspace (so a half-finished file is never
checkpointed), resume after an interruption, and are checked before they are moved in:
media with ffprobe, transcripts by their content. Nothing here writes an EID record:
registration as a source asset is the Input Manager task's job (Doc 09).
"""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from zoneinfo import ZoneInfo

import requests

from . import store
from .config import ROOT, workspace_root

IST = ZoneInfo("Asia/Kolkata")
KINDS = {"VIDEO": "episode video", "AUDIO": "episode audio", "TRANSCRIPT": "transcript"}
TRANSCRIPT_EXT = {".txt", ".srt", ".vtt", ".md", ".json", ".docx", ".pdf"}
CHUNK = 1 << 20
RETRIES = 4


def drive_base() -> str:
    """Google's download host; tests point this at a local mock server."""
    return os.environ.get("PB_DRIVE_BASE", "https://drive.usercontent.google.com").rstrip("/")


def staging_dir() -> Path:
    d = Path(os.environ.get("PB_DOWNLOAD_STAGING", ROOT / "scratch" / "downloads"))
    d.mkdir(parents=True, exist_ok=True)
    return d


class ImportProblem(Exception):
    """A plain-English reason the import cannot go ahead."""


class ImportCancelled(ImportProblem):
    """The editor pressed Cancel while the file was downloading."""


# ------------------------------------------------------------------ links

NOT_SHARED = ("This file isn't shared publicly. In Drive: Share → General access → "
              "Anyone with the link → Viewer. Then paste the link again.")
QUOTA = ("Google has blocked downloads of this file for today because too many people downloaded it. "
         "Try again tomorrow, or upload the file directly.")


def parse_link(url: str) -> str:
    """Return the Drive file ID, or raise ImportProblem with what to do instead."""
    url = (url or "").strip()
    if not url:
        raise ImportProblem("Paste a Google Drive link first.")
    if not re.match(r"^https?://", url):
        url = "https://" + url
    u = urlparse(url)
    host = u.netloc.lower().split(":")[0]
    if host == "docs.google.com":
        raise ImportProblem("This is a Google Docs, Sheets or Slides link. Download it as a file first "
                            "(File → Download), upload that file to Drive, and share the file's link.")
    if host not in ("drive.google.com", "drive.usercontent.google.com"):
        raise ImportProblem("This isn't a Google Drive link. It should start with https://drive.google.com/.")
    if "/folders/" in u.path or "folderview" in u.path:
        raise ImportProblem("This is a link to a folder. Share the file itself, not the folder: "
                            "right-click the file in Drive → Share → Copy link.")
    m = re.search(r"/file/d/([A-Za-z0-9_-]{10,})", u.path)
    if m:
        return m.group(1)
    q = parse_qs(u.query)
    if q.get("id") and re.fullmatch(r"[A-Za-z0-9_-]{10,}", q["id"][0]):
        return q["id"][0]
    raise ImportProblem("I can't find a file in this link. In Drive, right-click the file → Share → Copy link, "
                        "and paste that.")


def safe_name(name: str, fallback: str) -> str:
    name = unicodedata.normalize("NFC", unquote(name or "")).strip()
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', "_", name).strip(" .")
    return (name or fallback)[:180]


def _filename(resp: requests.Response) -> str | None:
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I)
    if m:
        return unquote(m.group(1))
    m = re.search(r'filename="?([^";]+)"?', cd, re.I)
    return m.group(1) if m else None


# ------------------------------------------------------------------ jobs

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def job(job_id: str) -> dict | None:
    with _jobs_lock:
        j = _jobs.get(job_id)
        return dict(j) if j else None


def jobs_for(ep: str) -> list[dict]:
    with _jobs_lock:
        return [dict(j) for j in _jobs.values() if j["episode_id"] == ep]


def _update(job_id: str, **kw):
    with _jobs_lock:
        _jobs[job_id].update(kw)


def cancel(job_id: str):
    """Ask a download to stop. It stops at its next piece, and what it had so far is removed."""
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id]["cancel"] = True


def _stop_if_cancelled(job_id: str):
    if (job(job_id) or {}).get("cancel"):
        raise ImportCancelled("Cancelled.")


def start(ep: str, url: str, kind: str, *, background: bool = True) -> dict:
    store.episode_dir(ep)  # KeyError for an unknown episode
    kind = (kind or "").upper()
    if kind not in KINDS:
        raise ImportProblem("Pick what the file is: episode video, episode audio or transcript.")
    file_id = parse_link(url)
    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        for j in _jobs.values():
            if j["file_id"] == file_id and j["episode_id"] == ep and j["status"] in ("downloading", "checking"):
                raise ImportProblem("This file is already being imported.")
        _jobs[job_id] = {"job_id": job_id, "episode_id": ep, "kind": kind, "link": url.strip(), "file_id": file_id,
                         "status": "downloading", "bytes": 0, "total": None, "message": "Connecting to Google Drive…",
                         "started_at": _now(), "result": None, "retries": 0}
    if background:
        threading.Thread(target=_run_job, args=(job_id,), daemon=True).start()
    else:
        _run_job(job_id)
    return job(job_id)


def _now() -> str:
    return datetime.datetime.now(IST).replace(microsecond=0).isoformat()


def _run_job(job_id: str):
    j = job(job_id)
    try:
        part, name = _download(job_id, j["file_id"])
        _update(job_id, status="checking", message="Checking the file…")
        result = _check_and_store(j, part, name)
        _update(job_id, status="done", result=result, message=result["message"])
    except ImportProblem as e:
        _update(job_id, status="failed", message=str(e))
    except Exception as e:  # unexpected: say so plainly, keep the detail
        _update(job_id, status="failed", message=f"The import stopped unexpectedly: {e}")


# ------------------------------------------------------------------ download

def _read_page(resp: requests.Response, limit: int = 2_000_000) -> str:
    data = b""
    for chunk in resp.iter_content(65536):
        data += chunk
        if len(data) > limit:
            break
    return data.decode("utf-8", "replace")


def _explain_page(page: str) -> ImportProblem:
    low = page.lower()
    if "too many users have viewed or downloaded" in low or "quota" in low and "exceeded" in low:
        return ImportProblem(QUOTA)
    if "accounts.google.com" in low or "you need access" in low or "request access" in low or "sign in" in low:
        return ImportProblem(NOT_SHARED)
    if "not found" in low or "does not exist" in low:
        return ImportProblem("Google Drive says this file doesn't exist. Check the link, and that the file wasn't deleted.")
    return ImportProblem("Google Drive sent a web page instead of the file. Check that the link is to a file and is "
                         "shared with 'Anyone with the link'.")


def _confirm_form(page: str) -> tuple[str, dict] | None:
    """The 'can't scan this file for viruses' page holds a form that confirms the download."""
    m = re.search(r'<form[^>]*id="download-form"[^>]*action="([^"]+)"[^>]*>(.*?)</form>', page, re.S | re.I)
    if not m:
        return None
    fields = dict(re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', m.group(2), re.I))
    return html.unescape(m.group(1)), {k: html.unescape(v) for k, v in fields.items()}


def _open(session: requests.Session, file_id: str, offset: int) -> tuple[requests.Response, str | None]:
    url, params = f"{drive_base()}/download", {"id": file_id, "export": "download"}
    for _ in range(3):  # at most: first request, confirmation page, file
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        r = session.get(url, params=params, headers=headers, stream=True, timeout=(15, 60), allow_redirects=True)
        if "accounts.google.com" in urlparse(r.url).netloc or r.status_code in (401, 403):
            page = _read_page(r) if r.status_code != 401 else ""
            err = _explain_page(page) if page else ImportProblem(NOT_SHARED)
            raise ImportProblem(QUOTA) if err.args[0] == QUOTA else ImportProblem(NOT_SHARED)
        if r.status_code == 404:
            raise ImportProblem("Google Drive says this file doesn't exist. Check the link, and that the file wasn't deleted.")
        if r.status_code == 429:
            raise ImportProblem(QUOTA)
        if r.status_code >= 500:
            raise ConnectionError(f"Google Drive answered {r.status_code}")
        if r.status_code == 416:  # we already have every byte
            return r, None
        if "text/html" in r.headers.get("Content-Type", "").lower():
            page = _read_page(r)
            form = _confirm_form(page)
            if form:
                url, params = form
                continue
            raise _explain_page(page)
        return r, _filename(r)
    raise ImportProblem("Google Drive kept asking to confirm the download. Try again, or upload the file directly.")


def _download(job_id: str, file_id: str) -> tuple[Path, str]:
    part = staging_dir() / f"{file_id}.part"
    meta = staging_dir() / f"{file_id}.json"
    name = json.loads(meta.read_text())["name"] if meta.exists() else None
    session = requests.Session()
    attempt = 0
    while True:
        offset = part.stat().st_size if part.exists() else 0
        try:
            _stop_if_cancelled(job_id)
            r, fname = _open(session, file_id, offset)
            if r.status_code == 416:
                break
            if fname:
                name = fname
                meta.write_text(json.dumps({"name": name}))
            if offset and r.status_code != 206:  # server ignored the range: start again
                offset = 0
                part.unlink(missing_ok=True)
            total = r.headers.get("Content-Range", "").rpartition("/")[2] if r.status_code == 206 else r.headers.get("Content-Length")
            total = int(total) if total and total.isdigit() else None
            _update(job_id, bytes=offset, total=total, message="Downloading…")
            with open(part, "ab") as fh:
                done = offset
                for chunk in r.iter_content(CHUNK):
                    fh.write(chunk)
                    done += len(chunk)
                    _update(job_id, bytes=done)
                    _stop_if_cancelled(job_id)
            if total is not None and done < total:
                raise ConnectionError("The download was cut off")
            break
        except ImportCancelled:
            session.close()
            part.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)
            raise
        except ImportProblem:
            raise
        except (requests.RequestException, ConnectionError) as e:
            attempt += 1
            if attempt > RETRIES:
                raise ImportProblem(f"The download kept failing ({e}). What was downloaded is kept: "
                                    "press Import again later and it will carry on from where it stopped.")
            wait = 2 ** attempt
            _update(job_id, retries=attempt, message=f"Connection lost. Trying again in {wait} seconds (try {attempt} of {RETRIES})…")
            for _ in range(wait):
                time.sleep(1)
                if (job(job_id) or {}).get("cancel"):
                    break
    meta.unlink(missing_ok=True)
    return part, safe_name(name or "", f"drive_{file_id}")


# ------------------------------------------------------------------ checks

def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def ffprobe(p: Path) -> dict | None:
    exe = shutil.which("ffprobe")
    if not exe:
        raise ImportProblem("FFmpeg isn't installed on this computer yet, so the video or audio can't be checked. "
                            "Ask Claude to install it, then import again.")
    r = subprocess.run([exe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(p)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def media_summary(info: dict) -> dict:
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fps = None
    if v and v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        n, _, d = v["avg_frame_rate"].partition("/")
        fps = round(int(n) / int(d or 1), 3) if int(d or 1) else None
    dur = (info.get("format") or {}).get("duration")
    return {"duration_seconds": round(float(dur), 3) if dur else None,
            "container": (info.get("format") or {}).get("format_name"),
            "video_codec": v.get("codec_name") if v else None,
            "width": v.get("width") if v else None, "height": v.get("height") if v else None,
            "frame_rate": fps,
            "audio_codec": a.get("codec_name") if a else None,
            "audio_channels": a.get("channels") if a else None,
            "audio_sample_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None}


def _looks_like_html(head: bytes) -> bool:
    h = head.lstrip()[:200].lower()
    return h.startswith(b"<!doctype html") or h.startswith(b"<html") or b"<head" in h[:100]


def _check_transcript(p: Path, name: str):
    ext = Path(name).suffix.lower()
    head = p.open("rb").read(4096)
    if ext not in TRANSCRIPT_EXT:
        raise ImportProblem(f"This doesn't look like a transcript file ({ext or 'no file type'}). "
                            "Use a .txt, .srt, .vtt, .md, .json, .docx or .pdf file.")
    if ext == ".pdf":
        if not head.startswith(b"%PDF"):
            raise ImportProblem("This file is named .pdf but isn't a PDF.")
        return
    if ext == ".docx":
        try:
            with zipfile.ZipFile(p) as z:
                if "word/document.xml" not in z.namelist():
                    raise ImportProblem("This file is named .docx but isn't a Word document.")
        except zipfile.BadZipFile:
            raise ImportProblem("This file is named .docx but isn't a Word document.")
        return
    raw = p.read_bytes() if p.stat().st_size < 50_000_000 else head
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportProblem("This transcript isn't plain text I can read (it isn't UTF-8). Save it as UTF-8 text and try again.")
    if not text.strip():
        raise ImportProblem("This transcript is empty.")


def _check_and_store(j: dict, part: Path, name: str, via: str = "Google Drive import", extra: dict | None = None) -> dict:
    ep, kind = j["episode_id"], j["kind"]
    size = part.stat().st_size
    if size == 0:
        part.unlink(missing_ok=True)
        raise ImportProblem("The file is empty. Check the file in Drive and try again.")
    with part.open("rb") as fh:
        head = fh.read(4096)
    if _looks_like_html(head):
        part.unlink(missing_ok=True)
        raise ImportProblem("Google Drive sent a web page instead of the file. Check that the link is shared with "
                            "'Anyone with the link'.")
    tech = None
    if kind == "TRANSCRIPT":
        _check_transcript(part, name)
    else:
        info = ffprobe(part)
        what = "video" if kind == "VIDEO" else "audio"
        if not info:
            raise ImportProblem(f"This doesn't look like a{'n' if what == 'audio' else ''} {what} file.")
        tech = media_summary(info)
        if kind == "VIDEO" and not tech["video_codec"]:
            raise ImportProblem("This doesn't look like a video file: it has no picture. If it is the episode audio, "
                                "import it as episode audio.")
        if kind == "AUDIO" and not tech["audio_codec"]:
            raise ImportProblem("This doesn't look like an audio file: it has no sound track.")
        if not tech["duration_seconds"]:
            raise ImportProblem(f"This {what} file has no length, so it is probably damaged.")
    digest = _sha256(part)

    folder = store.episode_dir(ep) / ("Original Transcript" if kind == "TRANSCRIPT" else "Source Media")
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.import.json"):
        rec = json.loads(old.read_text(encoding="utf-8"))
        if rec.get("sha256") == digest:
            part.unlink(missing_ok=True)
            return {"message": f"This file is already in the episode as {rec['file_name']}. Nothing was added.",
                    "duplicate": True, **rec}
    dest = folder / name
    n = 2
    while dest.exists():
        dest = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    shutil.move(str(part), dest)
    record = {
        "file_name": dest.name, "kind": kind, "kind_label": KINDS[kind], "episode_id": ep,
        "source_location": j["link"], "drive_file_id": j["file_id"], "sha256": digest, "size_bytes": size,
        "technical_metadata": tech, "imported_at": _now(), "imported_by": f"Operator Console ({via})",
        "registration": "Not registered yet. The Input Manager task registers it as a source asset (Doc 09).",
        **(extra or {}),
    }
    (folder / f"{dest.name}.import.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    if tech:
        (folder / f"{dest.name}.ffprobe.json").write_text(json.dumps(ffprobe(dest), indent=2), encoding="utf-8")
    from .actions import _lock, _run  # one writer at a time; India time on every toolkit stamp
    with _lock:
        cp = _run([str(workspace_root() / "operator" / "operator_kit.py"), "checkpoint", str(workspace_root()),
                   "--note", f"{ep}: imported {dest.name} ({KINDS[kind]}) by {via}"])
    record["checkpoint"] = cp["output"]
    record["message"] = f"Imported {dest.name} and checked it."
    if kind == "TRANSCRIPT" and not (extra or {}).get("transcription"):
        from . import transcribe  # the editor's own transcript wins over one still being written
        if transcribe.after_transcript_added(ep, dest.name):
            record["message"] += " The automatic transcription was stopped, since you added your own."
    if kind in ("VIDEO", "AUDIO"):
        from . import transcribe  # transcribe it now if this episode is set to that and there is no transcript yet
        t = transcribe.after_import(ep, kind, dest.name)
        if t:
            record["transcription_job"] = t["job_id"]
            record["message"] += " Transcribing it on this computer now."
    return record


def imported_files(ep: str) -> list[dict]:
    out = []
    d = store.episode_dir(ep)
    for sub in ("Source Media", "Original Transcript"):
        for f in sorted((d / sub).glob("*.import.json")):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
    return out


def folder_files(ep: str) -> list[dict]:
    """Every source file in the episode's Source Media and Original Transcript folders."""
    d = store.episode_dir(ep)
    imported = {(r["kind"] == "TRANSCRIPT", r["file_name"]): r for r in imported_files(ep)}
    out = []
    for sub in ("Source Media", "Original Transcript"):
        for f in sorted((d / sub).iterdir()) if (d / sub).is_dir() else []:
            if f.is_file() and not f.name.endswith((".import.json", ".ffprobe.json")):
                rec = imported.get((sub == "Original Transcript", f.name))
                out.append({"folder": sub, "file_name": f.name, "size_bytes": f.stat().st_size,
                            "import": rec})
    return out
