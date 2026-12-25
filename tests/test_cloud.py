"""The optional models on the internet, against a pretend server. No real key is ever used here."""

import base64
import json
import time

import numpy as np
import pytest
from test_agent import PretendLaptop, Script, step

from assistant.actions import SCHEMA
from assistant.agent import Agent, Talk
from assistant.brains import BrainError
from assistant.brains.cloud import QWEN, Careful, CloudAway, Gemini, Groq
from assistant.safety import is_private
from assistant.screen import Element, Screen

DONE = step("done", text="Okay.")
ONE = (("m", "minimal"),)


def gemini(server_or_address, quick=ONE, strong=(), **more):
    return Gemini("k", quick, strong, getattr(server_or_address, "address", server_or_address), **more)


def google(text=DONE):
    return 200, {}, json.dumps({"candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": text}]}}]}).encode()


def error(code, message=""):
    return code, {}, json.dumps({"error": {"code": code, "message": message}}).encode()


def test_gemini_gets_rules_picture_and_shape(server):
    server.answer(lambda *_: google())
    assert gemini(server, (("gemini-x", "minimal"),)).answer("rules", "task", SCHEMA, b"png") == DONE
    path, body, headers = server.seen[0]
    assert path == "/models/gemini-x:generateContent" and headers["x-goog-api-key"] == "k" and "k" not in path.split("/")
    assert body["contents"][0]["parts"][0]["inlineData"] == {"mimeType": "image/png", "data": base64.b64encode(b"png").decode()}
    assert body["generationConfig"]["responseFormat"]["text"]["schema"] == SCHEMA
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}  # its own choice would be slow


def asked(server):
    return [path.split("/")[-1].split(":")[0] for path, *_ in server.seen]


def test_checking_the_key_times_one_step(server):
    server.answer(lambda *_: google())
    assert gemini(server).check().startswith("Works. One step took 0.")


def test_a_gemini_model_the_key_cannot_use_is_passed_over_once(server):
    server.answer(lambda path, *_: error(404) if "/new:" in path else google())
    brain = gemini(server, (("new", "minimal"), ("old", "low")))
    assert brain.answer("r", "t", SCHEMA) == brain.answer("r", "t", SCHEMA) == DONE
    assert asked(server) == ["new", "old", "old"] and brain.used == "old"


def test_gemini_falls_back_to_the_older_way_of_asking_for_json(server):
    server.answer(lambda path, body, _: google() if b"responseJsonSchema" in body else error(400, 'Unknown name "responseFormat"'))
    brain = gemini(server)
    assert brain.answer("r", "t", SCHEMA) == brain.answer("r", "t", SCHEMA) == DONE
    assert len(server.seen) == 3  # it learns that once, not for every step


def test_a_model_that_refuses_the_thinking_setting_goes_without(server):
    server.answer(lambda path, body, _: error(400, "Thinking level is not supported") if b"thinkingLevel" in body else google())
    assert gemini(server).answer("r", "t", SCHEMA) == DONE


def test_a_stronger_model_only_when_steps_go_wrong(server):
    server.answer(lambda *_: google())
    brain = gemini(server, (("quick", "minimal"),), (("strong", "low"),))
    brain.answer("r", "t", SCHEMA)
    brain.harder = True
    brain.answer("r", "t", SCHEMA)
    assert asked(server) == ["quick", "strong"]


def limit(quota, delay):
    return 429, {}, json.dumps({"error": {"code": 429, "message": "quota", "details": [
        {"violations": [{"quotaId": quota}]}, {"retryDelay": delay}]}}).encode()


def test_a_model_at_its_limit_rests_and_the_next_one_goes_on(server):
    server.answer(lambda path, *_: limit("GenerateRequestsPerMinute-FreeTier", "20s") if "/a:" in path else google())
    waited = []
    brain = gemini(server, (("a", "minimal"), ("b", "minimal")), pause=waited.append)
    brain.answer("r", "t", SCHEMA)
    brain.answer("r", "t", SCHEMA)
    assert asked(server) == ["a", "b", "b"] and waited == []


def test_all_at_the_minute_limit_waits_and_a_day_limit_does_not(server):
    answers = [limit("GenerateRequestsPerMinute-FreeTier", "0.2s"), google(), limit("GenerateRequestsPerDay-FreeTier", "34s")]
    server.answer(lambda *_: answers.pop(0))
    waited = []
    brain = gemini(server, pause=lambda s: (waited.append(s), time.sleep(s)))
    assert brain.answer("r", "t", SCHEMA) == DONE and 0 < waited[0] <= 0.2
    with pytest.raises(CloudAway, match="free limit is used up"):
        brain.answer("r", "t", SCHEMA)
    assert len(waited) == 1


