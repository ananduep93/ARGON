"""Updates, against a pretend GitHub on this machine."""

import hashlib
import json

import pytest

from assistant import updates

DATA = b"installer" * 200_000


def release(address, version="v0.2.0", **changes):
    asset = {"name": f"ARGON-Setup-{version[1:]}.exe", "size": len(DATA), "digest": "sha256:" + hashlib.sha256(DATA).hexdigest(),
             "browser_download_url": f"{address}/files/ARGON-Setup.exe"} | changes.pop("asset", {})
    return {"tag_name": version, "assets": [asset], "body": "New things"} | changes


def look(server, data, current="0.1.0"):
    server.answer(lambda *_: (200, {}, json.dumps(data).encode()))
    return updates.newest(current, server.address + "/latest", server.address + "/files/")


def test_numbers_compare_as_numbers():
    assert updates.number("v0.2.10") > updates.number("0.2.9")
    assert updates.number("latest") is None


@pytest.mark.parametrize(("current", "found"), [("0.1.0", True), ("0.1.99", True), ("0.2.0", False), ("0.3.0", False)])
def test_only_a_newer_version_is_offered(server, current, found):
    assert (look(server, release(server.address), current) is not None) is found


@pytest.mark.parametrize("changes", [
    {"prerelease": True}, {"draft": True}, {"tag_name": "nightly"}, {"assets": []},
    {"asset": {"digest": None}}, {"asset": {"digest": "sha256:short"}}, {"asset": {"name": "other.exe"}},
    {"asset": {"browser_download_url": "https://github.com/someone-else/ARGON/releases/download/x.exe"}},
    {"asset": {"size": 0}},
])
def test_anything_odd_is_not_offered(server, changes):
    assert look(server, release(server.address, **changes)) is None


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_a_good_download_gets_its_name(server, home):
    found = look(server, release(server.address))
    server.answer(lambda *_: (200, {}, DATA))
    seen = []
    path = updates.fetch(found, lambda done, total: seen.append((done, total)))
    assert path.name == "ARGON-Setup-0.2.0.exe" and path.read_bytes() == DATA and seen[-1] == (len(DATA), len(DATA))


@pytest.mark.parametrize("sent", [DATA[:-1] + b"X", DATA[:-5], DATA + b"more"])
def test_a_changed_download_is_never_kept(server, home, sent):
    found = look(server, release(server.address))
    server.answer(lambda *_: (200, {}, sent))
    with pytest.raises(updates.UpdateError):
        updates.fetch(found)
    assert list((home / "ARGON" / "updates").iterdir()) == []


def test_no_internet_reads_well():
    with pytest.raises(updates.UpdateError, match="internet"):
        updates.newest("0.1.0", "http://127.0.0.1:9/latest")


def test_updates_come_from_this_repo_over_https():
    assert updates.LATEST == "https://api.github.com/repos/ananduep93/ARGON/releases/latest"
    assert updates.OUR_FILES == "https://github.com/ananduep93/ARGON/releases/download/"
