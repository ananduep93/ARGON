"""Puts the parts together: tray icon, shortcut, voice, instant commands and the agent.

Two threads matter. Qt's own thread draws the windows. The worker thread does the
tasks, so the windows never freeze. They talk only through the signals in News.
"""

import ctypes
import logging
import queue
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, VERSION, models, updates
from .agent import Agent, Talk, spoken_note
from .brains import BrainError, ollama
from .brains.cloud import PROVIDERS, Careful, Gemini, Groq
from .instant import Instant
from .router import parse
from .settings import Settings, api_key, folder, set_api_key
from .speech import RATE, Heard, Listener, Microphone, prepare
from .stopper import Stopper
from .times import Times
from .ui.bar import Bar
from .ui.frame import Frame
from .ui.look import icon
from .ui.settings_window import Job, Mail, Row, SettingsWindow
from .win import apps, keys
from .win.laptop import WindowsHands, WindowsLaptop

log = logging.getLogger(APP_NAME)
WM_HOTKEY, SPACE = 0x0312, 0x20
CTRL_ALT_ONCE = 0x0002 | 0x0001 | 0x4000


class News(QObject):
    """Messages from the worker thread to the windows."""

    started = Signal()
    working = Signal(str)
    paused = Signal()
    confirm = Signal(str, str)
    question = Signal(str)
    finished = Signal(str, object, bool)  # message, choices, stay on screen
    heard = Signal(object)  # a Heard
    cloud = Signal(str)  # which service is in use now, or nothing
    update_found = Signal(object, bool)  # the release or None, and whether the user asked
    update_ready = Signal(object)
    update_progress = Signal(int)


class Shortcut(QAbstractNativeEventFilter):
    """Ctrl + Alt + Space, from anywhere in Windows."""

    def __init__(self, pressed):
        super().__init__()
        self._pressed = pressed
        self.works = bool(ctypes.windll.user32.RegisterHotKey(None, 1, CTRL_ALT_ONCE, SPACE))

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            if wintypes.MSG.from_address(int(message)).message == WM_HOTKEY:
                self._pressed()
                return True, 0
        return False, 0


