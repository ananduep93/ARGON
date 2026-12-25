"""One spoken turn: open the microphone, hear when the user stops, and turn the sound into a command or an answer."""

import logging
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .speech import Ending, Heard, Listener, Microphone

log = logging.getLogger(__name__)
HOLD = 0.45  # seconds after which the shortcut counts as held down: then letting go ends the sentence
EARLY = 0.3  # after this much quiet the words are worked out already, in case nothing more comes


class Turn(QObject):
    listening_ = Signal()  # the microphone is open now
    writing = Signal()  # it is closed again, and the words are being worked out
    heard = Signal(object)  # a Heard
    answered = Signal(str)  # "yes", "no", "1", "2" or "3"
    nothing = Signal()  # nobody said anything
    no_microphone = Signal()
    broken = Signal()

    def __init__(self, microphone: Microphone, listener: Listener, understand: Callable[[np.ndarray], Heard],
                 second_look: Callable[[np.ndarray, Heard], Heard], held: Callable[[], bool], escaped: Callable[[], bool]):
        super().__init__()
        self.microphone, self.listener, self.listening, self.asking = microphone, listener, False, False
        self._understand, self._second_look, self._held, self._escaped = understand, second_look, held, escaped
        self._ending, self._early = Ending(), None
        self._opened = self._spoken = 0.0
        self._pool = ThreadPoolExecutor(1)
        self._timer = QTimer(self, interval=30)
        self._timer.timeout.connect(self._tick)

    def start(self, asking: bool = False) -> None:
        """Listen for a command or, when asking, for an answer to our question first."""
        if self.listening:
            return
        self.asking = asking
        try:
            self.microphone.start()
        except Exception:  # sounddevice has its own errors for each kind of missing microphone
            log.exception("microphone")
            self.no_microphone.emit()
            return
        self.listening, self._early = True, None
        self._ending, self._opened = Ending(quiet=0.6 if asking else 0.8), time.monotonic()
        self._was_held = self._held()
        self._timer.start()
        self.listening_.emit()

    def finish(self) -> None:
        """The sentence is over. The sound becomes words on another thread."""
        if not self.listening:
            return
        spoke = self._ending.spoke >= 0.12
        self._spoken = time.monotonic() - self._ending.silent  # when the last word ended
        sound, early, asking = self._close(), self._early, self.asking
        if not spoke:
            self.nothing.emit()
            return
        self.writing.emit()
        self._pool.submit(self._work, sound, early, asking)

    def cancel(self) -> None:
        if self.listening:
            self._close()

    def since_last_word(self) -> float:
        return time.monotonic() - self._spoken

    def _close(self) -> np.ndarray:
        self._timer.stop()
        self.listening = False
        return self.microphone.stop()

    def _tick(self) -> None:
        if self._escaped():
            self.cancel()
            self.nothing.emit()
            return
        sound = self.microphone.so_far()
        state, held = self._ending.add(sound), self._held()
        if self._was_held and not held:
            self._was_held = False
            if time.monotonic() - self._opened > HOLD and self._ending.spoke >= 0.12:
                self.finish()
                return
        if self._was_held and time.monotonic() - self._opened > HOLD and state != "nothing":
            return  # while the keys are down, a pause to think doesn't end it
        if state in ("done", "nothing"):
            self.finish()
        elif not self._ending.silent:
            self._early = None  # they went on talking
        elif self._early is None and state == "speaking" and self._ending.silent >= EARLY and not self.asking:
            self._early = self._pool.submit(self._understand, sound)

    def _work(self, sound: np.ndarray, early: Future | None, asking: bool) -> None:
        try:
            if asking and (answer := self.listener.answer(sound)):
                self.answered.emit(answer)
                return
            heard = early.result() if early else self._understand(sound)
            self.heard.emit(heard if heard.sure else self._second_look(sound, heard))
        except Exception:
            log.exception("speech")
            self.broken.emit()
