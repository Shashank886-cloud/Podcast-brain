"""Background music for reels (Shashank, 2026-12-10: music from a free royalty-free library, Pixabay Music; "go ahead").

The show keeps its tracks in one folder, the Music Library, next to the episodes. The cut puts one calm track under the
whole reel, low and ducked under the voices. Pixabay's Content License allows this without credit.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import config
from .engine import settings as cfg

AUDIO = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")


def folder() -> Path:
    d = config.library() / "Music Library"
    d.mkdir(parents=True, exist_ok=True)
    return d


def on() -> bool:
    return bool((cfg.load().get("reel_format") or {}).get("music"))


def tracks() -> list[dict]:
    out = []
    for p in sorted(folder().iterdir()):
        if p.is_file() and p.suffix.lower() in AUDIO:
            try:
                d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(p)],
                                              capture_output=True, text=True, timeout=20).stdout or "{}")
                secs = round(float(d.get("format", {}).get("duration") or 0))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                secs = None
            out.append({"path": str(p), "name": p.stem, "seconds": secs})
    return out


def instructions() -> str:
    """The music part of a reel's production instructions; empty when music is off."""
    if not on():
        return ""
    spec = cfg.load()["reel_format"]["music"]
    lst = "\n".join(f"- {t['path']} ({t['seconds']} s)" if t["seconds"] else f"- {t['path']}" for t in tracks())
    return ("\n\nBACKGROUND MUSIC (the editor's standard for every reel): " + spec +
            " Pick the one track below whose mood fits this reel best, and prefer one not used by the episode's other reels. "
            "The tracks are royalty-free (Pixabay Content License, no credit needed). Name the track you used in the evidence.\n"
            + lst)


class MusicProblem(Exception):
    pass


async def upload(name: str, body) -> dict:
    """A track from the editor's computer, streamed into the Music Library."""
    from . import drive
    safe = drive.safe_name(name or "", "track")
    if Path(safe).suffix.lower() not in AUDIO:
        raise MusicProblem("That isn't a music file. Use an MP3, WAV or M4A track.")
    dest = folder() / safe
    part = dest.with_suffix(dest.suffix + ".part")
    size = 0
    with part.open("wb") as fh:
        async for chunk in body:
            fh.write(chunk)
            size += len(chunk)
    if not size:
        part.unlink(missing_ok=True)
        raise MusicProblem("The upload was empty.")
    part.replace(dest)
    return {"tracks": tracks()}
