"""The whole app, windows included, with a pretend Windows underneath."""

import ctypes
import importlib
import json
import os
import sys
import time
import types
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
if sys.platform == "win32":
    pytest.skip("the real thing is tested in tests_windows", allow_module_level=True)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402
from test_agent import PretendLaptop, Script, step  # noqa: E402

from assistant.speech import Heard  # noqa: E402


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(ctypes, "windll", MagicMock(), raising=False)
    ctypes.windll.user32.GetAsyncKeyState.return_value = 0
    keys = types.SimpleNamespace(is_down=lambda k: False, mouse_at=lambda: (0, 0), last_own_move=0.0, press=lambda k: None)
    hands = types.SimpleNamespace(apps={"Google Chrome": "c"}, load_apps=lambda: None, did=[])
    hands.has_window = lambda name: False
    hands.open_id = lambda app_id: hands.did.append(app_id)
    laptop = types.ModuleType("assistant.win.laptop")
    laptop.WindowsHands, laptop.WindowsLaptop = lambda: hands, None
    win = types.ModuleType("assistant.win")
    win.keys, win.apps = keys, MagicMock()
    for name, module in {"assistant.win": win, "assistant.win.laptop": laptop, "assistant.win.keys": keys,
                         "assistant.win.apps": win.apps}.items():
        monkeypatch.setitem(sys.modules, name, module)
    sys.modules.pop("assistant.app", None)
    module = importlib.import_module("assistant.app")  # a fresh copy that sees this pretend Windows
    from assistant.settings import Settings
    Settings(set_up=True, welcomed=True).save()
    qt = QApplication.instance() or QApplication([])
    made = module.Assistant(qt, quiet_start=True)
    made.hands_, made.keys_, made.laptop_ = hands, keys, PretendLaptop()
    made.laptop_.app = "chat"
    made._real_laptop = made.laptop_
    made._has_ai = lambda: True
    yield made
    made.stopper.stop()
    made.jobs.put(None)
    made.bar.hide()
    sys.modules.pop("assistant.app", None)


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        if check():
            return True
        time.sleep(0.01)
    return False


def press(app, text):
    next(b for b in app.bar.findChildren(QPushButton) if b.text() == text and b.isVisible()).click()


def test_an_instant_command_needs_no_model(app):
    app.ask("chrome thurakku")
    assert until(lambda: app.bar.line.text() == "Opening Google Chrome.")
    assert app.hands_.did == ["c"] and not app.busy


def test_without_an_ai_an_unknown_request_is_no_error(app, monkeypatch):
    app._has_ai = lambda: False
    app.ask("reply to Arun that I am late")
    assert until(lambda: "I don't know that one yet" in app.bar.line.text())
    assert not app.busy and not app.frame.isVisible()
    app.ask("opan crome")
    assert until(lambda: "id you mean" in app.bar.line.text())
    app._answered("yes" if len(app.offered) == 1 else "1")
    assert until(lambda: app.hands_.did == ["c"])


@pytest.mark.parametrize(("answer", "sent"), [("Yes, do it", ["hi"]), ("No, stop here", [])])
def test_a_task_asks_before_it_sends(app, answer, sent):
    app._brain = lambda: Script(step("type", 2, "hi"), step("click", 3), step("done", text="Sent."))
    app.ask("reply hi")
    assert until(lambda: app.bar.step.isVisible())
    assert app.bar.step.text() == 'Click "Send" in "Chats"' and '"hi"' in app.bar.why.text()
    assert app.frame.isVisible() and app.laptop_.sent == []
    press(app, answer)
    assert until(lambda: not app.busy)
    assert app.laptop_.sent == sent and not app.frame.isVisible()


def test_escape_twice_closes_an_open_question(app):
    app._brain = lambda: Script(step("click", 3))
    app.ask("send it")
    assert until(lambda: app.bar.step.isVisible())
    app.stopper.stop()
    assert until(lambda: not app.busy)
    assert app.laptop_.sent == []


def test_the_model_can_ask_something(app):
    script = Script(step("ask", text="Which Arun?"), step("done", text="Okay."))
    app._brain = lambda: script
    app.ask("message Arun")
    assert until(lambda: app.bar.answer.isVisible())
    app.bar.answer.setText("Arun K")
    press(app, "Answer")
    assert until(lambda: not app.busy)
    assert "Arun K" in script.messages[1]


