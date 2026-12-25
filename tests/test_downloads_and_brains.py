"""The parts that use the network, against small pretend servers on this machine."""

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from assistant import models
from assistant.actions import SCHEMA
from assistant.brains import BrainError
from assistant.brains.claude import Claude
from assistant.brains.ollama import Ollama
from assistant.settings import Settings

DATA = bytes(range(256)) * 9000


@pytest.fixture
def server():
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


def ranged(path, body, headers):
    start = int(headers.get("Range", "bytes=0-")[6:-1])
    return (206 if start else 200), {}, DATA[start:]


def test_a_broken_download_goes_on_where_it_stopped(server, tmp_path):
    server.answer(ranged)
    target = tmp_path / "model.onnx"
    (tmp_path / "model.onnx.part").write_bytes(DATA[:500_000])
    file = models.File("model.onnx", len(DATA), hashlib.sha256(DATA).hexdigest())
    assert models._fetch(server.address, target, file, lambda done: None, lambda: False)
    assert target.read_bytes() == DATA and server.seen[0][2]["Range"] == "bytes=500000-"


def test_a_wrong_file_is_thrown_away(server, tmp_path):
    server.answer(ranged)
    file = models.File("model.onnx", len(DATA), "0" * 64)
    with pytest.raises(models.DownloadError):
        models._fetch(server.address, tmp_path / "model.onnx", file, lambda done: None, lambda: False)
    assert list(tmp_path.iterdir()) == []


def test_ollama_is_asked_for_one_small_json_answer(server):
    server.answer(lambda *_: (200, {}, json.dumps({"message": {"content": '{"action": "done"}'}}).encode()))
    assert Ollama("m", address=server.address).answer("rules", "task", SCHEMA, b"png") == '{"action": "done"}'
    path, body, _ = server.seen[0]
    assert path == "/api/chat" and body["format"] == SCHEMA and body["think"] is False and body["messages"][1]["images"] == ["cG5n"]


def test_ollama_problems_read_well(server):
    server.answer(lambda *_: (404, {}, b"{}"))
    with pytest.raises(BrainError, match="press Download"):
        Ollama("m", address=server.address).answer("", "", {})
    with pytest.raises(BrainError, match="isn't running"):
        Ollama("m", address="http://127.0.0.1:9").answer("", "", {})


def test_ollama_download_reports_progress(server):
    lines = [{"status": "pulling"}, {"digest": "a", "total": 10, "completed": 5}, {"digest": "b", "total": 30, "completed": 30},
             {"digest": "a", "total": 10, "completed": 10}, {"status": "success"}]
    server.answer(lambda *_: (200, {}, b"\n".join(json.dumps(line).encode() for line in lines)))
    news = []
    Ollama("m", address=server.address).download(lambda *n: news.append(n))
    assert news[-1] == (40, 40)


def claude(server):
    brain = Claude("test-key")
    brain._client = brain._client.with_options(base_url=server.address, max_retries=0)
    return brain


def message(stop="end_turn"):
    return json.dumps({"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": stop,
                       "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
                       "content": [{"type": "text", "text": '{"action": "done"}'}]}).encode()


def test_claude_request_and_answer(server):
    server.answer(lambda *_: (200, {"Content-Type": "application/json"}, message()))
    assert claude(server).answer("rules", "task", SCHEMA, b"png") == '{"action": "done"}'
    body = server.seen[0][1]
    assert body["output_config"]["format"]["schema"] == SCHEMA and body["system"] == "rules"
    assert [part["type"] for part in body["messages"][0]["content"]] == ["image", "text"]


def test_claude_problems_read_well(server):
    server.answer(lambda *_: (401, {"Content-Type": "application/json"},
                              b'{"type":"error","error":{"type":"authentication_error","message":"x"}}'))
    with pytest.raises(BrainError, match="API key"):
        claude(server).answer("", "x", SCHEMA)
    server.answer(lambda *_: (200, {"Content-Type": "application/json"}, message("refusal")))
    with pytest.raises(BrainError, match="declined"):
        claude(server).answer("", "x", SCHEMA)


def test_settings_survive_and_ignore_rubbish(tmp_path):
    path = tmp_path / "settings.json"
    Settings(voice=True, voice_language="ml").save(path)
    assert Settings.load(path).voice_language == "ml"
    path.write_text('{"voice": "yes", "unknown": 1, "brain": "claude"}')
    loaded = Settings.load(path)
    assert loaded.voice is False and loaded.brain == "claude"
    path.write_text("not json")
    assert Settings.load(path) == Settings()
