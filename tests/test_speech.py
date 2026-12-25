import numpy as np

from assistant.speech import RATE, prepare


def tone(level, seconds=1.0):
    return (level * np.sin(np.arange(int(RATE * seconds)) * 0.1)).astype(np.float32)


def test_silence_and_a_tap_are_not_speech():
    assert prepare(np.zeros(RATE, dtype=np.float32)) is None
    assert prepare(tone(0.3, 0.1)) is None


def test_a_quiet_microphone_is_made_louder_and_gets_quiet_ends():
    ready = prepare(tone(0.01))
    assert 0.35 < np.abs(ready).max() < 0.5
    assert not ready[: RATE // 2].any() and not ready[-RATE // 2:].any() and len(ready) > 2 * RATE


def test_a_loud_one_is_not_clipped():
    assert np.abs(prepare(tone(1.0))).max() < 0.5