def test_a_sure_command_runs_and_shows_what_was_heard(app):
    app._heard(Heard("open Google Chrome", "ക്രോം തുറക്ക്", sure=True))
    assert until(lambda: app.hands_.did == ["c"] and not app.busy)
    assert app.bar.line.text() == "Opening Google Chrome." and "ക്രോം തുറക്ക്" in app.bar.why.text()


def test_an_unknown_task_goes_to_the_ai_only_after_a_yes(app):
    script = Script(step("done", text="Okay."))
    app._brain = lambda: script
    app._heard(Heard("message arun on vatsap", ai=True))
    assert "Should the AI try" in app.bar.line.text() and not app.busy
    app._answered("yes")
    assert until(lambda: script.messages and not app.busy)
    assert "misheard" in script.messages[0] and "Google Chrome" in script.messages[0]


def test_an_unsure_command_takes_a_spoken_answer(app):
    unsure = Heard("ക തുറക്കോ", "ക തുറക്കോ", choices=["open Google Chrome", "open YouTube"])
    app._heard(unsure)
    assert "id you mean" in app.bar.line.text() and app.hands_.did == []
    app._answered("yes")  # there are two, so it asks which
    assert app.bar.line.text() == "Which one?" and app.hands_.did == []
    app._answered("no")
    assert not app.bar.isVisible() and not app.busy
    app._heard(unsure)
    press(app, "1   Open Google Chrome")
    assert until(lambda: app.hands_.did == ["c"] and not app.busy)
    app._heard(unsure)  # the same sound again needs no question
    assert until(lambda: app.hands_.did == ["c", "c"] and not app.busy)
    app._heard(Heard("കം തുറക്ക", "കം തുറക്ക", choices=["open Google Chrome"]))
    app._answered("yes")
    assert until(lambda: app.hands_.did == ["c", "c", "c"] and not app.busy)


def test_words_nobody_understands_do_nothing(app):
    typed = []
    app.hands_.type = lambda words, patience: typed.append(words) or ""
    app._heard(Heard("നാളെ മഴ പെയ്യും", "നാളെ മഴ പെയ്യും"))
    assert "I don't know that one yet" in app.bar.line.text() and not app.busy and app.hands_.did == []
    app._answered("2")  # to type it
    assert until(lambda: typed == ["നാളെ മഴ പെയ്യും"])


class PretendMicrophone:
    def __init__(self, *parts):
        self.sound, self.opened, self.at = np.concatenate(parts).astype(np.float32), 0, 0.0

    def start(self):
        self.opened, self.at = self.opened + 1, time.monotonic()

    def so_far(self):
        return self.sound[:int((time.monotonic() - self.at) * 16000)]

    def level(self):
        return 0.5

    def stop(self):
        return self.so_far()


def seconds_of(loud, seconds):
    return np.random.default_rng(3).normal(0, 0.05 if loud else 0.0005, int(16000 * seconds))


@pytest.fixture
def ears(app, monkeypatch):
    monkeypatch.setattr(type(sys.modules["assistant.app"].models.SPEECH["en"]), "ready", True)
    app.turn.microphone = PretendMicrophone(seconds_of(0, 0.2), seconds_of(1, 0.5), seconds_of(0, 9))
    monkeypatch.setattr(app.listener, "hear", lambda *_: Heard("open Google Chrome", "Open Chrome.", sure=True))
    return app


def test_the_shortcut_listens_and_stops_by_itself(ears):
    started = time.monotonic()
    ears._shortcut_pressed()
    assert ears.turn.listening and ears.bar.line.text() == "Listening" and not ears.bar.input.isVisible()
    assert until(lambda: ears.hands_.did == ["c"] and not ears.busy)
    took = time.monotonic() - started
    assert 1.4 < took < 2.0, took  # 0.7 seconds of talking, 0.8 of quiet, and then at once
    assert "last word to start 0." in (Path(os.environ["LOCALAPPDATA"]) / "ARGON" / "times.txt").read_text()


def test_escape_closes_the_microphone(ears):
    ears.listen()
    ears.keys_.is_down = lambda key: key == "escape"
    assert until(lambda: not ears.turn.listening)
    ears.keys_.is_down = lambda key: False
    assert not ears.bar.isVisible() and ears.hands_.did == []


