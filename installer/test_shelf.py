"""For .github/workflows/installer.yml: a folder on this computer, shown the way Google Drive shows a shared one. test_shelf.py FOLDER PORT"""
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SHELF = Path(sys.argv[1])


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        files = {f"testfile{p.stem[-12:]}": p for p in SHELF.glob("*.zip")}
        if u.path == "/embeddedfolderview":
            body, kind = "".join(f'<div class="flip-entry" id="entry-{i}"><div class="flip-entry-title">{p.name}</div></div>' for i, p in files.items()).encode(), "text/html"
        else:
            body, kind = files[parse_qs(u.query)["id"][0]].read_bytes(), "application/zip"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("127.0.0.1", int(sys.argv[2])), Handler).serve_forever()
