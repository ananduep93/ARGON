"""First-run setup and settings in one window. Nothing downloads until its own button is pressed."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, VERSION, times
from ..brains.cloud import PROVIDERS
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
        self._busy = self._failed = False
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
        here = f"{readable(done * 1000)} of {readable(total * 1000)}"
        self.note.setText(here if done < total else "Almost ready, putting it in place")

    def finished(self, problem: str) -> None:
        self._busy = False
        self.meter.hide()
        self.note.setText(problem or self.facts)
        self._failed = bool(problem)
        self.refresh()
        self.changed.emit()

    def refresh(self) -> None:
        if not self._busy:
            ready = self.job.is_ready()
            self.button.setText("Ready" if ready else "Try again" if self._failed else "Download")
            self.button.setEnabled(not ready)


class Mail(QObject):
    """Carries news from a download thread to the window."""

    progress = Signal(int, int)
    finished = Signal(str)


CLAUDE_PAGE = "https://console.anthropic.com/settings/keys"


class Service(QFrame):
    """One AI model on the internet: a choice, what it means, and the user's own key for it."""

    def __init__(self, code: str, title: str, facts: str, page: str, has_key: bool, check: Callable[[str, str, "Mail"], None]):
        super().__init__()
        self.code, self._check = code, check
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 6, 0, 6)
        box.setSpacing(4)
        self.choice = QRadioButton(title)
        self.note = label(facts, "soft")
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.key.setProperty("kind", "field")
        self.key.setPlaceholderText("Key saved in Windows Credential Manager" if has_key else "Paste your key here")
        self.key.setAccessibleName(f"Key for {title}")
        self.result = label("", "soft")
        self.result.hide()
        row = QHBoxLayout()
        row.addWidget(self.key, 1)
        row.addWidget(button("Get a key", "quiet", lambda: QDesktopServices.openUrl(QUrl(page))))
        self.try_it = button("Check key", "", self._pressed)
        row.addWidget(self.try_it)
        for part in (self.choice, self.note):
            box.addWidget(part)
        box.addLayout(row)
        box.addWidget(self.result)

    def _pressed(self) -> None:
        self.try_it.setEnabled(False)
        self.say("Checking")
        self._mail = Mail(self)
        self._mail.finished.connect(self._checked)
        self._check(self.code, self.key.text().strip(), self._mail)

    def _checked(self, words: str) -> None:
        self.try_it.setEnabled(True)
        self.say(words)

    def say(self, words: str) -> None:
        self.result.setText(words)
        self.result.setVisible(bool(words))


