"""A YouTube link for the Carousels page: what is said in the video, and stills of it.

Shashank, 2026-12-30: "there are some YouTube videos, some podcasts for which we need carousels, which have been posted ... we can just post the
YouTube link for the podcast, and you pull screenshots, create carousels, find relevant topics".

The video is opened in a Chrome window of Podcast Brain's own (its own profile, not signed in to anything, always without sound: "can you just
turn off the sound? It's annoying"). carousels_youtube.js runs in that page: it opens "Show transcript", reads it, and draws the picture that is
on screen at a given second. The video is never downloaded. When YouTube asks something only a person may answer, the window waits for them.
It is meant for the show's own videos.

Chrome is steered through its own DevTools port, on this computer only, with the few lines of WebSocket it takes, so nothing has to be installed."""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import stopping

SCRIPT = Path(__file__).with_name("carousels_youtube.js")
ANSWER_S = 300        # how long the window waits for somebody to answer YouTube's question
ID = re.compile(r"[A-Za-z0-9_-]{11}")


class YouTubeProblem(Exception):
    pass


def base() -> str:
    """Where videos are opened; tests point this at a page of their own."""
    return os.environ.get("PB_YOUTUBE_BASE", "https://www.youtube.com").rstrip("/")


def parse(url: str) -> str:
    """The video's id from any kind of YouTube link."""
    u = (url or "").strip()
    if not u:
        raise YouTubeProblem("Paste a YouTube link first.")
    p = urlparse(u if re.match(r"^https?://", u) else "https://" + u)
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = ""
    if host == "youtu.be":
        vid = p.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com"):
        parts = p.path.strip("/").split("/")
        vid = parts[1] if parts[0] in ("shorts", "live", "embed") and len(parts) > 1 else (parse_qs(p.query).get("v") or [""])[0]
    else:
        raise YouTubeProblem("That isn't a YouTube link. For a Google Drive link, switch to Google Drive first.")
    if not ID.fullmatch(vid):
        raise YouTubeProblem("That link doesn't lead to one video. Open the video on YouTube and copy its link.")
    return vid


