"""Stopping a Clip covers job half way. Shashank, 2026-12-29: "claude stop whatever thimbnail bot is doing". There was no button for it, so
Podcast Brain had to be closed.

A job checks here before each thing it does, and its programs (Claude, the transcriber, ffmpeg) are started through here, so they end at once.
Only threads of the job itself listen (mine): an episode that works on something at the same time goes on."""
from __future__ import annotations

import subprocess
import sys
import threading
import time


class Stopped(BaseException):
    """The editor pressed Stop. Not an Exception, so the many places that go on without a picture or a photo let it through."""


COVERS = "covers"          # each kind of job has its own Stop: Clip covers, and the Carousel Engine (carousels.py)
_events: dict[str, threading.Event] = {}
_here = threading.local()
_lock = threading.Lock()
_programs: dict[subprocess.Popen, str] = {}


def _kind() -> str:
    return getattr(_here, "kind", COVERS)


def _event(kind: str | None = None) -> threading.Event:
    return _events.setdefault(kind or _kind(), threading.Event())


def mine() -> bool:
    """Whether this thread works for a job that can be stopped."""
    return getattr(_here, "mine", False)


def listen(on: bool = True, kind: str = COVERS) -> None:
    _here.mine, _here.kind = on, kind


def helpers() -> dict:
    """For a ThreadPoolExecutor: its threads belong to the same job as this one."""
    return {"initializer": listen, "initargs": (mine(), _kind())}


def ask(kind: str = COVERS) -> None:
    """Stop the job of this kind that is running."""
    with _lock:
        _event(kind).set()
        for p, whose in list(_programs.items()):
            if whose == kind:
                _end(p)


def asked(kind: str | None = None) -> bool:
    return _event(kind).is_set()


def clear(kind: str | None = None) -> None:
    _event(kind).clear()


def check() -> None:
    if mine() and _event().is_set():
        raise Stopped


def sleep(seconds: float) -> None:
    if not mine():
        time.sleep(seconds)
    elif _event().wait(max(0.0, seconds)):
        raise Stopped


def _end(p: subprocess.Popen) -> None:
    """The program and what it started itself: on Windows python.exe in a .venv only starts the real one."""
    try:
        if p.poll() is None and sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=20)
        if p.poll() is None:
            p.kill()
    except (OSError, subprocess.TimeoutExpired):
        pass


class running:
    """with running(p): the program ends when the job is stopped. After it, the job stops too."""

    def __init__(self, p: subprocess.Popen):
        self.p = p

    def __enter__(self):
        if mine():
            with _lock:
                _programs[self.p] = _kind()
                if _event().is_set():
                    _end(self.p)
        return self.p

    def __exit__(self, *_):
        with _lock:
            _programs.pop(self.p, None)
        check()


def run(cmd, *, input=None, timeout=None, capture_output=False, **kw) -> subprocess.CompletedProcess:  # noqa: A002 - named as in subprocess.run
    """subprocess.run for a job that can be stopped."""
    check()
    if capture_output:
        kw.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    p = subprocess.Popen(cmd, **kw)
    with running(p):
        try:
            out, err = p.communicate(input, timeout=timeout)
        except BaseException:
            _end(p)
            p.communicate()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)