class SettingsWindow(QWidget):
    saved = Signal()

    def __init__(self, settings, jobs: dict[str, Job], ollama_state: Callable[[], str], start_ollama: Callable[[], None],
                 get_key: Callable[[str], str | None], set_key: Callable[[str, str | None], None],
                 check_updates: Callable[[], None] = lambda: None,
                 check_key: Callable[[str, str, Mail], None] = lambda code, key, mail: None):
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

        self._section("Multi-step tasks",
                      "Clicking and typing inside apps needs an AI model. These are free and run on your laptop, so "
                      "nothing you ask leaves it. One is enough. With both here, the first is used.")
        engine = QHBoxLayout()
        self.engine_note = label("", "soft")
        self.engine_button = button("Get Ollama", "", self._engine_pressed)
        engine_words = QVBoxLayout()
        engine_words.addWidget(label("Ollama, the program that runs the model"))
        engine_words.addWidget(self.engine_note)
        engine.addLayout(engine_words, 1)
        engine.addWidget(self.engine_button)
        self.body.addLayout(engine)
        self.brains = [Row(b.title, f"{b.note} {readable(b.size)}. By {b.maker}, {b.licence} licence.", jobs[name])
                       for name, b in BRAINS.items()]
        for row in self.brains:
            self.body.addWidget(row)

        self._section("Voice", "The microphone is open only while you hold Ctrl + Alt + Space or the talk button. These two "
                               "models turn your voice into words on this laptop.")
        self.voice = QCheckBox("Let me talk instead of typing")
        self.voice.setChecked(settings.voice)
        self.body.addWidget(self.voice)
        self.ears: dict[str, Row] = {}
        notes = {"en": "", "ml": " It knows your app names, and it asks when it isn't sure."}
        for code, speech in SPEECH.items():
            facts = f"{readable(speech.size)}. By {speech.maker}, {speech.licence} licence.{notes[code]}"
            row = Row(speech.title, facts, jobs[code])
            self.ears[code] = row
            self.body.addWidget(row)

        self._section("Which AI chooses the steps", "The one on your laptop is private. The others are on the internet and need "
                      "your own key. They get your request, the words in the window in front and sometimes a picture of it. "
                      "Windows with a password, bank or card box are never sent. When a free limit or the internet runs out, the "
                      "one on your laptop goes on.")
        self.on_laptop = QRadioButton("The one on this laptop")
        self.on_laptop.setChecked(True)
        self.body.addWidget(self.on_laptop)
        self.services: dict[str, Service] = {}
        for code, p in PROVIDERS.items():
            self._service(code, p.title, p.note, p.key_page, check_key)
        self._service("claude", "Claude", "Not free: every step costs money on your own Anthropic key.", CLAUDE_PAGE, check_key)
        self.cloud_voice = QCheckBox("Let Gemini listen too, when I talk")
        self.cloud_voice.setChecked(settings.cloud_voice)
        self.body.addWidget(self.cloud_voice)
        self.body.addWidget(label("For long sentences and Malayalam mixed with English. Known commands stay on the laptop. Other "
                                  "recordings go to Google, with the names of your apps, and need the Gemini key above.", "soft"))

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
        end.addWidget(button("Step times", "quiet", self._show_times))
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

    def _service(self, code: str, title: str, facts: str, page: str, check_key) -> None:
        made = Service(code, title, facts, page, bool(self._get_key(code)), check_key)
        self.services[code] = made
        self.body.addWidget(made)
        made.choice.setAutoExclusive(False)  # they sit in different boxes, so we keep them to one choice ourselves
        made.choice.setChecked(self.settings.brain == code)
        made.choice.toggled.connect(lambda on, c=code: self._chosen(c) if on else self._keep_one())
        if made.choice.isChecked():
            self.on_laptop.setChecked(False)
        if len(self.services) == 1:
            self.on_laptop.setAutoExclusive(False)
            self.on_laptop.toggled.connect(lambda on: self._chosen("laptop") if on else self._keep_one())

    def _chosen(self, code: str) -> None:
        self.on_laptop.setChecked(code == "laptop")
        for other, service in self.services.items():
            service.choice.setChecked(other == code)

    def _keep_one(self) -> None:
        if not self.on_laptop.isChecked() and not any(s.choice.isChecked() for s in self.services.values()):
            self.on_laptop.setChecked(True)

    @property
    def brain(self) -> str:
        return next((code for code, service in self.services.items() if service.choice.isChecked()), "laptop")

    def refresh(self) -> None:
        state = self._ollama_state()
        self.engine_note.setText({
            "running": "Installed and running. MIT licence.",
            "stopped": "Installed, but not running.",
            "missing": "Free, MIT licence. Its download page opens in your browser. Come back here after installing it.",
        }[state])
        self.engine_button.setText({"running": "Ready", "stopped": "Start it", "missing": "Get Ollama"}[state])
        self.engine_button.setEnabled(state != "running")
        for row in (*self.brains, *self.ears.values()):
            row.refresh()
        if state != "running":
            for row in self.brains:
                row.button.setEnabled(False)

    def _engine_pressed(self) -> None:
        if self._ollama_state() == "stopped":
            self._start_ollama()
        else:
            QDesktopServices.openUrl(QUrl(OLLAMA_PAGE))

    def _show_times(self) -> None:
        """What was slow in the last tasks. The file has kinds of steps and seconds, and none of the user's words."""
        if times.path().is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(times.path())))
        else:
            self.problem.setText("No tasks yet. After one, this shows how many seconds each step took.")
            self.problem.show()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            self.refresh()  # they may have just installed Ollama

    def save(self) -> None:
        problem = ""
        needed = [self.brain] if self.brain != "laptop" else []
        if self.voice.isChecked() and self.cloud_voice.isChecked() and "gemini" not in needed:
            needed.append("gemini")
        for code in needed:
            if not self.services[code].key.text().strip() and not self._get_key(code):
                problem = f"{self.services[code].choice.text()} needs your key first. Paste it above, or choose the one on your laptop."
        ready = [code for code, row in self.ears.items() if row.job.is_ready()]
        if not problem and self.voice.isChecked() and not ready and not self.cloud_voice.isChecked():
            problem = "Talking needs one of the two speech models. Download one, or switch it off."
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        if problem:
            return
        for code, service in self.services.items():
            if typed := service.key.text().strip():
                self._set_key(code, typed)
                service.key.clear()
                service.key.setPlaceholderText("Key saved in Windows Credential Manager")
        s = self.settings
        s.brain, s.cloud_voice = self.brain, self.cloud_voice.isChecked()
        s.voice, s.start_with_windows, s.set_up = self.voice.isChecked(), self.start.isChecked(), True
        s.look_for_updates = self.updates.isChecked()
        if s.voice and ready and not s.cloud_voice and s.voice_language not in ready:
            s.voice_language = ready[0]
        s.save()
        self.saved.emit()
        self.hide()