def test_silence_does_nothing(ears):
    ears.turn.microphone.sound = seconds_of(0, 9)
    ears.listen()
    assert until(lambda: not ears.turn.listening, 8)
    assert not ears.bar.isVisible() and not ears.busy and ears.hands_.did == []


def test_the_question_opens_the_microphone_for_the_answer(ears, monkeypatch):
    monkeypatch.setattr(ears.listener, "answer", lambda sound: "yes")
    ears._heard(Heard("ക തുറക്കോ", "ക തുറക്കോ", choices=["open Google Chrome"]))
    assert ears.turn.listening and "Say yes or no" in ears.bar.why.text()
    assert until(lambda: ears.hands_.did == ["c"])


def test_the_first_start(app, monkeypatch):
    module = sys.modules["assistant.app"]
    here = []
    monkeypatch.setattr(type(module.models.SPEECH["en"]), "ready", property(lambda self: bool(here)))
    monkeypatch.setattr(module.models, "download_ears", lambda progress, cancelled, waiting: (progress(5, 10), here.append(1)))
    monkeypatch.setattr(module, "Microphone", lambda: PretendMicrophone(seconds_of(0, 0.2), seconds_of(1, 0.5), seconds_of(0, 9)))
    monkeypatch.setattr(app.listener, "warm_up", lambda known: here.append("warm"))
    app.settings.welcomed = False
    app.listen()  # nothing to hear with yet, so this opens the first start instead
    welcome = app.welcome
    assert welcome.isVisible() and not welcome.close_.isEnabled()
    welcome.get.click()
    assert until(lambda: welcome.ears.done and "warm" in here) and welcome.close_.isEnabled()
    welcome.check.click()
    assert until(lambda: welcome.mic.done)
    app._heard(Heard("open Google Chrome", "Open Chrome.", sure=True))
    assert until(lambda: welcome.first.done)
    welcome.close_.click()
    assert not welcome.isVisible() and app.settings.welcomed and app.settings.voice


def test_the_cloud_is_used_only_when_chosen_and_it_shows(app, monkeypatch):
    module = sys.modules["assistant.app"]
    monkeypatch.setattr(module, "api_key", lambda code: "k")
    assert not app._cloud_voice()  # a key alone switches nothing on
    app.settings.brain = "gemini"
    brain = app._brain()
    assert brain.name == "Gemini"
    assert until(lambda: "goes to Google" in app.bar.cloud.text())
    monkeypatch.setattr(module, "api_key", lambda code: None)
    with pytest.raises(module.BrainError, match="needs your key"):
        app._brain()


def test_when_gemini_cannot_listen_the_laptops_words_stay(app, monkeypatch):
    module = sys.modules["assistant.app"]
    monkeypatch.setattr(module, "api_key", lambda code: "k")
    monkeypatch.setattr(type(module.models.SPEECH["en"]), "ready", True)
    monkeypatch.setattr(app.listener, "hear", lambda *_: Heard("reply hi", "reply hi", sure=False))

    def away(*_):
        raise module.BrainError("Limit.")
    monkeypatch.setattr(module.Gemini, "listen", away)
    app.settings.cloud_voice = True
    sound = np.ones(16000, np.float32) * np.sin(np.arange(16000))
    heard = app._second_look(sound, app._understand(sound))
    assert heard.text == "reply hi" and "Limit." in heard.note and not heard.sure


def test_the_laptops_own_model_listens_to_long_sentences_and_the_user_sees_them(app, monkeypatch):
    module = sys.modules["assistant.app"]
    monkeypatch.setattr(module, "api_key", lambda code: None)
    monkeypatch.setattr(type(module.models.SPEECH["ml"]), "ready", True)
    monkeypatch.setattr(app.listener, "hear", lambda *_: Heard("ബോട്ട് പാർഡ് തുറന്ന് ഹലോ"))
    monkeypatch.setattr(module.ollama, "on_this_laptop", lambda *_: {"gemma4:e4b"})
    monkeypatch.setattr(module.ollama.Ollama, "listen", lambda self, *_: {"heard": "x", "request": "chrome തുറക്ക്", "sure": True})
    sound = np.sin(np.arange(16000)).astype(np.float32)
    heard = app._second_look(sound, app._understand(sound))
    assert heard.text == "chrome തുറക്ക്" and not heard.sure
    app._heard(heard)
    assert "Should I do this" in app.bar.line.text() and not app.busy and app.hands_.did == []
    monkeypatch.setattr(module.ollama, "on_this_laptop", lambda *_: {"qwen3.5:4b"})  # this one has no ears
    assert app._second_look(sound, app._understand(sound)).text == "ബോട്ട് പാർഡ് തുറന്ന് ഹലോ"