def test_gemini_listens_with_the_names_at_hand(server):
    server.answer(lambda *_: google(json.dumps({"heard": "ക്രോം thurannu infinity kit എടുക്ക്", "request": "chrome തുറന്ന് InfinityKit എടുക്ക്",
                                                "sure": True})))
    said = gemini(server).listen(np.zeros(16000, np.float32), 16000, ["InfinityKit", "Google Chrome"])
    assert said["sure"] and said["request"] == "chrome തുറന്ന് InfinityKit എടുക്ക്"
    parts = server.seen[0][1]["contents"][0]["parts"]
    assert base64.b64decode(parts[0]["inlineData"]["data"])[:4] == b"RIFF" and "InfinityKit" in parts[1]["text"]


def test_groq_asks_the_open_qwen_model(server):
    server.answer(lambda *_: (200, {}, json.dumps({"choices": [{"message": {"content": DONE}}]}).encode()))
    assert Groq("k", address=server.address).answer("rules", "task", SCHEMA, b"png") == DONE
    _, body, headers = server.seen[0]
    assert body["model"] == QWEN and headers["Authorization"] == "Bearer k" and headers["User-Agent"].startswith("ARGON/")
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


def test_groq_waits_for_the_next_minute_but_not_for_the_next_day(server):
    code, _, words = error(429, "quota")
    answers = [(code, {"Retry-After": "12.5"}, words), (200, {}, json.dumps({"choices": [{"message": {"content": DONE}}]}).encode()),
               (code, {"Retry-After": "40000"}, words)]
    server.answer(lambda *_: answers.pop(0))
    waited = []
    brain = Groq("k", address=server.address, pause=waited.append)
    assert brain.answer("r", "t", SCHEMA) == DONE and waited == [12.5]
    with pytest.raises(CloudAway, match="free limit is used up"):
        brain.answer("r", "t", SCHEMA)
    assert waited == [12.5]


def test_a_model_that_is_gone_is_noticed_when_the_key_is_checked(server):
    server.answer(lambda *_: (200, {}, json.dumps({"data": [{"id": "other"}]}).encode()))
    with pytest.raises(BrainError, match="no longer offers"):
        Groq("k", address=server.address).check()


@pytest.mark.parametrize("make", [gemini, lambda a: Groq("k", address=a)])
def test_a_wrong_key_reads_well_and_never_repeats_the_key(server, make):
    server.answer(lambda *_: error(401, "API key not valid: k-secret"))
    with pytest.raises(BrainError, match="didn't accept your key") as caught:
        make(server.address).answer("", "", {})
    assert "secret" not in str(caught.value) and not isinstance(caught.value, CloudAway)


def ready(*answers):
    script = Script(*answers)
    script.name, script.is_running, script.has_model = "laptop", lambda: True, lambda: True
    return script


@pytest.mark.parametrize("problem", [
    error(429, "quota"), error(503), error(402), error(413)])
def test_when_the_free_limit_runs_out_the_laptop_goes_on(server, problem):
    server.answer(lambda *_: problem)
    told, laptop = [], ready(step("scroll", text="down"), DONE)
    brain = Careful(Groq("k", address=server.address), lambda: laptop, told.append)
    brain.answer("r", "t", SCHEMA)
    brain.answer("r", "t", SCHEMA)
    assert len(server.seen) == 1 and len(laptop.messages) == 2  # it doesn't knock again in the same task
    assert "Going on with the model on this laptop" in told[0]


def test_without_internet_and_without_a_laptop_model_it_says_so():
    laptop = ready()
    laptop.has_model = lambda: False
    with pytest.raises(BrainError, match="isn't set up yet"):
        Careful(gemini("http://127.0.0.1:9"), lambda: laptop).answer("r", "t", SCHEMA)


def test_a_window_with_a_password_box_never_goes_to_the_cloud():
    cloud, laptop = Script(step("open_app", text="chat")), ready(DONE)
    computer = PretendLaptop()  # its chat window has a password box, its desktop has none
    result = Agent(Careful(cloud, lambda: laptop), computer, Talk(), settle=0).run("open chat")
    assert result.done and len(cloud.messages) == 1 and "Password" not in cloud.messages[0]
    assert "Password" in laptop.messages[0]


@pytest.mark.parametrize(("screen", "private"), [
    (Screen("Chats", "chat.exe", [Element(1, "edit", "Type a message", can_type=True)]), False),
    (Screen("Sign in", "chrome.exe", [Element(1, "edit", "", can_type=True, is_password=True)]), True),
    (Screen("Pay", "chrome.exe", [Element(1, "edit", "Card number", can_type=True)]), True),
    (Screen("Verify", "chrome.exe", [Element(1, "edit", "Enter OTP", can_type=True)]), True),
    (Screen("Federal Bank - Google Chrome", "chrome.exe"), True),
    (Screen("Home - Chrome", "chrome.exe", [
        Element(1, "edit", "Address and search bar", "onlinebanking.example/net banking", can_type=True)]), True),
    (Screen("InPrivate - Edge", "msedge.exe"), True), (Screen("PowerShell", "powershell.exe"), True),
    (Screen("SQL joins - YouTube", "chrome.exe", [Element(1, "edit", "Search", "sql joins", can_type=True)]), False),
])
def test_which_windows_are_private(screen, private):
    assert is_private(screen) is private
