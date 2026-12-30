"""The YouTube window of the Carousel Engine, in a real Chrome on a stand-in page: read the transcript, take a still, always without sound."""
import http.server
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

PAGE = """<!doctype html><title>Money talk - YouTube</title>
<script>window.ytInitialPlayerResponse={playabilityStatus:{status:'OK'},videoDetails:{title:'Money talk',author:'The show',lengthSeconds:'6'}}</script>
<div id="movie_player"><video src="/v.webm" preload="auto"></video></div>
<div id="description-inline-expander"><button id="expand" onclick="document.getElementById('d').hidden=false">more</button></div>
<ytd-video-description-transcript-section-renderer id="d" hidden><button onclick="document.getElementById('t').innerHTML=
'<transcript-segment-view-model><div>0:00</div><div>0 seconds</div><div>paise bachao</div></transcript-segment-view-model><transcript-segment-view-model><div>0:03</div><div>3 seconds</div><div>pehle din</div></transcript-segment-view-model>'">Show transcript</button></ytd-video-description-transcript-section-renderer>
<div id="t"></div>"""


@pytest.fixture()
def window(tmp_path, monkeypatch):
    from app import carousels_youtube as yt
    chrome = next((str(p) for p in Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome")), None) or yt.chrome()
    if not chrome or not shutil.which("ffmpeg"):
        pytest.skip("needs Chrome and FFmpeg")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:d=6:r=10", "-c:v", "libvpx", "-g", "5", str(tmp_path / "v.webm")], check=True)
    (tmp_path / "watch").write_text(PAGE)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=str(tmp_path))

        def guess_type(self, path):
            return "video/webm" if str(path).endswith("webm") else "text/html"

        def do_GET(self):                                # with parts of the video, as YouTube gives them: without, a jump takes 25 s
            part = self.headers.get("Range", "")
            if not part or not self.path.endswith("webm"):
                return super().do_GET()
            data = (tmp_path / "v.webm").read_bytes()
            a, _, b = part.removeprefix("bytes=").partition("-")
            a, b = int(a), min(int(b or len(data) - 1), len(data) - 1)
            self.send_response(206)
            for k, v in (("Content-Type", "video/webm"), ("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {a}-{b}/{len(data)}"), ("Content-Length", str(b - a + 1))):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data[a:b + 1])

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("PB_YOUTUBE_BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("PB_CHROME", chrome)
    monkeypatch.setenv("PB_CHROME_ARGS", "--headless=new --no-sandbox --disable-gpu")
    yield lambda vid="abcdefghijk": yt.Window(vid, tmp_path / "profile")
    srv.shutdown()


def test_the_window_reads_the_transcript_and_takes_a_still(window, tmp_path):
    with window() as w:
        assert w.info["title"] == "Money talk" and "--mute-audio" in w.p.args
        assert [(x["start"], x["text"]) for x in w.transcript()] == [(0.0, "paise bachao"), (3.0, "pehle din")]
        assert w.still(2, tmp_path / "s.jpg", 180)
        p = w.p
    from PIL import Image
    assert Image.open(tmp_path / "s.jpg").size == (320, 180) and p.poll() is not None


STUCK = "Object.defineProperty(document.querySelector('video'), 'readyState', { get: () => 0 }), 1"


def test_a_video_that_stops_loading_is_opened_again(window, tmp_path, monkeypatch):
    from app import carousels_youtube as yt
    monkeypatch.setattr(yt, "WAITS", (0, 1))
    with window() as w:
        w._js(STUCK)
        assert w.still(2, tmp_path / "s.jpg", 180) and not w.lost and w.opened == 0


def test_a_video_that_stays_stuck_ends_without_a_black_picture(window, tmp_path, monkeypatch):
    from app import carousels_youtube as yt
    monkeypatch.setattr(yt, "WAITS", (0, 1))
    with window() as w:
        go = w._go
        monkeypatch.setattr(w, "_go", lambda: (go(), w._js(STUCK)))
        w._js(STUCK)
        assert not w.still(3, tmp_path / "black.jpg", 180) and w.lost and not (tmp_path / "black.jpg").exists()


PLAYER = """<script>
// Like YouTube's player: a jump before the video has played locks it, and after the first jump an ad comes up. A pause during the ad locks it too.
const v = document.querySelector('video'), box = document.getElementById('movie_player')
let played = false, ads = 0
window.locked = false
const lock = () => { window.locked = true; Object.defineProperty(v, 'readyState', { get: () => 0 }) }
box.getPlayerState = () => window.locked ? -1 : v.paused ? 2 : 1
v.addEventListener('playing', () => { played = true })
v.addEventListener('pause', () => { if (box.className) lock() })
v.addEventListener('seeking', () => {
  if (!played) lock()
  else if (!ads++) { v.play(); box.className = 'ad-showing'; setTimeout(() => { box.className = ''; v.currentTime = 0 }, 1500) }
})
</script>"""


def test_it_lets_the_video_start_and_an_ad_end_before_it_jumps(window, tmp_path):
    page = tmp_path / "watch"
    page.write_text(page.read_text() + PLAYER)
    with window() as w:
        assert w.still(3, tmp_path / "s.jpg", 180) and w.opened == 0
        assert w._js("[window.locked, ads > 1, Math.round(document.querySelector('video').currentTime)]") == [False, True, 3]
        assert len(w.burst(3, tmp_path, 1.5)) >= 8 and not w._js("window.locked")


def test_without_1080p_it_takes_what_there_is_and_says_so(window, tmp_path, monkeypatch):
    with window() as w:
        w.patience = 1000
        goes, go = [], w._go
        monkeypatch.setattr(w, "_go", lambda: (goes.append(1), go()))
        assert w.still(2, tmp_path / "a.jpg", 1080) and w.still(3, tmp_path / "b.jpg", 1080)
        assert w.low == 360 and goes == [1] and not w.lost
        assert '1080' in w._js("localStorage.getItem('yt-player-quality')")


def test_a_few_seconds_as_they_play(window, tmp_path):
    with window() as w:
        got = w.burst(3, tmp_path, 1.5)
        assert len(got) >= 8 and 2.2 <= got[0][0] < got[-1][0] < 4.2 and got[0][1].stat().st_size > 1000
        assert w.still(3, tmp_path / "s.jpg", 180)


def test_a_page_that_reloads_while_it_is_asked(window):
    with window() as w:
        again = "(sessionStorage.n = (+sessionStorage.n || 0) + 1, sessionStorage.n < 2 ? (setTimeout(() => location.reload(), 200), new Promise((r) => setTimeout(r, 9000, 'old'))) : 'new')"
        assert w._js(again, 20) == "new"


def test_the_pictures_so_far_are_enough(tmp_path):
    from app import carousels_pictures as cp

    class W:
        info, lost, n = {"seconds": 600}, False, 0

        def still(self, t, f, tall):
            self.n += 1
            self.lost = self.n > 5
            return not self.lost
    assert len(cp.from_window(W(), tmp_path / "x", "whole", lambda k, n: None)) == 5


def test_allowing_it_opens_youtube_once(window, tmp_path):
    from app import carousels_youtube as yt
    yt.try_out(tmp_path / "profile2")


@pytest.mark.parametrize("url,vid", [("https://youtu.be/abcdefghijk?si=x", "abcdefghijk"), ("youtube.com/watch?v=abcdefghijk&t=4", "abcdefghijk"), ("https://www.youtube.com/shorts/abcdefghijk", "abcdefghijk")])
def test_any_kind_of_link(url, vid):
    from app import carousels_youtube as yt
    assert yt.parse(url) == vid
