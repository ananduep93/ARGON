"""First-run setup and settings in one window. Nothing downloads until its own button is pressed."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLineEdit, QProgressBar, QScrollArea, QVBoxLayout, QWidget

from .. import APP_NAME, VERSION
from ..models import BRAINS, SPEECH, readable
from . import look
from .bar import button, label

OLLAMA_PAGE = "https://ollama.com/download/windows"


@dataclass
class Job:
    """One thing that can be downloaded. The app fills in how."""

    is_ready: Callable[[], bool]
    start: Callable[["Row"], None]
    cancel: Callable[[], None]


class Row(QFrame):
    """One model: its name, size, maker, licence and a button."""

    changed = Signal()

    def __init__(self, title: str, facts: str, job: Job):
        super().__init__()
        self.job = job
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 6, 0, 6)
        words = QVBoxLayout()
        words.setSpacing(3)
        self.note = label(facts, "soft")
        self.facts = facts
        self.meter = QProgressBar(textVisible=False)
        self.meter.hide()
        words.addWidget(label(title))
        words.addWidget(self.note)
        words.addWidget(self.meter)
        box.addLayout(words, 1)
        self.button = button("Download", "", self._pressed)
        box.addWidget(self.button)
        self._busy = False
        self.refresh()

    def _pressed(self) -> None:
        if self._busy:
            self.job.cancel()
            return
        self._busy = True
        self.button.setText("Cancel")
        self.meter.setRange(0, 0)
        self.meter.show()
        self.job.start(self)

    def progress(self, done: int, total: int) -> None:  # both in thousands of bytes
        self.meter.setRange(0, 1000)
        self.meter.setValue(int(1000 * done / max(1, total)))
        self.note.setText(f"{readable(done * 1000)} of {readable(total * 1000)}")

    def finished(self, problem: str) -> None:
        self._busy = False
        self.meter.hide()
        self.note.setText(problem or self.facts)
        self.refresh()
        self.changed.emit()

    def refresh(self) -> None:
        if not self._busy:
            ready = self.job.is_ready()
            self.button.setText("Ready" if ready else "Download")
            self.button.setEnabled(not ready)


class Mail(QObject):
    """Carries news from a download thread to the window."""

    progress = Signal(int, int)
    finished = Signal(str)


class SettingsWindow(QWidget):
    saved = Signal()

    def __init__(self, settings, jobs: dict[str, Job], ollama_state: Callable[[], str], start_ollama: Callable[[], None],
                 get_key: Callable[[], str | None], set_key: Callable[[str | None], None],
                 check_updates: Callable[[], None] = lambda: None):
        super().__init__()
        self.settings, self._ollama_state, self._start_ollama = settings, ollama_state, start_ollama
        self._get_key, self._set_key = get_key, set_key
        self.setObjectName("window")
        self.setWindowTitle(f"{APP_NAME} settings")
        self.setWindowIcon(look.icon())
        self.setStyleSheet(look.SHEET)
        self.resize(600, 720)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(widgetResizable=True)
        inside = QWidget(objectName="inside")
        scroll.setWidget(inside)
        outer.addWidget(scroll)
        self.body = QVBoxLayout(inside)
        self.body.setContentsMargins(30, 26, 30, 26)
        self.body.setSpacing(8)

        self.body.addWidget(label(f"Set up {APP_NAME}" if not settings.set_up else f"{APP_NAME} settings", "title"))
        self.body.addWidget(label(
            "Opening apps, searching, volume and screenshots work now, with no download. Press Ctrl + Alt + Space "
            "anywhere to start.", "soft"))

        brain = BRAINS[settings.laptop_model]
        self._section("Multi-step tasks",
                      "Clicking and typing inside apps needs an AI model. This one is free and runs on your laptop, so "
                      "nothing you ask leaves it.")
        engine = QHBoxLayout()
        self.engine_note = label("", "soft")
        self.engine_button = button("Get Ollama", "", self._engine_pressed)
        engine_words = QVBoxLayout()
        engine_words.addWidget(label("Ollama, the program that runs the model"))
        engine_words.addWidget(self.engine_note)
        engine.addLayout(engine_words, 1)
        engine.addWidget(self.engine_button)
        self.body.addLayout(engine)
        self.rows = [Row(brain.title, f"{readable(brain.size)}. By {brain.maker}, {brain.licence} licence.", jobs["brain"])]
        self.body.addWidget(self.rows[0])

        self._section("Voice", "The microphone is open only while you hold Ctrl + Alt + Space or the talk button. Your "
                               "voice is turned into words on this laptop.")
        self.voice = QCheckBox("Let me talk instead of typing")
        self.voice.setChecked(settings.voice)
        self.body.addWidget(self.voice)
        notes = {"en": "", "ml": " Expect mistakes: check the words before you press Enter."}
        for code, speech in SPEECH.items():
            facts = f"{readable(speech.size)}. By {speech.maker}, {speech.licence} licence.{notes[code]}"
            row = Row(speech.title, facts, jobs[code])
            self.rows.append(row)
            self.body.addWidget(row)

        self._section("Claude instead of the free model", "Better at long tasks, but every step costs money on your own "
                      "Anthropic API key. Your task, the words in the window in front and sometimes a picture of it go "
                      "to Anthropic.")
        self.claude = QCheckBox("Use Claude for multi-step tasks")
        self.claude.setChecked(settings.brain == "claude")
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.key.setProperty("kind", "field")
        self.key.setPlaceholderText("Saved in Windows Credential Manager" if get_key() else "Anthropic API key")
        self.body.addWidget(self.claude)
        self.body.addWidget(self.key)

        self._section("Start and updates", "")
        self.start = QCheckBox("Start with Windows, quietly in the tray")
        self.start.setChecked(settings.start_with_windows)
        self.body.addWidget(self.start)
        self.updates = QCheckBox("Look for a newer version on GitHub once a day, and ask before installing it")
        self.updates.setChecked(settings.look_for_updates)
        self.body.addWidget(self.updates)

        self.problem = label("", "soft")
        self.problem.hide()
        self.body.addWidget(self.problem)
        self.body.addStretch(1)
        end = QHBoxLayout()
        end.addWidget(label(f"Version {VERSION}", "soft"), 1)
        end.addWidget(button("Check for updates", "quiet", check_updates))
        end.addWidget(button("Save", "main", self.save))
        self.body.addLayout(end)
        self.refresh()

    def _section(self, title: str, words: str) -> None:
        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        self.body.addSpacing(10)
        self.body.addWidget(line)
        self.body.addSpacing(6)
        self.body.addWidget(label(title, "head"))
        if words:
            self.body.addWidget(label(words, "soft"))

    def refresh(self) -> None:
        state = self._ollama_state()
        self.engine_note.setText({
            "running": "Installed and running. MIT licence.",
            "stopped": "Installed, but not running.",
            "missing": "Free, MIT licence. Its download page opens in your browser. Come back here after installing it.",
        }[state])
        self.engine_button.setText({"running": "Ready", "stopped": "Start it", "missing": "Get Ollama"}[state])
        self.engine_button.setEnabled(state != "running")
        for row in self.rows:
            row.refresh()
        if state != "running":
            self.rows[0].button.setEnabled(False)

    def _engine_pressed(self) -> None:
        if self._ollama_state() == "stopped":
            self._start_ollama()
        else:
            QDesktopServices.openUrl(QUrl(OLLAMA_PAGE))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            self.refresh()  # they may have just installed Ollama

    def save(self) -> None:
        typed = self.key.text().strip()
        problem = ""
        if self.claude.isChecked() and not typed and not self._get_key():
            problem = "Claude needs an API key first. Add it above, or switch Claude off."
        elif self.voice.isChecked() and not any(row.job.is_ready() for row in self.rows[1:]):
            problem = "Talking needs one of the two speech models. Download one, or switch it off."
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        if problem:
            return
        if typed:
            self._set_key(typed)
            self.key.clear()
        s = self.settings
        s.brain = "claude" if self.claude.isChecked() else "laptop"
        s.voice, s.start_with_windows, s.set_up = self.voice.isChecked(), self.start.isChecked(), True
        s.look_for_updates = self.updates.isChecked()
        ready = [code for code, row in zip(SPEECH, self.rows[1:], strict=True) if row.job.is_ready()]
        if s.voice and s.voice_language not in ready:
            s.voice_language = ready[0]
        s.save()
        self.saved.emit()
        self.hide()
