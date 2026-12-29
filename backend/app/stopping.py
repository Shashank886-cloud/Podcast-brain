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


_asked = threading.Event()
_here = threading.local()
_lock = threading.Lock()
_programs: set[subprocess.Popen] = set()


def mine() -> bool:
    """Whether this thread works for a job that can be stopped."""
    return getattr(_here, "mine", False)


def listen(on: bool = True) -> None:
    _here.mine = on


def helpers() -> dict:
    """For a ThreadPoolExecutor: its threads belong to the same job as this one."""
    return {"initializer": listen, "initargs": (mine(),)}


def ask() -> None:
    """Stop the job that is running."""
    with _lock:
        _asked.set()
        for p in _programs:
            _end(p)


def asked() -> bool:
    return _asked.is_set()


def clear() -> None:
    _asked.clear()


def check() -> None:
    if mine() and _asked.is_set():
        raise Stopped


def sleep(seconds: float) -> None:
    if not mine():
        time.sleep(seconds)
    elif _asked.wait(max(0.0, seconds)):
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
                _programs.add(self.p)
                if _asked.is_set():
                    _end(self.p)
        return self.p

    def __exit__(self, *_):
        with _lock:
            _programs.discard(self.p)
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
