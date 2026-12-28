"""Uses an NVIDIA graphics card, when the computer has one that works, for the two slow jobs: speech-to-text
(faster-whisper) and writing video (FFmpeg's h264_nvenc). Everything falls back to the processor, so a computer
without a card, or with a driver that doesn't fit, behaves exactly as before. PB_GPU=off switches it off.

The speech libraries are in backend/requirements-gpu.txt (start.ps1 installs them when it finds an NVIDIA card).
This file must import nothing from the app: transcribe_worker.py loads it on its own."""
from __future__ import annotations

import functools
import os
import subprocess
import sys
from pathlib import Path

CPU = {"device": "cpu", "compute_type": "int8"}
CUDA = {"device": "cuda", "compute_type": "int8_float16"}  # large-v3 fits a 4 GB card this way


def off() -> bool:
    return os.environ.get("PB_GPU", "").strip().lower() in ("off", "0", "no")


@functools.lru_cache(maxsize=1)
def _add_libraries() -> bool:
    """Lets Windows find the CUDA libraries that pip put in site-packages/nvidia. True when they are there."""
    try:
        import nvidia
    except ImportError:
        return False
    bins = [b for root in nvidia.__path__ for b in Path(root).glob("*/bin") if b.is_dir()]
    if sys.platform == "win32":
        for b in bins:
            os.add_dll_directory(str(b))
        # CTranslate2 opens some of them by name later on, which looks at PATH only
        os.environ["PATH"] = os.pathsep.join([*map(str, bins), os.environ.get("PATH", "")])
    return bool(bins)


@functools.lru_cache(maxsize=1)
def speech() -> bool:
    """Can faster-whisper use the graphics card here?"""
    if off() or sys.platform != "win32" or not _add_libraries():
        return False
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0 and "int8_float16" in ctranslate2.get_supported_compute_types("cuda")
    except Exception:  # noqa: BLE001  any trouble with the card means: use the processor
        return False


def whisper(name: str, **kw):
    """A faster-whisper model, on the graphics card if it loads there, else on the processor."""
    from faster_whisper import WhisperModel
    if speech():
        try:
            return WhisperModel(name, **CUDA, **kw)
        except (RuntimeError, ValueError) as e:
            if kw.get("local_files_only") and "cuda" not in str(e).lower() and "memory" not in str(e).lower():
                raise
            print(f"graphics card not used: {e}", file=sys.stderr)
    return WhisperModel(name, **CPU, **kw)


@functools.lru_cache(maxsize=1)
def video() -> bool:
    """Can this FFmpeg write H.264 with the graphics card? Asked by writing a few frames: being listed isn't enough
    (FFmpeg 8.1 and newer refuse NVIDIA drivers older than 610)."""
    if off():
        return False
    try:
        p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=0.2",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def h264(preset: str, crf: int) -> list[str]:
    """FFmpeg's arguments for writing H.264: the graphics card when it can, else x264 with this preset and crf.
    The card's quality scale runs differently: measured on a real reel (Quadro T1000), cq 25 matches x264's crf 18 in
    picture quality (SSIM 0.995) and file size, hence the + 6 (a little on the safe side)."""
    if video():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(crf + 6), "-b:v", "0", "-spatial-aq", "1"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf)]
