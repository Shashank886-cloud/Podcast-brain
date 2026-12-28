"""A stand-in for Google Drive's download host, so import tests never touch the real Drive."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FILES: dict[str, tuple[str, bytes]] = {}   # id -> (file name, bytes)
SCENARIO: dict[str, str] = {}              # id -> normal | confirm | not_shared | quota | flaky | slow | html_body | missing
HITS: dict[str, int] = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="text/html; charset=utf-8", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        fid = q.get("id", "")
        HITS[fid] = HITS.get(fid, 0) + 1
        sc = SCENARIO.get(fid, "missing")
        if sc == "missing":
            return self._send(404, b"<html><body>Not Found</body></html>")
        if sc == "not_shared":
            return self._send(403, b"<html><body>You need access. Request access, or switch to an account with access. "
                                   b"<a href='https://accounts.google.com/ServiceLogin'>Sign in</a></body></html>")
        if sc == "quota":
            return self._send(200, b"<html><body><p>Sorry, you can't view or download this file at this time.</p><p>Too many users "
                                   b"have viewed or downloaded this file recently. Please try accessing the file again later.</p></body></html>")
        if sc == "html_body":  # an error page served as if it were the file
            return self._send(200, b"<!DOCTYPE html><html><head><title>Error</title></head><body>oops</body></html>",
                              ctype="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="episode.mp4"'})
        if sc == "confirm" and q.get("confirm") != "t":
            base = f"http://{self.headers['Host']}"
            page = (f'<html><body><p>Google Drive can\'t scan this file for viruses.</p>'
                    f'<form id="download-form" action="{base}/download" method="get">'
                    f'<input type="submit" value="Download anyway"/>'
                    f'<input type="hidden" name="id" value="{fid}">'
                    f'<input type="hidden" name="export" value="download">'
                    f'<input type="hidden" name="confirm" value="t">'
                    f'<input type="hidden" name="uuid" value="0d3f-uuid"></form></body></html>').encode()
            return self._send(200, page)
        name, data = FILES[fid]
        start = 0
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            start = int(rng[6:].split("-")[0])
        disp = {"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{name}"}
        if start >= len(data) and start:
            return self._send(416, b"", ctype="text/plain")
        chunk = data[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(chunk)))
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        for k, v in disp.items():
            self.send_header(k, v)
        self.end_headers()
        if sc == "flaky" and HITS[fid] == 1:  # first try: send half, then drop the connection
            self.wfile.write(chunk[: len(chunk) // 2])
            self.wfile.flush()
            self.close_connection = True
            return
        if sc == "slow":  # about 5 MB a second
            try:
                for i in range(0, len(chunk), 1 << 18):
                    self.wfile.write(chunk[i:i + (1 << 18)])
                    time.sleep(0.05)
            except OSError:  # the other side hung up: cancelled
                self.close_connection = True
            return
        self.wfile.write(chunk)


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":  # used by the browser tests: python mock_drive.py PORT
    import sys
    from http.server import ThreadingHTTPServer as S
    FILES["TRANSCRIPTE2E1"] = ("ep2 transcript.txt", "तो फाइनली 2027 इज ऑलमोस्ट हियर।\nHimeesh: welcome\n".encode())
    SCENARIO["TRANSCRIPTE2E1"] = "normal"
    SCENARIO["NOTSHAREDE2E1"] = "not_shared"
    S(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