class Assistant(QObject):
    def __init__(self, qt: QApplication, quiet_start: bool):
        super().__init__()
        self.qt, self.settings = qt, Settings.load()
        self.news, self.bar, self.frame = News(), Bar(), Frame()
        self.hands = WindowsHands()
        self.instant = Instant(self.hands, self.settings.sites)
        self.stopper = Stopper(lambda: keys.is_down("escape"), keys.mouse_at, lambda: keys.last_own_move, self.news.paused.emit)
        self.microphone, self.listener, self.listening = Microphone(), Listener(), False
        self.jobs: queue.Queue = queue.Queue()
        self.replies: queue.Queue = queue.Queue()
        self.busy, self.spoken = False, ""
        self.window: SettingsWindow | None = None

        self.bar.asked.connect(self.ask)
        self.bar.stop.connect(self.stopper.stop)
        self.bar.go_on.connect(self._go_on)
        self.bar.replied.connect(self.replies.put)
        self.bar.settings.connect(self.open_settings)
        self.bar.talk.connect(lambda down: self.start_listening() if down else self.stop_listening())
        self.bar.language.connect(self._set_language)
        self.bar.set_voice(self.settings.voice, self.settings.voice_language)
        n = self.news
        n.started.connect(self._show_working)
        n.working.connect(self.bar.face_work)
        n.paused.connect(self.bar.face_paused)
        n.confirm.connect(self.bar.face_confirm)
        n.question.connect(self.bar.face_question)
        n.finished.connect(self._finished)
        n.heard.connect(self._heard)
        n.cloud.connect(self.bar.set_cloud)
        n.update_found.connect(self._update_found)
        n.update_ready.connect(self._install_update)
        n.update_progress.connect(lambda percent: self.bar.face_work(f"Downloading the update, {percent}%", can_stop=False))
        self._offer = None
        self._clouds, self.times = {}, Times()

        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.setToolTip(f"{APP_NAME}: Ctrl + Alt + Space")
        menu = QMenu()
        for text, do in (("Ask", self.show_bar), ("Settings", self.open_settings),
                         ("Check for updates", lambda: self.check_updates(asked=True)), ("Quit", self.quit)):
            action = QAction(text, menu)
            action.triggered.connect(do)
            menu.addAction(action)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: self.show_bar() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.messageClicked.connect(self._show_offer)
        self.tray.show()

        self.shortcut = Shortcut(self._shortcut_pressed)
        qt.installNativeEventFilter(self.shortcut)
        if not self.shortcut.works:
            self.tray.showMessage(APP_NAME, "Another app already uses Ctrl + Alt + Space. Click this icon instead.")
        self._hold = QTimer(self, interval=40)
        self._hold.timeout.connect(self._while_held)
        self._held_for = 0

        threading.Thread(target=self.hands.load_apps, daemon=True).start()
        threading.Thread(target=self._work, daemon=True).start()
        self._daily = QTimer(self, interval=24 * 60 * 60 * 1000)
        self._daily.timeout.connect(self.check_updates)
        if getattr(sys, "frozen", False):  # only an installed copy can update itself
            updates.clean_up()
            self._daily.start()
            QTimer.singleShot(20_000, self, self.check_updates)
        if not self.settings.set_up:
            self.open_settings()
        elif not quiet_start:
            self.show_bar()

    # --- asking ---

    def show_bar(self) -> None:
        if not self.busy:
            self.bar.face_ask()
            self.bar.show()
            self._hide_from_pictures(self.bar)
            self.bar.raise_()
            self.bar.activateWindow()
            self.bar.input.setFocus()

    def ask(self, text: str) -> None:
        if not self.busy:
            self.busy = True
            self.bar.hide()
            self.jobs.put(text)

    def _finished(self, message: str, choices, stay: bool) -> None:
        self.busy = False
        self.frame.hide()
        self.bar.face_answer(message, choices, stay)
        self.bar.show()

    def _go_on(self) -> None:
        self.stopper.go_on()
        self.bar.face_work("Going on")

    # --- voice ---

    def _shortcut_pressed(self) -> None:
        self.show_bar()
        if self.settings.voice and not self.busy:
            self._held_for = 0
            self._hold.start()

    def _while_held(self) -> None:
        """A tap opens the box. Holding the shortcut talks until it is let go."""
        down = bool(ctypes.windll.user32.GetAsyncKeyState(SPACE) & 0x8000)
        self._held_for += 1
        if self.listening:
            self.bar.meter.add(self.microphone.level())
        if down and self._held_for == 8:
            self.start_listening()
        if not down and (self._held_for > 8 or not self.listening):
            self._hold.stop()
            self.stop_listening()

    def start_listening(self) -> None:
        if self.listening or self.busy or not self.settings.voice:
            return
        if not models.SPEECH[self.settings.voice_language].ready and not self._cloud_voice():
            self.bar.face_answer("That speech model isn't on this laptop yet. Open Settings to download it.", stay=True)
            return
        try:
            self.microphone.start()
        except Exception:  # sounddevice has its own errors for each kind of missing microphone
            log.exception("microphone")
            self.bar.face_answer("I can't open the microphone. Check it in Windows Settings, Privacy, Microphone.", stay=True)
            return
        self.listening = True
        self.bar.face_listen()

    def stop_listening(self) -> None:
        if not self.listening:
            return
        self.listening = False
        sound = self.microphone.stop()
        self.bar.face_work("Writing down what you said", can_stop=False)
        language = self.settings.voice_language

        def work():
            try:
                self.news.heard.emit(self._understand(sound, language))
            except Exception:
                log.exception("speech")
                self.news.finished.emit("Something went wrong while listening. Typing still works.", [], True)
        threading.Thread(target=work, daemon=True).start()

    def _cloud_voice(self) -> bool:
        return self.settings.cloud_voice and bool(api_key("gemini"))

    def _understand(self, sound, language: str) -> Heard:
        """Known commands first: quick, and nothing leaves the laptop. For the rest a model with better ears listens again:
        Gemini if the user switched that on, otherwise the one on the laptop, if it can."""
        book, here = self.instant.sentences(language), Heard("")
        if models.SPEECH[language].ready:
            here = self.listener.hear(sound, language, book)
            if here.sure and self._is_instant(here.text):
                return here
        ready = prepare(sound)
        if ready is None:
            return here
        if not self._cloud_voice():
            return self._listen_again(ready, here) if language == "ml" else here
        self.news.cloud.emit("Your recording is going to Google Gemini")
        try:
            names = [*self.instant.my_sites, *self.hands.apps]
            said = self._cloud_brain("gemini", api_key("gemini"))[0].listen(ready, RATE, names)
            return Heard(said["request"], said["heard"], said["sure"], [] if said["sure"] else here.choices)
        except BrainError as error:
            if language == "ml":
                here = self._listen_again(ready, here)
            here.note = f"{error} These are the laptop's own words."
            here.sure = False
            return here
        finally:
            self.news.cloud.emit("")

    def _listen_again(self, sound, here: Heard) -> Heard:
        """The laptop's own AI model writes long mixed sentences down better than the small speech model does."""
        brain = ollama.best(list(models.BRAINS))
        if not models.BRAINS[brain.model].hears or not brain.has_model():
            return here
        said = brain.listen(sound, RATE, [*self.instant.my_sites, "YouTube", *sorted(self.hands.apps)])
        if not said or not said["heard"]:
            return here
        return Heard(said["request"], said["heard"], choices=here.choices, ask=True)

    def _heard(self, heard: Heard) -> None:
        if heard.text and self._is_instant(heard.text) and not heard.ask and (heard.sure or not heard.choices):
            self.ask(heard.text)
            return
        # A misheard task could do the wrong thing, so the user sees the words and presses Enter.
        if heard.text:
            note = "Did you mean one of these? Or correct the words and press Enter." if heard.choices else \
                "This is what I heard. Press Enter to do it, or correct it first."
            self.spoken = heard.text
            self.bar.face_ask(heard.text, " ".join(filter(None, (heard.note, note))), heard.choices)
        else:
            self.bar.face_ask()
            self.bar.input.setPlaceholderText("I didn't catch that. Try again, or type.")
        self.bar.show()
        self.bar.activateWindow()
        self.bar.input.setFocus()

    def _is_instant(self, text: str) -> bool:
        commands = parse(text)
        return bool(commands) and all(c.kind != "open" or self.instant.target(c.value) for c in commands)

    def _set_language(self, language: str) -> None:
        self.settings.voice_language = language
        self.settings.save()

    # --- the worker thread ---

    def _work(self) -> None:
        sys.coinit_flags = 0  # UI Automation wants its own kind of thread; comtypes reads this when it loads
        while (text := self.jobs.get()) is not None:
            try:
                message, choices, stay = self._handle(text)
            except BrainError as error:
                message, choices, stay = str(error), [], True
            except Exception:
                log.exception("task")
                message, choices, stay = f"Something went wrong. The details are in {folder() / 'errors.log'}", [], True
            self.stopper.end()
            self.news.finished.emit(message, choices, stay)

    def _handle(self, text: str) -> tuple[str, list, bool]:
        if commands := parse(text):
            if outcome := self.instant.run(commands):
                return outcome.message, outcome.choices, False
        brain = self._brain()
        self.news.working.emit("Thinking")
        self.news.started.emit()
        laptop = self._laptop()
        self.stopper.begin()
        talk = Talk(confirm=self._confirm, ask=self._question, show=self.news.working.emit, checkpoint=self.stopper.checkpoint)
        self.times = Times()
        try:
            result = Agent(brain, laptop, talk, clock=self.times.add).run(text, self._spoken_note(text))
        finally:
            self.news.cloud.emit("")
            self.times.save()
        return result.message, [], True

    def _spoken_note(self, text: str) -> str:
        return spoken_note(text, [*self.instant.my_sites, "YouTube", *sorted(self.hands.apps)]) if text == self.spoken else ""

    def _show_working(self) -> None:
        self.frame.appear()
        self.bar.show()
        self._hide_from_pictures(self.frame)
        self._hide_from_pictures(self.bar)

    def _brain(self):
        code = self.settings.brain
        if code == "laptop":
            here = ollama.best(list(models.BRAINS))
            if not here.is_running():
                raise BrainError("That needs the AI model, and Ollama isn't running. Open Settings to set it up.")
            if not here.has_model():
                raise BrainError("That needs the AI model, and it isn't on this laptop yet. Open Settings and press Download.")
            return here
        if not (key := api_key(code)):
            raise BrainError("The AI you chose needs your key. Add it in Settings, or choose the one on your laptop.")
        brain, who = self._cloud_brain(code, key)
        self.news.cloud.emit(f"Working with {brain.name}. What's in the window goes to {who}.")

        def tell(line: str) -> None:
            self.news.cloud.emit("")
            self.news.working.emit(line)
        return Careful(brain, lambda: ollama.best(list(models.BRAINS)), tell)

    def _cloud_brain(self, code: str, key: str):
        """Kept between tasks: it remembers which model works with this key, and which one has to rest."""
        if self._clouds.get(code, ("", None))[0] != key:
            if code == "claude":
                from .brains.claude import Claude
                made = Claude(key)
            else:
                made = {"groq": Groq, "gemini": Gemini}[code](key, pause=self._pause)
            self._clouds[code] = key, made
        return self._clouds[code][1], PROVIDERS[code].company if code in PROVIDERS else "Anthropic"

    def _pause(self, seconds: float) -> None:
        """Wait for the free limit's next minute. Esc still stops the task."""
        if seconds > 1:
            self.news.working.emit(f"Waiting {seconds:.0f} seconds for the free limit")
        self.times.add("waiting for the free limit", seconds)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.busy:
                self.stopper.checkpoint()
            time.sleep(0.1)

    def _laptop(self) -> WindowsLaptop:
        if not hasattr(self, "_real_laptop"):
            self._real_laptop = WindowsLaptop(self.hands, self.instant)
        return self._real_laptop

    def _confirm(self, step: str, reason: str) -> bool:
        return self._wait_for_reply(lambda: self.news.confirm.emit(step, reason)) is True

    def _question(self, question: str) -> str | None:
        answer = self._wait_for_reply(lambda: self.news.question.emit(question))
        return answer if isinstance(answer, str) else None

    def _wait_for_reply(self, show):
        while not self.replies.empty():
            self.replies.get_nowait()
        self.stopper.question(True)
        show()
        try:
            while not self.stopper.stopped:
                try:
                    return self.replies.get(timeout=0.1)
                except queue.Empty:
                    continue
            return None
        finally:
            self.stopper.question(False)
            self.news.working.emit("Going on")

    # --- settings ---

    def open_settings(self) -> None:
        if self.window is None:
            brains = {name: ollama.Ollama(name) for name in models.BRAINS}
            jobs = {name: self._job(brain.has_model, brain.download) for name, brain in brains.items()}
            for code, speech in models.SPEECH.items():
                jobs[code] = self._job(lambda s=speech: s.ready, lambda p, c, s=speech: models.download(s, p, c))
            self.window = SettingsWindow(
                self.settings, jobs,
                lambda: "running" if ollama.Ollama("").is_running() else "stopped" if ollama.installed_program() else "missing",
                ollama.start, api_key, set_api_key, lambda: self.check_updates(asked=True), self._check_key)
            self.window.saved.connect(self._settings_saved)
        self.bar.hide()
        self.window.refresh()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _check_key(self, code: str, typed: str, mail: Mail) -> None:
        """Ask the service whether it takes this key. Nothing about the user's work is sent."""
        def work():
            try:
                key = typed or api_key(code)
                words = self._cloud_brain(code, key)[0].check() if key else "Paste your key first."
            except BrainError as error:
                words = str(error)
            except Exception:
                log.exception("key")
                words = "I couldn't check it just now."
            mail.finished.emit(words)
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _job(is_ready, fetch) -> Job:
        cancel = threading.Event()

        def start(row: Row) -> None:
            cancel.clear()
            mail = Mail(row)
            mail.progress.connect(row.progress)
            mail.finished.connect(row.finished)

            def work():
                problem = ""
                try:
                    # In thousands of bytes, because a Qt int stops at 2 GB.
                    fetch(lambda done, total: mail.progress.emit(done // 1000, total // 1000), cancel.is_set)
                except (BrainError, models.DownloadError) as error:
                    problem = str(error)
                except Exception:
                    log.exception("download")
                    problem = "The download didn't work. Press Download to try again."
                mail.finished.emit(problem)
            threading.Thread(target=work, daemon=True).start()
        return Job(is_ready, start, cancel.set)

    def _settings_saved(self) -> None:
        self.bar.set_voice(self.settings.voice, self.settings.voice_language)
        if getattr(sys, "frozen", False):
            apps.set_start_with_windows(self.settings.start_with_windows, APP_NAME, f'"{sys.executable}" --tray')
        self.show_bar()

    # --- updates ---

    def check_updates(self, asked: bool = False) -> None:
        if not asked and not self.settings.look_for_updates:
            return

        def work():
            try:
                self.news.update_found.emit(updates.newest(), asked)
            except updates.UpdateError as error:
                if asked:
                    self.news.finished.emit(str(error), [], True)
        threading.Thread(target=work, daemon=True).start()

    def _update_found(self, release, asked: bool) -> None:
        if release is None:
            if asked and not self.busy:
                self._finished(f"You have the newest version, {VERSION}.", [], False)
            return
        self._offer = release
        if asked:
            self._show_offer()
        else:  # a quiet note, because they may be in the middle of something
            self.tray.showMessage(APP_NAME, f"Version {release.version} is ready. Click here to see it.", icon())

    def _show_offer(self) -> None:
        if self._offer is None or self.busy:
            return
        release = self._offer
        text = f"Version {release.version} is out, and you have {VERSION}. Your settings and AI models stay as they are."
        self.bar.face_answer(text, [(f"Update now ({models.readable(release.size)})", self._download_update)])
        self.bar.show()

    def _download_update(self) -> None:
        if self.busy or self._offer is None:
            return
        self.busy, release = True, self._offer
        QTimer.singleShot(0, self, self.bar.show)  # the button that was pressed hides the box first
        self.bar.face_work("Downloading the update", can_stop=False)

        def work():
            last = -1

            def progress(done, total):
                nonlocal last
                if (percent := 100 * done // total) != last:
                    last = percent
                    self.news.update_progress.emit(percent)
            try:
                self.news.update_ready.emit(updates.fetch(release, progress))
            except updates.UpdateError as error:
                self.news.finished.emit(str(error), [], True)
        threading.Thread(target=work, daemon=True).start()

    def _install_update(self, installer) -> None:
        self.bar.face_work("Updating. I'll be back in a moment.", can_stop=False)
        try:
            updates.install(installer)
        except OSError:
            log.exception("update")
            self._finished("Windows didn't let the update start. Nothing changed.", [], True)
            return
        self.quit()  # the installer is waiting for this copy to close

    # --- small things ---

    @staticmethod
    def _hide_from_pictures(window) -> None:
        """Our own box and frame must not end up in screenshots or in front of the model."""
        ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(int(window.winId())), 0x11)

    def quit(self) -> None:
        self.stopper.stop()
        self.tray.hide()
        self.qt.quit()


def only_copy() -> bool:
    """Hold a name in Windows that only one copy can have. Windows frees it even after a crash.

    The installer waits for the same name to become free, so an update never leaves two copies.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    only_copy.handle = kernel32.CreateMutexW(None, False, f"{APP_NAME}-running")
    return ctypes.get_last_error() != 183  # 183: the name is taken


def main() -> int:
    if "--self-check" in sys.argv:
        return self_check()
    if "--update-now" in sys.argv:
        return update_now()
    logging.basicConfig(filename=folder() / "errors.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(name)s %(message)s")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
    qt = QApplication(sys.argv)
    qt.setApplicationName(APP_NAME)
    qt.setQuitOnLastWindowClosed(False)
    if not only_copy():
        if "--tray" not in sys.argv:
            QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already running. Press Ctrl + Alt + Space.")
        return 0
    qt.assistant = Assistant(qt, quiet_start="--tray" in sys.argv)
    return qt.exec()


def update_now() -> int:
    """Look for an update and install it without a window. The tests use this on the built app."""
    release = updates.newest()
    text = f"{APP_NAME} {VERSION}: " + (f"updating to {release.version}" if release else "nothing newer")
    (folder() / "update.txt").write_text(text, "utf-8")
    if release:
        updates.install(updates.fetch(release))
    return 0


def self_check() -> int:
    """Used after building: proves that the packaged app has every part it needs."""
    import keyring
    import onnx_asr
    import onnxruntime
    import sounddevice
    from PIL import ImageGrab  # noqa: F401

    from .win.uia import Reader
    qt = QApplication(sys.argv)
    Bar().face_confirm("Test", "Test")
    Reader()
    lines = [f"{APP_NAME} {VERSION}", f"onnxruntime {onnxruntime.__version__}", f"onnx-asr {onnx_asr.__name__}",
             f"keyring {type(keyring.get_keyring()).__name__}", f"audio devices {len(sounddevice.query_devices())}",
             f"apps in the Start menu {len(apps.installed())}", f"screens {len(qt.screens())}"]
    (folder() / "self-check.txt").write_text("\n".join(lines), "utf-8")
    return 0
