"""Puts the parts together: tray icon, shortcut, voice, instant commands and the agent.

Two threads matter. Qt's own thread draws the windows. The worker thread does the
tasks, so the windows never freeze. They talk only through the signals in News.
"""

import ctypes
import logging
import queue
import re
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, VERSION, models, updates
from .agent import Agent, Stopped, Talk, spoken_note
from .brains import BrainError, ollama
from .brains.cloud import PROVIDERS, Careful, Gemini, Groq
from .hearing import alike
from .instant import Instant, Outcome
from .router import Command, parse
from .settings import Settings, Shortcut, api_key, folder, set_api_key
from .speech import RATE, Ending, Heard, Listener, Microphone, prepare
from .stopper import Stopper
from .talking import Turn
from .times import Times
from .ui.bar import Bar
from .ui.frame import Frame
from .ui.look import icon
from .ui.settings_window import Job, Mail, Row, SettingsWindow
from .ui.welcome import Welcome
from .win import apps, keys
from .win.laptop import WindowsHands, WindowsLaptop
from .words import key

log = logging.getLogger(APP_NAME)
WM_HOTKEY = 0x0312
CTRL_ALT_ONCE = 0x0002 | 0x0001 | 0x4000
UNKNOWN = "I don't know that one yet. Try “open Chrome”, “volume 40”, “minimise”, “search cricket score” or “type hello”."

NEAR = "I don't know that one yet. Did you mean one of these?"


class News(QObject):
    """Messages from the worker thread to the windows."""

    started = Signal()
    working = Signal(str)
    paused = Signal()
    confirm = Signal(str, str)
    question = Signal(str)
    finished = Signal(str, object, bool)  # message, choices, stay on screen
    waiting = Signal(str)  # the download waits for the internet
    cloud = Signal(str)  # which service is in use now, or nothing
    update_found = Signal(object, bool)  # the release or None, and whether the user asked
    update_ready = Signal(object)
    update_progress = Signal(int)