def test_a_crash_is_written_down_and_the_app_lives_on(app):
    app._brain = lambda: 1 / 0
    app.ask("reply hi")
    assert until(lambda: "went wrong" in app.bar.line.text())
    app.ask("open chrome")
    assert until(lambda: app.hands_.did == ["c"])


def test_settings_open_and_save(app, monkeypatch):
    monkeypatch.setattr(sys.modules["assistant.app"], "api_key", lambda code: None)
    monkeypatch.setattr("assistant.brains.ollama.Ollama.is_running", lambda self: False)
    app.open_settings()
    window = app.window
    window.services["gemini"].choice.setChecked(True)
    assert window.brain == "gemini" and not window.on_laptop.isChecked()
    window.save()
    assert window.isVisible() and "needs your key" in window.problem.text()
    window.on_laptop.setChecked(True)
    assert window.brain == "laptop"
    window.voice.setChecked(True)
    window.save()
    assert "speech models" in window.problem.text()
    window.voice.setChecked(False)
    window.save()
    assert not window.isVisible()
    assert json.loads((Path(os.environ["LOCALAPPDATA"]) / "ARGON" / "settings.json").read_text())["set_up"] is True


def test_a_download_reports_and_finishes(app, monkeypatch):
    done = []
    job = app._job(lambda: bool(done), lambda progress, cancelled: (progress(3_300_000_000, 3_300_000_000), done.append(1)))
    from assistant.ui.settings_window import Row
    row = Row("Model", "facts", job)
    row.button.click()
    assert until(lambda: row.button.text() == "Ready")
    assert row.note.text() == "facts"


def test_a_failed_download_offers_another_try(app):
    from assistant.models import DownloadError
    from assistant.ui.settings_window import Row

    def fails(progress, cancelled):
        raise DownloadError("Try your phone's hotspot.")
    row = Row("Model", "facts", app._job(lambda: False, fails))
    row.button.click()
    assert until(lambda: row.button.text() == "Try again") and "hotspot" in row.note.text()


def offer(app, monkeypatch, tmp_path):
    from assistant import updates
    release = updates.Release("9.0.0", "https://example.invalid/x.exe", 90_000_000, "0" * 64)
    started, quits = [], []
    monkeypatch.setattr(updates, "newest", lambda: release)
    monkeypatch.setattr(updates, "install", started.append)
    app.quit = lambda: quits.append(True)
    return updates, started, quits


def test_an_update_installs_only_after_a_yes(app, monkeypatch, tmp_path):
    updates, started, quits = offer(app, monkeypatch, tmp_path)
    monkeypatch.setattr(updates, "fetch", lambda release, progress: (progress(1, 2), tmp_path / "setup.exe")[1])
    app.check_updates(asked=True)
    assert until(lambda: "Version 9.0.0 is out" in app.bar.line.text())
    assert started == [] and quits == []
    press(app, "Update now (90 MB)")
    assert until(lambda: quits)
    assert started == [tmp_path / "setup.exe"]


def test_a_broken_update_changes_nothing(app, monkeypatch, tmp_path):
    updates, started, quits = offer(app, monkeypatch, tmp_path)

    def broken(release, progress):
        raise updates.UpdateError("Nothing changed.")
    monkeypatch.setattr(updates, "fetch", broken)
    app.check_updates(asked=True)
    assert until(lambda: "is out" in app.bar.line.text())
    press(app, "Update now (90 MB)")
    assert until(lambda: app.bar.line.text() == "Nothing changed.")
    assert started == [] and quits == [] and not app.busy


def test_the_daily_look_can_be_switched_off(app, monkeypatch):
    looks = []
    monkeypatch.setattr(sys.modules["assistant.updates"], "newest", lambda: looks.append(1))
    app.settings.look_for_updates = False
    app.check_updates()
    time.sleep(0.1)
    assert looks == []
