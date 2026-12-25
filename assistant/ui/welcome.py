"""The first start, in three short steps: get the hearing models, check the microphone, say one command."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from .. import APP_NAME
from ..models import SPEECH, readable
from ..settings import Shortcut
from . import look
from .bar import Meter, button, label
from .settings_window import Job

TRY = ["“ക്രോം തുറക്ക്” or “open Chrome”", "“വോളിയം നാല്പത്” or “volume forty”", "“ഇത് മിനിമൈസ് ചെയ്യ്”",
       "“ക്രോം തുറന്ന് cricket score സെർച്ച് ചെയ്യ്”", "“hello എന്ന് ടൈപ്പ് ചെയ്യ്”",
       "“ഗൂഗിളിൽ പൂച്ചയുടെ ഫോട്ടോ കോപ്പി ചെയ്ത് ഇവിടെ പേസ്റ്റ് ചെയ്യ്”"]


class Step(QFrame):
    """A number, what to do, and a place for the one button it has."""

    def __init__(self, number: int, title: str, words: str):
        super().__init__()
        self.number = number
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 10, 0, 10)
        row.setSpacing(14)
        self.badge = label(str(number), "badge")
        self.badge.setFixedSize(28, 28)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        self.middle = QVBoxLayout()
        self.middle.setSpacing(4)
        self.note = label(words, "soft")
        self.middle.addWidget(label(title, "head"))
        self.middle.addWidget(self.note)
        row.addLayout(self.middle, 1)
        self.side = QVBoxLayout()
        self.side.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        row.addLayout(self.side)
        self.done = False

    def finish(self, words: str) -> None:
        self.done = True
        self.badge.setText("✓")
        self.badge.setProperty("kind", "badge done")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.note.setText(words)


class Welcome(QWidget):
    ready = Signal()  # the hearing models are here
    done = Signal(bool)  # whether to start with Windows

    def __init__(self, job: Job, check_microphone: Callable[[], None]):
        super().__init__()
        self.job = job
        self.setObjectName("window")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(look.icon())
        self.setStyleSheet(look.SHEET)
        self.setFixedWidth(560)
        body = QVBoxLayout(self)
        body.setContentsMargins(30, 26, 30, 24)
        body.setSpacing(4)
        body.addWidget(label(f"Talk to your laptop with {APP_NAME}", "title"))
        body.addWidget(label("Say what to do, in Malayalam, English or both mixed. No AI, no account and no key are needed, and "
                             "your voice stays on this laptop.", "soft"))

        size = readable(sum(s.size for s in SPEECH.values()))
        self.ears = Step(1, "Get the two hearing models", f"One for Malayalam and one for English, {size} together. Only once.")
        self.bar = QProgressBar(textVisible=False)
        self.bar.hide()
        self.ears.middle.addWidget(self.bar)
        self.get = button("Download", "main", self._get)
        self.ears.side.addWidget(self.get)

        self.mic = Step(2, "Check the microphone", "Press the button and say anything.")
        self.meter = Meter()
        self.meter.hide()
        self.mic.middle.addWidget(self.meter)
        self.check = button("Check", "", check_microphone)
        self.mic.side.addWidget(self.check)

        self.first = Step(3, "Say your first command", f"Press {Shortcut.name} anywhere in Windows, then say one of these. "
                                                       "Stop talking, and it starts.")
        for words in TRY:
            self.first.middle.addWidget(label(words))
        for step in (self.ears, self.mic, self.first):
            line = QFrame(objectName="line")
            line.setFixedHeight(1)
            body.addSpacing(6)
            body.addWidget(line)
            body.addWidget(step)

        end = QHBoxLayout()
        self.start = QCheckBox("Start with Windows, quietly in the tray")
        end.addWidget(self.start, 1)
        self.close_ = button("Done", "main", lambda: self.done.emit(self.start.isChecked()))
        end.addWidget(self.close_)
        body.addSpacing(8)
        body.addLayout(end)
        self._busy = False
        self.refresh()
        self._fit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()  # now with the real fonts

    def _fit(self) -> None:
        """As tall as the words need, which a window doesn't work out by itself when they wrap."""
        for step in (self.ears, self.mic, self.first):
            step.layout().invalidate()
            step.setFixedHeight(step.layout().totalHeightForWidth(self.width() - 60))
        self.layout().invalidate()
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))

    # The next three are what a Job calls, the same as a row in Settings.

    def progress(self, done: int, total: int) -> None:  # both in thousands of bytes
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(1000 * done / max(1, total)))
        self.ears.note.setText(f"{readable(done * 1000)} of {readable(total * 1000)}. If the internet drops, it goes on from here.")

    def say(self, words: str) -> None:
        self.ears.note.setText(words)

    def finished(self, problem: str) -> None:
        self._busy = False
        self.bar.hide()
        self.refresh()
        if self.ears.done:
            self.ready.emit()
        else:
            self.ears.note.setText(problem or "Stopped. What has come so far is kept.")
            self.get.setText("Go on")
            self._fit()

    def refresh(self) -> None:
        if not self._busy and self.job.is_ready() and not self.ears.done:
            self.ears.finish("Here and ready.")
            self.get.hide()
        self.close_.setEnabled(self.ears.done)
        self._fit()

    def microphone(self, state: str) -> None:
        """"open" while it listens, then "heard", "quiet" or "closed"."""
        self.meter.setVisible(state == "open")
        self.check.setEnabled(state != "open")
        if state == "heard":
            self.mic.finish("I can hear you.")
            self.check.setText("Again")
        else:
            self.mic.note.setText({
                "open": "Say anything now.",
                "quiet": "I didn't hear anything. Is the right microphone chosen in Windows Settings, System, Sound?",
                "closed": "Windows didn't let me open it. In Windows Settings, open Privacy & security, Microphone, and switch on "
                          "“Let desktop apps access your microphone”."}[state])
        self._fit()

    def did_it(self, what: str) -> None:
        """A first command worked."""
        if not self.first.done:
            self.first.finish(f"That worked: {what}")
            self._fit()

    def _get(self) -> None:
        if self._busy:
            self.job.cancel()
            return
        self._busy = True
        self.get.setText("Stop")
        self.bar.setRange(0, 0)
        self.bar.show()
        self._fit()
        self.job.start(self)
