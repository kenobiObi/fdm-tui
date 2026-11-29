"""Small local HTTP server used by the tests (supports Range, failures and HTML pages)."""

import base64
import hashlib
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIG_DATA = os.urandom(12 * 1024 * 1024 + 123)  # ~12 MiB
SMALL_DATA = os.urandom(5000)
BIG_SHA256 = hashlib.sha256(BIG_DATA).hexdigest()
COUNTERS = {"flaky": 0}
STATE = {"etag": '"v1"'}  # current ETag of /etag.bin (tests change it to simulate a modified file)
SEEN = {"if_range": []}  # values of the If-Range headers received
USERNAME, PASSWORD = "alice", "s3cret"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send_data(self, data, filename=None, ranges=True, etag=None):
        range_header = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        if if_range is not None:
            SEEN["if_range"].append(if_range)
        if etag and if_range and if_range != etag:
            range_header = None  # the validator does not match: send the whole (new) file
        start, end, code = 0, len(data) - 1, 200
        if range_header and ranges:
            match = re.match(r"bytes=(\d+)-(\d*)", range_header)
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else len(data) - 1
            end = min(end, len(data) - 1)
            code = 206
        body = data[start:end + 1]
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        if ranges:
            self.send_header("Accept-Ranges", "bytes")
        if etag:
            self.send_header("ETag", etag)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        try:
            for i in range(0, len(body), 16384):
                self.wfile.write(body[i:i + 16384])
        except Exception:  # the client may close the connection early
            pass

    def _send_empty(self, code):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = self.path
        if path.startswith("/big.bin"):
            self._send_data(BIG_DATA)
        elif path.startswith("/etag.bin"):
            self._send_data(BIG_DATA, etag=STATE["etag"])
        elif path.startswith("/secret.bin"):
            expected = "Basic " + base64.b64encode(f"{USERNAME}:{PASSWORD}".encode()).decode()
            if self.headers.get("Authorization") != expected:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="test zone"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_data(BIG_DATA)
        elif path.startswith("/cookie.bin"):  # needs the cookie session=abc123
            cookies = [c.strip() for c in self.headers.get("Cookie", "").split(";")]
            if "session=abc123" not in cookies:
                self._send_empty(403)
                return
            self._send_data(SMALL_DATA)
        elif path.startswith("/cookie-echo.txt"):  # returns the Cookie header it received
            self._send_data(("Cookie: " + self.headers.get("Cookie", "")).encode())
        elif path.startswith("/redirect-cookie"):  # redirects to another host name (same server)
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/cookie-echo.txt")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path.startswith("/norange.bin"):
            self._send_data(BIG_DATA, ranges=False)
        elif path.startswith("/cd"):
            self._send_data(SMALL_DATA, filename="../../evil name.pdf")
        elif path.startswith("/small.txt"):
            self._send_data(SMALL_DATA)
        elif path.startswith("/flaky.bin"):  # fails twice with 503, then works
            COUNTERS["flaky"] += 1
            if COUNTERS["flaky"] <= 2:
                self._send_empty(503)
                return
            self._send_data(BIG_DATA)
        elif path.startswith("/page"):
            html = (b'<a href="big.bin">x</a><a href="/cd.pdf">p</a><img src="img/a.png">'
                    b'<a href="mailto:x">m</a><a href="/page2">no</a><a href="big.bin#frag">dup</a>')
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        else:
            self._send_empty(404)


def start(port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
