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
    keys = types.SimpleNamespace(is_down=lambda k: False, mouse_at=lambda: (0, 0), last_own_move=0.0, press=lambda k: None)
    hands = types.SimpleNamespace(apps={"Google Chrome": "c"}, load_apps=lambda: None, did=[])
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
    Settings(set_up=True).save()
    qt = QApplication.instance() or QApplication([])
    made = module.Assistant(qt, quiet_start=True)
    made.hands_, made.keys_, made.laptop_ = hands, keys, PretendLaptop()
    made.laptop_.app = "chat"
    made._real_laptop = made.laptop_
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


def test_a_task_without_ollama_explains_itself(app, monkeypatch):
    monkeypatch.setattr("assistant.brains.ollama.Ollama.is_running", lambda self: False)
    app.ask("reply to Arun that I am late")
    assert until(lambda: "Ollama isn't running" in app.bar.line.text())
    assert not app.busy and not app.frame.isVisible()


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


def test_a_heard_task_waits_for_enter_but_a_heard_command_runs(app):
    app.news.heard.emit(Heard("reply to Arun that I am late"))
    assert until(lambda: app.bar.input.text() == "reply to Arun that I am late")
    assert not app.busy
    app.news.heard.emit(Heard("ക്രോം തുറക്കൂ"))
    assert until(lambda: app.hands_.did == ["c"])


def test_an_unsure_command_shows_choices_and_waits(app):
    app.news.heard.emit(Heard("ക തുറക്കോ", "ക തുറക്കോ", choices=["open Google Chrome", "open Paint"]))
    assert until(lambda: "Did you mean" in app.bar.why.text())
    assert app.hands_.did == [] and app.bar.input.text() == "ക തുറക്കോ"
    press(app, "Open Google Chrome")
    assert until(lambda: app.hands_.did == ["c"])


def test_a_spoken_task_tells_the_model_the_names_here(app):
    script = Script(step("done", text="Okay."))
    app._brain = lambda: script
    app.news.heard.emit(Heard("message arun on vatsap"))
    assert until(lambda: app.bar.input.text() == "message arun on vatsap")
    app.ask(app.bar.input.text())
    assert until(lambda: script.messages and not app.busy)
    assert "misheard" in script.messages[0] and "Google Chrome" in script.messages[0]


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
    import numpy as np
    module = sys.modules["assistant.app"]
    monkeypatch.setattr(module, "api_key", lambda code: "k")
    monkeypatch.setattr(type(module.models.SPEECH["en"]), "ready", True)
    monkeypatch.setattr(app.listener, "hear", lambda *_: Heard("reply hi", "reply hi", sure=False))

    def away(*_):
        raise module.BrainError("Limit.")
    monkeypatch.setattr(module.Gemini, "listen", away)
    app.settings.cloud_voice = True
    heard = app._understand(np.ones(16000, np.float32) * np.sin(np.arange(16000)), "en")
    assert heard.text == "reply hi" and "Limit." in heard.note and not heard.sure


def test_the_laptops_own_model_listens_to_long_sentences_and_the_user_sees_them(app, monkeypatch):
    import numpy as np
    module = sys.modules["assistant.app"]
    monkeypatch.setattr(module, "api_key", lambda code: None)
    monkeypatch.setattr(type(module.models.SPEECH["ml"]), "ready", True)
    monkeypatch.setattr(app.listener, "hear", lambda *_: Heard("ബോട്ട് പാർഡ് തുറന്ന് ഹലോ"))
    monkeypatch.setattr(module.ollama, "on_this_laptop", lambda *_: {"gemma4:e4b"})
    monkeypatch.setattr(module.ollama.Ollama, "listen", lambda self, *_: {"heard": "x", "request": "chrome തുറക്ക്", "sure": True})
    sound = np.sin(np.arange(16000)).astype(np.float32)
    heard = app._understand(sound, "ml")
    assert heard.text == "chrome തുറക്ക്" and heard.ask
    app.news.heard.emit(heard)
    assert until(lambda: app.bar.input.text() == "chrome തുറക്ക്")
    assert not app.busy and app.hands_.did == []
    monkeypatch.setattr(module.ollama, "on_this_laptop", lambda *_: {"qwen3.5:4b"})  # this one has no ears
    assert app._understand(sound, "ml").text == "ബോട്ട് പാർഡ് തുറന്ന് ഹലോ"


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
