"""The one box on the screen. It has six faces: listen, choose, work, question, answer, and a line to type in."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import look

WIDTH = 620
HINT = "Type what to do"


def label(text: str = "", kind: str = "") -> QLabel:
    made = QLabel(text)
    made.setProperty("kind", kind)
    made.setWordWrap(True)
    made.setTextFormat(Qt.TextFormat.PlainText)  # words from web pages must never become formatting or links
    return made


def button(text: str, kind: str = "", do: Callable | None = None) -> QPushButton:
    made = QPushButton(text)
    made.setProperty("kind", kind)
    made.setAutoDefault(False)
    if do:
        made.clicked.connect(lambda: do())
    return made


class Meter(QWidget):
    """Shows that the microphone hears something."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(120, 24)
        self._levels = [0.0] * 20

    def add(self, level: float) -> None:
        self._levels = [*self._levels[1:], level]
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(look.LEAF))
        for i, level in enumerate(self._levels):
            tall = 3 + level * 20
            p.drawRoundedRect(QRectF(i * 6, 12 - tall / 2, 3, tall), 1.5, 1.5)


class Bar(QWidget):
    asked = Signal(str)
    stop = Signal()
    go_on = Signal()
    replied = Signal(object)  # True, False, some words, or None
    settings = Signal()
    talk = Signal()
    typing = Signal()  # they would rather type this one

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # The user's own window keeps the cursor, so that "type hello" and "paste" go where they were.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(look.SHEET)
        self.setWindowIcon(look.icon())

        self.card = QFrame(objectName="card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(2, 2, 2, 2)
        outer.addWidget(self.card)
        body = QVBoxLayout(self.card)
        body.setContentsMargins(18, 12, 14, 12)
        body.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.badge = QLabel()
        self.badge.setFixedSize(26, 26)
        self.input = QLineEdit(placeholderText=HINT)
        self.input.returnPressed.connect(self._entered)
        self.input.setAccessibleName(HINT)
        self.line = label()
        self.line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.meter = Meter()
        self.mic = button("Speak", "quiet", self.talk.emit)
        self.pen = button("Type", "quiet", self.typing.emit)
        self.gear = button("Settings", "quiet", self.settings.emit)
        self.resume = button("Continue", "main", self.go_on.emit)
        self.halt = button("Stop", "", self.stop.emit)
        for part in (self.badge, self.input, self.line, self.meter, self.mic, self.pen, self.gear, self.resume, self.halt):
            top.addWidget(part, 1 if part in (self.input, self.line) else 0)
        body.addLayout(top)

        self.step = label("", "step")
        self.why = label("", "soft")
        self.cloud = label("", "cloud")  # shown whenever something goes to the internet
        self.answer = QLineEdit(placeholderText="Your answer")
        self.answer.setProperty("kind", "field")
        self.answer.returnPressed.connect(lambda: self._reply(self.answer.text().strip() or None))
        self.buttons = QWidget()
        QHBoxLayout(self.buttons).setContentsMargins(0, 4, 0, 0)
        self.rows = QWidget()  # choices one under the other, because names of apps can be long
        QVBoxLayout(self.rows).setContentsMargins(0, 4, 0, 0)
        self.rows.layout().setSpacing(6)
        for part in (self.step, self.why, self.answer, self.rows, self.buttons, self.cloud):
            body.addWidget(part)
        self.cloud.hide()
        self.face_listen()

    # --- the faces ---

    def face_listen(self) -> None:
        self.line.setText("Listening")
        self.why.setText("Say what to do, in Malayalam or English. I start when you stop talking.")
        self._set(look.LEAF, self.line, self.why, self.meter, self.pen, self.gear)
        self._place(low=False)

    def face_choose(self, question: str, choices: list[tuple[str, Callable]], heard: str = "", listening: bool = False) -> None:
        """For when it isn't sure: say or press what was meant."""
        self.line.setText(question)
        how = ["Say yes or no.", "Say one, two or no.", "Say one, two, three or no."][len(choices) - 1]
        self.why.setText(" ".join(filter(None, (heard and f"I heard “{heard}”.", how if listening else ""))))
        self._set(look.LEAF, self.line, self.pen, *((self.meter,) if listening else ()), *((self.why,) if self.why.text() else ()))
        no = ("No", "quiet", lambda: self.replied.emit("no"))
        if len(choices) == 1:
            self._add_buttons(no, (_shown(choices[0][0]), "main", choices[0][1]))
        else:
            for n, (name, do) in enumerate(choices, 1):
                self.rows.layout().addWidget(button(f"{n}   {_shown(name)}", "row", do))
            self.rows.show()
            self._add_buttons(no)
        self._place(low=False)

    def face_type(self, text: str = "") -> None:
        """Only for correcting what was misheard, or when the user can't talk."""
        self._set(look.LEAF, self.input, self.mic, self.gear)
        self.input.setText(text)
        self._place(low=False)
        self.show()
        self.activateWindow()
        self.input.setFocus()

    def face_work(self, text: str, can_stop: bool = True) -> None:
        self.line.setText(text)
        self._set(look.SIGNAL, self.line, *((self.halt,) if can_stop else ()))
        self._place(low=True)

    def face_paused(self) -> None:
        self.line.setText("Paused, because you moved the mouse.")
        self._set(look.SIGNAL, self.line, self.resume, self.halt)
        self._place(low=True)

    def face_confirm(self, step: str, reason: str) -> None:
        self.line.setText("Should I do this?")
        self.step.setText(step)
        self.why.setText(reason)
        self._set(look.SIGNAL, self.line, self.step, self.why)
        # Neither button has the focus, so a stray Enter or Space can't say yes.
        self._add_buttons(("No, stop here", "", lambda: self._reply(False)), ("Yes, do it", "main", lambda: self._reply(True)))
        self._place(low=True)
        self.card.setFocus()

    def face_question(self, question: str) -> None:
        self.line.setText("I need to know one thing")
        self.step.setText(question)
        self.answer.clear()
        self._set(look.LEAF, self.line, self.step, self.answer)
        self._add_buttons(("Stop the task", "", lambda: self._reply(None)),
                          ("Answer", "main", lambda: self._reply(self.answer.text().strip() or None)))
        self._place(low=True)
        self.activateWindow()
        self.answer.setFocus()

    def face_answer(self, message: str, choices: list[tuple[str, Callable]] = (), stay: bool = False, heard: str = "") -> None:
        self.line.setText(message)
        self.why.setText(f"“{heard}”")
        self._set(look.LEAF, self.line, *((self.why,) if heard else ()))
        self._add_buttons(*[(name, "", lambda do=do: (do(), self.hide())) for name, do in choices],
                          *([("Close", "quiet", self.hide)] if stay or choices else []))
        self._place(low=False)
        if not (stay or choices):
            QTimer.singleShot(max(2500, 60 * len(message)), lambda shown=message: self._leave(shown))

    # --- helpers ---

    def set_cloud(self, words: str) -> None:
        self.cloud.setText(words)
        self.cloud.setVisible(bool(words))
        self._place(low=self.halt.isVisible() or self.step.isVisible())

    def _leave(self, shown: str) -> None:
        if self.line.isVisible() and self.line.text() == shown and not self.halt.isVisible():
            self.hide()

    def _set(self, colour: str, *shown: QWidget) -> None:
        self.badge.setPixmap(look.mark(26 * 2, colour).scaled(26, 26, Qt.AspectRatioMode.KeepAspectRatio,
                                                              Qt.TransformationMode.SmoothTransformation))
        for box in (self.buttons, self.rows):
            while box.layout().count():
                if gone := box.layout().takeAt(0).widget():
                    gone.hide()
                    gone.setParent(None)
                    gone.deleteLater()
            box.hide()
        for part in (self.input, self.line, self.meter, self.mic, self.pen, self.gear, self.resume, self.halt, self.step,
                     self.why, self.answer):
            part.setVisible(part in shown)

    def _add_buttons(self, *buttons: tuple[str, str, Callable]) -> None:
        if not buttons:
            return
        self.buttons.layout().addStretch(1)
        for text, kind, do in buttons:
            self.buttons.layout().addWidget(button(text, kind, do))
        self.buttons.show()

    def _place(self, low: bool) -> None:
        """In the upper third to ask, low and out of the way while working."""
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.setFixedWidth(min(WIDTH, area.width() - 24))
        for part in (self.card, self.buttons, self.rows):
            part.ensurePolished()
            part.layout().invalidate()
        inside = self.card.layout()
        self.setFixedHeight(max(54, inside.totalHeightForWidth(self.width() - 4) + 6))
        x = area.center().x() - self.width() // 2
        self.move(QPoint(x, area.bottom() - self.height() - 24 if low else area.top() + area.height() // 4))

    def _entered(self) -> None:
        if text := self.input.text().strip():
            self.asked.emit(text)

    def _reply(self, value) -> None:
        self.replied.emit(value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and not self.halt.isVisible() and not self.step.isVisible():
            self.hide()
        else:
            super().keyPressEvent(event)


def _shown(command: str) -> str:
    return command[:1].upper() + command[1:]
