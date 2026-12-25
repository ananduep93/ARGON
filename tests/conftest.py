"""Shared by the tests."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def server():
    """A small web server that answers what the test tells it to."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        reply = staticmethod(lambda path, body, headers: (200, {}, b"{}"))

        def _do(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append((self.path, json.loads(body or b"null"), dict(self.headers)))
            code, headers, data = Handler.reply(self.path, body, self.headers)
            self.send_response(code)
            for name, value in {"Content-Length": str(len(data)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _do

        def log_message(self, *_):
            pass

    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    web.address, web.seen = f"http://127.0.0.1:{web.server_port}", seen
    web.answer = lambda f: setattr(Handler, "reply", staticmethod(f))
    yield web
    web.shutdown()