def chrome() -> str | None:
    """Google Chrome on this computer (or Edge, which works the same)."""
    given = os.environ.get("PB_CHROME")
    if given:
        return given
    places = []
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        places = [Path(r) / x for x in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe") for r in roots if r]
    elif sys.platform == "darwin":
        places = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    found = next((str(p) for p in places if p.exists()), None)
    return found or next((x for x in map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")) if x), None)


# ------------------------------------------------------------------ talking to Chrome

class _Socket:
    """The part of WebSocket that Chrome's DevTools need: text messages, both ways."""

    def __init__(self, url: str, timeout: float = 30):
        p = urlparse(url)
        self.s = socket.create_connection((p.hostname, p.port), timeout)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self.s.sendall((f"GET {p.path} HTTP/1.1\r\nHost: {p.hostname}:{p.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self._more()
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise OSError("Chrome didn't accept the connection.")

    def _more(self) -> None:
        got = self.s.recv(1 << 16)
        if not got:
            raise OSError("The YouTube window was closed.")
        self.buf += got

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            self._more()
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, op: int, data: bytes) -> None:
        n, mask = len(data), secrets.token_bytes(4)
        size = bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack("!H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack("!Q", n)
        self.s.sendall(bytes([0x80 | op]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send(self, text: str) -> None:
        self._frame(1, text.encode())

    def get(self, timeout: float) -> str | None:
        """The next message, or None when nothing came. A message that has begun is always read to its end."""
        if not self.buf:
            self.s.settimeout(timeout)
            try:
                self._more()
            except TimeoutError:
                return None
        self.s.settimeout(60)
        out = b""
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack("!H", self._take(2))[0] if n == 126 else struct.unpack("!Q", self._take(8))[0] if n == 127 else n
            data, op = self._take(n), a & 15
            if op == 8:
                raise OSError("The YouTube window was closed.")
            if op == 9:
                self._frame(10, data)
            if op in (0, 1, 2):
                out += data
                if a & 128:
                    return out.decode("utf-8", "replace")
            elif not out:
                return None

    def close(self) -> None:
        try:
            self.s.close()
        except OSError:
            pass


def try_out(profile: Path) -> None:
    """Open YouTube's first page once and see that it answers, when somebody allows it on a new computer."""
    with Window("", profile) as w:
        for _ in range(90):                              # a new profile's first page took 42 s on a real PC
            stopping.sleep(1)
            r = (w._call("Runtime.evaluate", {"expression": "[document.readyState, location.host, document.title].join('|')", "returnByValue": True}).get("result") or {}).get("value") or ""
            state, host, _title = (r.split("|") + ["", ""])[:3]
            if state in ("interactive", "complete") and host and host != "newtab":
                if host == urlparse(base()).netloc or "youtube" in host:
                    return
                break
        raise YouTubeProblem("The Chrome window opened, but YouTube didn't. Check the internet connection and press Allow again.")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


WAITS = (0, 15, 45, 90, 180)          # s before each new try when a video is stuck


class _Changed(YouTubeProblem):
    """The page was replaced while it was being asked."""


# Shashank, 2026-12-30: "turn it up to 1080p on your own and take images ONLY in that quality", and when YouTube doesn't give it, "take screeshots and upscale". This is YouTube's own setting for it, as if chosen in its menu.
SHARP = """try { const now = Date.now(); localStorage.setItem('yt-player-quality', JSON.stringify({ data: JSON.stringify({ quality: 1080, previousQuality: 1080 }), creation: now, expiration: now + 2592e6 })) } catch {}"""


class Window:
    """with Window(video id, folder for its profile) as w: w.info, w.transcript(), w.still(second, height)."""

    patience = 25000     # ms to wait for the picture in 1080p

    def __init__(self, vid: str, profile: Path, say=None):
        self.vid, self.profile, self.say = vid, profile, say or (lambda text: None)
        self.p, self.ws, self.n, self.info = None, None, 0, {}
        self.opened, self.lost = 0, False                # times the page was opened again since the last still; no more stills to be had
        self.low = 0                                     # the height YouTube gave when it didn't give 1080p; those stills are enlarged (carousels_pictures.sharp)

    def __enter__(self) -> "Window":
        self._start()
        return self

    def _start(self) -> None:
        exe = chrome()
        if not exe:
            raise YouTubeProblem("Google Chrome isn't on this computer, and a YouTube link needs it. Install Chrome, or use a Google Drive link.")
        self.profile.mkdir(parents=True, exist_ok=True)
        self.port = _free_port()
        args = [exe, f"--remote-debugging-port={self.port}", "--remote-debugging-address=127.0.0.1", f"--user-data-dir={self.profile}", "--mute-audio",
                "--no-first-run", "--no-default-browser-check", "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding", "--window-size=1920,1080", "--lang=en-US", *os.environ.get("PB_CHROME_ARGS", "").split(), "about:blank"]
        self.p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self._connect()
            self._call("Page.enable")
            self._call("Page.addScriptToEvaluateOnNewDocument", {"source": SHARP})
            self._go()
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_) -> None:
        try:
            if self.ws:
                self.ws.send(json.dumps({"id": 0, "method": "Browser.close"}))
                self.p.wait(8)
        except Exception:  # noqa: BLE001 - then it is ended below
            pass
        if self.ws:
            self.ws.close()
        if self.p and self.p.poll() is None:
            stopping._end(self.p)
        self.ws = None

    def _connect(self) -> None:
        for _ in range(60):
            stopping.sleep(0.5)
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{self.port}/json/list", timeout=3) as r:
                    page = next((t for t in json.loads(r.read()) if t.get("type") == "page"), None)
                if page:
                    self.ws = _Socket(page["webSocketDebuggerUrl"])
                    return
            except OSError:
                continue
        raise YouTubeProblem("The YouTube window didn't open. Try again.")

    def _call(self, method: str, params: dict | None = None, wait_s: float = 60) -> dict:
        self.n += 1
        me, end = self.n, time.monotonic() + wait_s
        try:
            self.ws.send(json.dumps({"id": me, "method": method, "params": params or {}}))
            while time.monotonic() < end:
                stopping.check()
                got = self.ws.get(1)
                m = json.loads(got) if got else {}
                if m.get("id") == me:
                    if m.get("error"):
                        raise _Changed("The YouTube window stopped answering. Try again.")
                    return m.get("result") or {}
        except OSError:
            raise YouTubeProblem("The YouTube window was closed before the work was done. Leave it open, it closes by itself.")
        raise YouTubeProblem("YouTube took too long to answer. Check the internet connection and try again.")

    def _js(self, code: str, wait_s: float = 60):
        """What this comes to in the page. The script is put in again when the page has changed."""
        moved = 0
        while True:
            try:
                r = self._call("Runtime.evaluate", {"expression": f"window.__pb ? ({code}) : '__none'", "awaitPromise": True, "returnByValue": True}, wait_s)
            except _Changed:                             # the page moved on meanwhile: a new profile's first page does
                moved += 1
                if moved > 4:
                    raise
                stopping.sleep(1)
                continue
            if r.get("exceptionDetails"):
                raise YouTubeProblem("The YouTube page didn't work as expected. Try again, or use a Google Drive link.")
            value = (r.get("result") or {}).get("value")
            if value != "__none":
                return value
            moved += 1
            if moved > 4:
                return None
            self._call("Runtime.evaluate", {"expression": SCRIPT.read_text(encoding="utf-8")})

    def _go(self) -> None:
        self._call("Page.navigate", {"url": f"{base()}/watch?v={self.vid}&hl=en" if self.vid else f"{base()}/"})
        if self.vid:
            self._open_video()

    def _open_video(self) -> None:
        stopping.sleep(1.5)
        end, told = time.monotonic() + ANSWER_S, False
        while True:
            self.info = self._js("__pb.info()", 60) or {}
            asks = self.info.get("asks")
            if self.info.get("ok") and not asks:
                break
            if asks == "gone":
                raise YouTubeProblem("YouTube doesn't show this video: it may be private or removed. Check the link.")
            if time.monotonic() > end or (not asks and told):
                raise YouTubeProblem("YouTube asked a question in its window that nobody answered. Try again and answer it there, or use a Google Drive link." if asks
                                     else "The video didn't start in the YouTube window. Try again, or use a Google Drive link.")
            told = True
            if asks:
                self.say("YouTube is asking something in the Chrome window that just opened. Answer it there and the work goes on by itself.")
                stopping.sleep(4)
        if self.info.get("live"):
            raise YouTubeProblem("This is a live video. Wait until it has ended.")
        self.say("Starting the video. If YouTube shows an ad first, the work goes on by itself when the ad ends.")
        self._js("__pb.start()", 180)                    # before any jump; if it doesn't start, the first picture tries it again

    def transcript(self) -> list[dict]:
        """What is said, with times. Empty when YouTube has no transcript of it."""
        rows = [x for x in self._js("__pb.transcript()", 90) or [] if x.get("text")]
        length = float(self.info.get("seconds") or 0)
        for x, after in zip(rows, rows[1:] + [None]):
            x["end"] = round(min(float(after["start"]) if after else (length or x["start"] + 8), x["start"] + 30), 2)
        return [{"start": float(x["start"]), "end": max(x["end"], x["start"] + 0.5), "text": x["text"]} for x in rows]

    def _reopen(self) -> None:
        """The video is stuck: the page again, then a new window after a longer and longer wait."""
        wait, self.opened, info = WAITS[self.opened], self.opened + 1, self.info
        try:
            if not wait:
                self._go()
            else:
                self.say(f"YouTube's player got stuck. Trying again in {wait} seconds…")
                self.__exit__()
                stopping.sleep(wait)
                self._start()
        except YouTubeProblem:
            if self.p.poll() is not None and not wait:   # somebody closed the window
                raise
        self.info = self.info if self.info.get("ok") else info

    def burst(self, t: float, d: Path, length: float = 3.2) -> list[tuple[float, Path]]:
        """Small pictures of the seconds around t, about ten a second."""
        got, a = [], max(0.0, t - length / 2)
        while not self.lost and not got:
            got = (self._js(f"__pb.burst({a:.2f}, {length}, 540)", 400) or []) if self.ws else []
            if not got:
                if self.opened >= len(WAITS):
                    self.lost = True
                else:
                    self._reopen()
        out = []
        for k, (at, url) in enumerate(got):
            f = d / f"near-{k:03d}.jpg"
            f.write_bytes(base64.b64decode(url.split(",", 1)[1]))
            out.append((float(at), f))
        return out

    def still(self, t: float, dest: Path, tall: int = 1080) -> bool:
        """One still. A long video can stop loading halfway (seen on Windows, 2026-12-30): then _reopen."""
        got = ""
        while not self.lost:
            got = str(self._js(f"__pb.still({float(t):.2f}, {int(tall)}, {4000 if self.low else self.patience})", 400) or "") if self.ws else ""
            what, _, rest = got.partition(":")
            if what in ("low", "none"):
                height, _, soft = rest.partition(",")
                if what == "low" and not self.low and not self.opened:   # once more on a fresh page before this is accepted
                    self._reopen()
                    continue
                self.low, got = int(height or 0), soft
            if got.startswith("data:image/jpeg;base64,"):
                self.opened = 0
                break
            if self.opened >= len(WAITS):
                self.lost = True
                break
            self._reopen()
        if self.lost:
            return False
        dest.write_bytes(base64.b64decode(got.split(",", 1)[1]))
        return dest.stat().st_size > 2000