class ShortcutFilter(QAbstractNativeEventFilter):
    """Hears the shortcut from anywhere in Windows."""

    def __init__(self, pressed):
        super().__init__()
        self._pressed = pressed
        self.works = False
        for name, code in Shortcut.choices:
            if ctypes.windll.user32.RegisterHotKey(None, 1, CTRL_ALT_ONCE, code):
                Shortcut.name, Shortcut.code, self.works = name, code, True
                break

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
        self.instant = Instant(self.hands, self.settings.sites, self.news.working.emit)
        self.stopper = Stopper(lambda: keys.is_down("escape"), keys.mouse_at, lambda: keys.last_own_move, self.news.paused.emit)
        self.listener = Listener()
        self.turn = Turn(Microphone(), self.listener, self._understand, self._second_look,
                         lambda: bool(ctypes.windll.user32.GetAsyncKeyState(Shortcut.code) & 0x8000), lambda: keys.is_down("escape"))
        self.jobs: queue.Queue = queue.Queue()
        self.replies: queue.Queue = queue.Queue()
        self.busy, self.spoken, self.said = False, "", ""  # said: what was heard for the command that runs now
        self.offered: list = []  # what the user can answer yes, one, two or three to
        self.last_heard: list[str] = []  # for looking up what went wrong. Only in memory
        self.window: SettingsWindow | None = None
        self.welcome: Welcome | None = None

        self.bar.asked.connect(self.ask)
        self.bar.stop.connect(self.stopper.stop)
        self.bar.go_on.connect(self._go_on)
        self.bar.replied.connect(self._replied)
        self.bar.settings.connect(self.open_settings)
        self.bar.talk.connect(self.listen)
        self.bar.typing.connect(self._type_instead)
        t = self.turn
        t.listening_.connect(self._show_listening)
        t.writing.connect(lambda: self.bar.face_work("One moment", can_stop=False))
        t.heard.connect(self._heard)
        t.answered.connect(self._answered)
        t.nothing.connect(self._heard_nothing)
        t.no_microphone.connect(self._no_microphone)
        t.broken.connect(lambda: self._finished("Something went wrong while listening. Say it once more.", [], True))
        n = self.news
        n.started.connect(self._show_working)
        n.working.connect(self.bar.face_work)
        n.paused.connect(self.bar.face_paused)
        n.confirm.connect(self.bar.face_confirm)
        n.question.connect(self.bar.face_question)
        n.finished.connect(self._finished)
        n.cloud.connect(self.bar.set_cloud)
        n.update_found.connect(self._update_found)
        n.update_ready.connect(self._install_update)
        n.update_progress.connect(lambda percent: self.bar.face_work(f"Downloading the update, {percent}%", can_stop=False))
        self._newer = None
        self._clouds, self.times = {}, Times()

        self.tray = QSystemTrayIcon(icon(), self)
        menu = QMenu()
        for text, do in (("Speak", self.listen), ("Type", self._type_instead), ("Settings", self.open_settings),
                         ("Check for updates", lambda: self.check_updates(asked=True)), ("Quit", self.quit)):
            action = QAction(text, menu)
            action.triggered.connect(do)
            menu.addAction(action)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: self.listen() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.messageClicked.connect(self._show_offer)
        self.tray.show()

        self.shortcut = ShortcutFilter(self._shortcut_pressed)
        qt.installNativeEventFilter(self.shortcut)
        if not self.shortcut.works:
            self.tray.showMessage(APP_NAME, "Other apps already use my shortcuts. Click this icon instead, and speak.")
        self.tray.setToolTip(f"{APP_NAME}: {Shortcut.name}")
        self._meter = QTimer(self, interval=40)
        self._meter.timeout.connect(self._move_meter)

        threading.Thread(target=self._get_ready, daemon=True).start()
        threading.Thread(target=self._work, daemon=True).start()
        self._daily = QTimer(self, interval=24 * 60 * 60 * 1000)
        self._daily.timeout.connect(self.check_updates)
        if getattr(sys, "frozen", False):  # only an installed copy can update itself
            updates.clean_up()
            self._daily.start()
            QTimer.singleShot(20_000, self, self.check_updates)
        if not self.settings.welcomed:
            self.open_welcome()
        elif not quiet_start:
            self.bar.face_answer(f"Ready. Press {Shortcut.name} and say what to do.")
            self._show_bar()

    def _get_ready(self) -> None:
        """The app list and the hearing models, so that the first command doesn't wait for them."""
        try:
            self.hands.load_apps()
            self.listener.warm_up(self.instant.known())
        except Exception:
            log.exception("getting ready")

    # --- asking ---

    def _show_bar(self) -> None:
        self.bar.show()
        self._hide_from_pictures(self.bar)
        self.bar.raise_()

    def ask(self, text: str, commands: list[Command] | None = None, heard: str = "") -> None:
        if not self.busy:
            self.turn.cancel()
            self.busy, self.said, self.offered = True, heard, []
            if self.bar.isActiveWindow():
                self.bar.hide()  # so that the user's own window has the cursor again
            self.jobs.put((text, commands))

    def _type_instead(self) -> None:
        if not self.busy:
            self.turn.cancel()
            self.offered = []
            self.bar.face_type(self.spoken)
            self._hide_from_pictures(self.bar)

    def _finished(self, message: str, choices, stay: bool) -> None:
        self.busy = False
        self.frame.hide()
        if choices:
            self._offer([(name, lambda do=do: self._do_later(do)) for name, do in choices], message)
            return
        if self.welcome and self.welcome.isVisible() and self.said and not stay:
            self.welcome.did_it(message)
        self.bar.face_answer(message, (), stay, self.said)
        self._show_bar()

    def _do_later(self, do) -> None:
        """A button's work belongs on the worker thread, like every other command."""
        if not self.busy:
            self.turn.cancel()
            self.busy, self.offered = True, []
            self.jobs.put((do, None))

    def _offer(self, choices: list, question: str, heard: str = "") -> None:
        """Ask, and listen for the answer. The buttons do the same."""
        self.offered = choices[:3]
        self._question = question, heard
        self.bar.face_choose(question, choices[:3], heard)
        self._show_bar()
        if self._can_listen():
            self.turn.start(asking=True)

    def _answered(self, answer: str) -> None:
        choices, self.offered = self.offered, []
        if answer == "no" or not choices:
            self.bar.hide()
        elif answer == "yes" and len(choices) > 1:
            self._offer(choices, "Which one?")
        elif (number := 1 if answer == "yes" else int(answer)) <= len(choices):
            choices[number - 1][1]()
        else:
            self._offer(choices, "Which one?")

    def _replied(self, value) -> None:
        if value == "no" and not self.busy:  # the No button of our own question
            self.turn.cancel()
            self._answered("no")
        else:
            self.replies.put(value)

    def _go_on(self) -> None:
        self.stopper.go_on()
        self.bar.face_work("Going on")

    # --- voice ---

    def _shortcut_pressed(self) -> None:
        if self.turn.listening and not self.turn.asking:
            self.turn.finish()  # a second press ends the sentence at once
        else:
            self.listen()

    def _can_listen(self) -> bool:
        return self.settings.voice and any(model.ready for model in models.SPEECH.values())

    def listen(self) -> None:
        if self.busy:
            return
        if not self.settings.voice:
            self._type_instead()
        elif not self._can_listen():
            self.open_welcome()
        else:
            self.turn.cancel()
            self.offered, self.spoken = [], ""
            self.turn.start()

    def _show_listening(self) -> None:
        if self.welcome and self.welcome.meter.isVisible():
            return
        if self.turn.asking:
            self.bar.face_choose(self._question[0], self.offered, self._question[1], listening=True)
        else:
            self.bar.face_listen()
        self._show_bar()
        self._meter.start()

    def _move_meter(self) -> None:
        if self.turn.listening:
            self.bar.meter.add(self.turn.microphone.level())
        else:
            self._meter.stop()

    def _heard_nothing(self) -> None:
        if self.turn.asking and self.offered:  # the question stays, for the mouse
            self.bar.face_choose(*self._question[:1], self.offered, self._question[1])
        else:
            self.bar.hide()

    def _no_microphone(self) -> None:
        if not (self.turn.asking and self.offered):  # otherwise the question stays, for the mouse
            self.bar.face_answer("Windows didn't let me open the microphone. Look in Windows Settings, Privacy & security, "
                                 "Microphone.", stay=True)
            self._show_bar()

    def _cloud_voice(self) -> bool:
        return self.settings.cloud_voice and bool(api_key("gemini"))

    def _understand(self, sound) -> Heard:
        """On this laptop, in well under a second. Nothing leaves it."""
        return self.listener.hear(sound, self.instant.known(), self.instant.can_do)

    def _second_look(self, sound, here: Heard) -> Heard:
        """No command was clear. A model with better ears listens again: Gemini if the user switched that on, otherwise
        the AI on the laptop, if there is one."""
        ready = prepare(sound)
        if ready is None or here.choices:
            return here  # asking "one or two?" is quicker
        here.ai = self._has_ai()
        if not self._cloud_voice():
            return self._listen_again(ready, here)
        self.news.cloud.emit("Your recording is going to Google Gemini")
        try:
            names = [*self.instant.my_sites, *self.hands.apps]
            said = self._cloud_brain("gemini", api_key("gemini"))[0].listen(ready, RATE, names)
            return Heard(said["request"], said["heard"], said["sure"], ai=here.ai)
        except BrainError as error:
            here = self._listen_again(ready, here)
            here.note = str(error)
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
        return Heard(said["request"], said["heard"], ai=here.ai)

    def _has_ai(self) -> bool:
        if self.settings.brain != "laptop":
            return bool(api_key(self.settings.brain))
        brain = ollama.best(list(models.BRAINS))
        return brain.is_running() and brain.has_model()

    def _heard(self, heard: Heard) -> None:
        raw = heard.raw or heard.text
        self.last_heard = [*self.last_heard[-19:], f"{raw}  →  {heard.text if heard.sure else ' / '.join(heard.choices) or '?'}"]
        self.spoken = heard.text
        commands = heard.commands or parse(heard.text)
        if not raw:
            self._finished(f"I didn't catch that. Press {Shortcut.name} and say it again.", [], False)
        elif heard.sure and self.instant.can_do(commands):
            self.ask(heard.text, commands, raw)
        elif (before := self.settings.learned.get(key(raw))) and self.instant.can_do(parse(before)):
            self.ask(before, heard=raw)  # they answered this one already
        elif heard.choices:
            self._offer([(c, lambda c=c: self._picked(c, raw)) for c in heard.choices], "Did you mean this?", raw)
        elif self.instant.can_do(commands):
            self._offer([(heard.text, lambda: self.ask(heard.text, commands, raw))], "Should I do this?", raw)
        elif heard.ai:
            self._offer([("Let the AI try", lambda: self.ask(heard.text, heard=raw))],
                        "I have no command for that. Should the AI try?", raw)
        else:
            self._unknown(heard.text, raw)

    def _picked(self, command: str, raw: str) -> None:
        """Do it, and remember, so that the same sound needs no question next time."""
        if key(raw):
            self.settings.learned = dict([*self.settings.learned.items(), (key(raw), command)][-300:])
            self.settings.save()
        self.ask(command, heard=raw)

    def _unknown(self, text: str, heard: str) -> None:
        """No command fits. Offer the nearest ones, and the two things that can be done with any words."""
        near = alike(text, self.instant.known().english, at_least=0.6)[:1]
        typed = re.sub(r"(?i)^(?:tag|tied?|tired|tight|pat|pet|pipe|trait|then|tie it|tape|dive)[,.]? (?=\S+ \S)", "", text)  # "type"
        self._offer([*((c, lambda c=c: self._picked(c, heard)) for c in near),
                     (f"Search Google for “{text}”", lambda: self.ask(text, [Command("search", text, "google")], heard)),
                     (f"Type “{typed}”", lambda: self.ask(typed, [Command("type", typed)], heard))], NEAR, heard)

    # --- the worker thread ---

    def _work(self) -> None:
        sys.coinit_flags = 0  # UI Automation wants its own kind of thread; comtypes reads this when it loads
        while (job := self.jobs.get()) is not None:
            try:
                message, choices, stay = self._handle(*job)
            except BrainError as error:
                message, choices, stay = str(error), [], True
            except Stopped:
                message, choices, stay = "Stopped.", [], False
            except Exception:
                log.exception("task")
                message, choices, stay = f"Something went wrong. The details are in {folder() / 'errors.log'}", [], True
            self.stopper.end()
            self.news.finished.emit(message, choices, stay)

    def _handle(self, text, commands: list[Command] | None) -> tuple[str, list, bool]:
        """Do one request: a button's own work, a command we know, or a task for the AI."""
        started = time.monotonic()
        if callable(text):
            outcome = text() or Outcome("Done.")
            return outcome.message, outcome.choices, not outcome.ok
        if commands := commands or parse(text):
            if any(c.kind == "image" for c in commands):
                self.stopper.begin()  # this one takes some seconds, so Esc and the mouse can stop it
                self.hands.checkpoint = self.stopper.checkpoint
            if outcome := self.instant.run(commands):
                if self.said:
                    self.times.add("last word to start", max(0.0, self.turn.since_last_word() - (time.monotonic() - started)))
                self.times.add(" ".join(c.kind for c in commands), time.monotonic() - started)
                self.times.save()
                self.times = Times()
                return outcome.message, outcome.choices, not outcome.ok
        if self.settings.brain == "laptop" and not self._has_ai():
            near = [] if self.said else alike(text, self.instant.known().english, at_least=0.55)
            return (NEAR if near else UNKNOWN,
                    [(c, lambda c=c: self.instant.run(parse(c))) for c in near], True)
        brain = self._brain()
        self.news.working.emit("No command for that, so the AI does it")
        self.news.started.emit()
        laptop = self._laptop()
        self.stopper.begin()
        self.hands.checkpoint = lambda: None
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

    # --- the first start ---

    def open_welcome(self) -> None:
        if self.welcome is None:
            def fetch(progress, cancelled):
                models.download_ears(progress, cancelled, lambda words: self.news.waiting.emit(words))
            self.welcome = Welcome(self._job(lambda: all(m.ready for m in models.SPEECH.values()), fetch), self._check_microphone)
            self.welcome.start.setChecked(self.settings.start_with_windows)
            self.news.waiting.connect(self.welcome.say)
            self.welcome.ready.connect(lambda: threading.Thread(target=self._get_ready, daemon=True).start())
            self.welcome.done.connect(self._welcomed)
        self.bar.hide()
        self.welcome.refresh()
        self.welcome.show()
        self.welcome.raise_()
        self.welcome.activateWindow()

    def _check_microphone(self) -> None:
        """Three seconds of sound, looked at only for how loud it is."""
        microphone, welcome = Microphone(), self.welcome
        try:
            microphone.start()
        except Exception:
            log.exception("microphone")
            welcome.microphone("closed")
            return
        welcome.microphone("open")
        ending, timer = Ending(quiet=0.5, wait=6), QTimer(self, interval=40)

        def look():
            welcome.meter.add(microphone.level())
            if (state := ending.add(microphone.so_far())) in ("done", "nothing"):
                timer.stop()
                microphone.stop()
                welcome.microphone("heard" if state == "done" else "quiet")
        timer.timeout.connect(look)
        timer.start()

    def _welcomed(self, start_with_windows: bool) -> None:
        s = self.settings
        s.voice, s.welcomed, s.set_up, s.start_with_windows = True, True, True, start_with_windows
        s.save()
        if getattr(sys, "frozen", False):
            apps.set_start_with_windows(start_with_windows, APP_NAME, f'"{sys.executable}" --tray')
        self.welcome.hide()
        self.bar.face_answer(f"Ready. Press {Shortcut.name} and say what to do.")
        self._show_bar()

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
                    problem = "The download didn't work. Press Try again."
                mail.finished.emit(problem)
            threading.Thread(target=work, daemon=True).start()
        return Job(is_ready, start, cancel.set)

    def _settings_saved(self) -> None:
        if getattr(sys, "frozen", False):
            apps.set_start_with_windows(self.settings.start_with_windows, APP_NAME, f'"{sys.executable}" --tray')
        self.bar.face_answer(f"Saved. Press {Shortcut.name} and say what to do.")
        self._show_bar()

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
        self._newer = release
        if asked:
            self._show_offer()
        else:  # a quiet note, because they may be in the middle of something
            self.tray.showMessage(APP_NAME, f"Version {release.version} is ready. Click here to see it.", icon())

    def _show_offer(self) -> None:
        if self._newer is None or self.busy:
            return
        release = self._newer
        text = f"Version {release.version} is out, and you have {VERSION}. Your settings and AI models stay as they are."
        self.bar.face_answer(text, [(f"Update now ({models.readable(release.size)})", self._download_update)])
        self.bar.show()

    def _download_update(self) -> None:
        if self.busy or self._newer is None:
            return
        self.busy, release = True, self._newer
        QTimer.singleShot(0, self, self._show_bar)  # the button that was pressed hides the box first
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
            QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already running. Look for its icon near the clock.")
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
