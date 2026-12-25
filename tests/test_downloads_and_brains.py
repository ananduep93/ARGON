"""The parts that use the network, against small pretend servers on this machine."""

import hashlib
import json

import numpy as np
import pytest

from assistant import models
from assistant.actions import SCHEMA
from assistant.brains import BrainError
from assistant.brains.claude import Claude
from assistant.brains.ollama import Ollama, best
from assistant.settings import Settings

DATA = bytes(range(256)) * 9000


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


def test_the_laptops_model_can_listen(server):
    said = {"heard": "നോട്ട്പാഡ് തുറക്ക്", "request": "Notepad തുറക്ക്", "sure": True}
    server.answer(lambda *_: (200, {}, json.dumps({"choices": [{"message": {"content": json.dumps(said)}}]}).encode()))
    assert Ollama("m", address=server.address).listen(np.zeros(1600), 16000, ["Notepad"]) == said
    sent = server.seen[0][1]["messages"][1]["content"]
    assert sent[0]["type"] == "input_audio" and "Notepad" in sent[1]["text"]
    server.answer(lambda *_: (400, {}, b"{}"))  # a model without ears
    assert Ollama("m", address=server.address).listen(np.zeros(1600), 16000, []) is None


def test_the_best_model_that_is_here_is_used(server):
    server.answer(lambda *_: (200, {}, json.dumps({"models": [{"name": "small"}, {"name": "other"}]}).encode()))
    assert best(["large", "small"], server.address).model == "small"
    assert best(["large", "larger"], server.address).model == "large"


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


LOOKUP = ('pull model manifest: Get "https://registry.ollama.ai/v2/library/gemma4/manifests/e4b": dial tcp: lookup registry.ollama.ai: '
          'no such host')


def ollama_that_says(server, pull, sites, taken):
    """An Ollama whose pull answers with these lines, and a Hugging Face that has DATA."""
    def answer(path, body, headers):
        if path == "/api/pull":
            return 200, {}, b"\n".join(json.dumps(line).encode() for line in pull)
        if path.startswith("/api/blobs/"):
            digest = path.split(":")[-1]
            if body:
                taken[digest] = body
            return (200 if digest in taken else 404), {}, b""
        if path == "/api/create":
            taken["create"] = json.loads(body)
            return 200, {}, b'{"status": "success"}'
        sites.append(path)
        return ranged(path, body, headers)
    server.answer(answer)


@pytest.fixture
def small_copy(server, monkeypatch, tmp_path):
    monkeypatch.setattr(models, "folder", lambda: tmp_path)
    monkeypatch.setattr(models, "_address", lambda copy, file: f"{server.address}/{copy.repo}/{file.name}")
    sha = hashlib.sha256(DATA).hexdigest()
    copy = models.Copy("maker/model", "abcdef1234", (models.File("model.gguf", len(DATA), sha),), {"renderer": "r", "parser": "p"})
    monkeypatch.setitem(models.BRAINS, "m", models.BrainModel("Model", "Maker", "MIT", len(DATA), "", copy))
    return copy


def test_when_ollamas_site_cannot_be_found_the_model_comes_from_hugging_face(server, small_copy):
    taken, sites, news = {}, [], []
    ollama_that_says(server, [{"status": "pulling manifest"}, {"error": LOOKUP}], sites, taken)
    Ollama("m", address=server.address).download(lambda *n: news.append(n))
    sha = small_copy.files[0].sha256
    assert taken[sha] == DATA and news[-1] == (len(DATA), len(DATA))
    assert taken["create"] == {"model": "m", "files": {"model.gguf": f"sha256:{sha}"}, "license": "Model by Maker, MIT",
                               "renderer": "r", "parser": "p"}
    assert not small_copy.path.exists()  # Ollama has it now, so nothing is kept twice


def test_a_copy_that_was_started_goes_on_there(server, small_copy):
    taken, sites = {}, []
    ollama_that_says(server, [{"status": "success"}], sites, taken)
    small_copy.path.mkdir(parents=True)
    (small_copy.path / "model.gguf.part").write_bytes(DATA[:700_000])
    Ollama("m", address=server.address).download(lambda *_: None)
    assert taken[small_copy.files[0].sha256] == DATA and not any(path == "/api/pull" for path, *_ in server.seen)


def test_when_no_site_can_be_found_it_says_what_to_do(server, small_copy, monkeypatch):
    ollama_that_says(server, [{"error": LOOKUP}], [], {})
    monkeypatch.setattr(models, "_address", lambda *_: "http://127.0.0.1:9/x")
    with pytest.raises(models.DownloadError, match="hotspot") as caught:
        Ollama("m", address=server.address).download(lambda *_: None)
    assert "dial tcp" not in str(caught.value) and "registry" not in str(caught.value)


@pytest.mark.parametrize(("said", "shown"), [
    ("pull model manifest: 412: The model you are attempting to pull requires a newer version of Ollama.", "newer Ollama"),
    ("write /x: no space left on device", "disk is full"), ("max retries exceeded: something", "something")])
def test_other_download_problems_read_well(server, said, shown):
    server.answer(lambda *_: (200, {}, json.dumps({"error": said}).encode()))
    with pytest.raises(BrainError, match=shown):
        Ollama("other", address=server.address).download(lambda *_: None)


def test_a_download_that_breaks_off_is_not_started_again(server, small_copy):
    ollama_that_says(server, [{"digest": "a", "total": 10, "completed": 5}, {"error": "dial tcp: connection reset"}], [], {})
    with pytest.raises(BrainError, match="goes on where it was"):
        Ollama("m", address=server.address).download(lambda *_: None)


def test_a_line_that_drops_goes_on_by_itself(server, tmp_path):
    def cut(path, body, headers):
        start = int(headers.get("Range", "bytes=0-")[6:-1])
        return (206 if start else 200), {"Content-Length": str(len(DATA) - start)}, DATA[start:start + 900_000]
    server.answer(cut)
    file = models.File("model.onnx", len(DATA), hashlib.sha256(DATA).hexdigest())
    assert models._fetch(server.address, tmp_path / "model.onnx", file, lambda done: None, lambda: False)
    assert len(server.seen) == 3


def test_every_file_is_pinned():
    for copy in [b.copy for b in models.BRAINS.values()]:
        assert len(copy.revision) == 40 and all(len(f.sha256) == 64 for f in copy.files)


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
    Settings(voice=False, brain="groq").save(path)
    assert Settings.load(path).brain == "groq"
    path.write_text('{"voice": "yes", "unknown": 1, "brain": "claude"}')
    loaded = Settings.load(path)
    assert loaded.voice is True and loaded.brain == "claude"
    path.write_text("not json")
    assert Settings.load(path) == Settings()


def test_the_hearing_models_go_on_by_themselves_when_the_internet_drops(monkeypatch):
    from assistant import models
    calls, words, seen = [], [], []

    def download(model, progress, cancelled):
        calls.append(model.language)
        progress(model.size // 2, model.size)
        if len(calls) in (1, 2):
            raise models.CantFind("no such site")
        progress(model.size, model.size)
        return True
    monkeypatch.setattr(models, "download", download)
    assert models.download_ears(lambda done, total: seen.append(done / total), lambda: False, words.append, lambda seconds: None)
    assert calls == ["en", "en", "en", "ml"] and len(words) == 2 and seen[-1] == 1
