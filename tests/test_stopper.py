import threading
import time

import pytest

from assistant.agent import Stopped
from assistant.stopper import Stopper


class Desk:
    esc, mouse, own = False, (0, 0), 0.0


@pytest.fixture
def desk():
    d = Desk()
    d.paused = threading.Event()
    d.stopper = Stopper(lambda: d.esc, lambda: d.mouse, lambda: d.own, d.paused.set)
    d.stopper.begin()
    yield d
    d.stopper.end()


def tap(desk):
    desk.esc = True
    time.sleep(0.05)
    desk.esc = False
    time.sleep(0.05)


def test_escape_twice_stops(desk):
    tap(desk)
    desk.stopper.checkpoint()  # one press is not enough
    tap(desk)
    with pytest.raises(Stopped):
        desk.stopper.checkpoint()


def test_two_slow_presses_do_not_stop(desk):
    tap(desk)
    time.sleep(0.9)
    tap(desk)
    desk.stopper.checkpoint()


def test_moving_the_mouse_pauses_until_the_user_says_go(desk):
    desk.mouse = (200, 0)
    assert desk.paused.wait(1)
    passed = threading.Event()
    threading.Thread(target=lambda: (desk.stopper.checkpoint(), passed.set()), daemon=True).start()
    assert not passed.wait(0.2)
    desk.stopper.go_on()
    assert passed.wait(1)


def test_a_nudge_is_not_a_move(desk):
    desk.mouse = (5, 5)
    assert not desk.paused.wait(0.2)


def test_our_own_clicks_do_not_pause(desk):
    desk.own = time.monotonic()
    desk.mouse = (500, 500)
    assert not desk.paused.wait(0.2)


def test_answering_a_question_does_not_pause(desk):
    desk.stopper.question(True)
    desk.mouse = (500, 500)
    assert not desk.paused.wait(0.2)
    desk.stopper.question(False)
    assert not desk.paused.wait(0.1)


def test_escape_also_stops_a_paused_task(desk):
    desk.mouse = (200, 0)
    desk.paused.wait(1)
    tap(desk)
    tap(desk)
    with pytest.raises(Stopped):
        desk.stopper.checkpoint()
