import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.coinit_flags = 0
sys.path.insert(0, str(Path(__file__).parent.parent))


class Practice:
    def __init__(self, record):
        self.record = record

    def state(self):
        time.sleep(0.3)
        return json.loads(self.record.read_text("utf-8"))


@pytest.fixture
def practice(tmp_path):
    record = tmp_path / "record.json"
    window = subprocess.Popen([sys.executable, str(Path(__file__).parent / "practice_window.py"), str(record)])
    for _ in range(100):
        if record.exists():
            break
        time.sleep(0.1)
    time.sleep(1)
    yield Practice(record)
    window.kill()
    window.wait()


@pytest.fixture(scope="session")
def laptop():
    from assistant.instant import Instant
    from assistant.win.laptop import WindowsHands, WindowsLaptop
    hands = WindowsHands()
    hands.load_apps()
    return WindowsLaptop(hands, Instant(hands, {}))
