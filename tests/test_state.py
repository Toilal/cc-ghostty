from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cc_ghostty import locks, state
from tests.modes import mode, open_to_others, umask


@pytest.fixture
def real_lock_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """A lock waited for in real time: the fake clock's sleeps end the wait at once."""
    monkeypatch.setattr(locks, "time", time)


def test_a_write_leaves_only_the_file(tmp_path: Path) -> None:
    path = tmp_path / "dir" / "data.json"

    state.write_json(path, {"a": 1}, indent=2)

    assert state.read_json(path) == {"a": 1}
    assert sorted(p.name for p in path.parent.iterdir()) == [".lock", "data.json"]


def test_two_threads_writing_one_file_both_succeed(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    errors: list[BaseException] = []

    def write(value: int) -> None:
        try:
            for _ in range(50):
                state.write_json(path, {"value": value})
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=write, args=(n,)) for n in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert state.read_json(path) in ({"value": 1}, {"value": 2})
    assert not list(tmp_path.glob("*.tmp"))


def test_a_write_waits_for_an_update_between_its_read_and_its_write(
    tmp_path: Path, real_lock_wait: None
) -> None:
    path = tmp_path / "data.json"
    state.write_json(path, {"state": "old"})
    read = threading.Event()
    go_on = threading.Event()

    def change(data: Any) -> Any:
        read.set()
        go_on.wait(5)
        return {**data, "served": True}

    updating = threading.Thread(target=state.update, args=(path, change))
    updating.start()
    read.wait(5)
    writing = threading.Thread(target=state.write_json, args=(path, {"state": "new"}))
    writing.start()
    time.sleep(0.2)
    assert writing.is_alive()
    go_on.set()
    updating.join()
    writing.join()

    assert state.read_json(path) == {"state": "new"}


def test_an_update_returning_none_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "data.json"

    assert state.update(path, lambda data: None) is None
    assert not path.exists()
    assert state.update(path, lambda data: {"n": 1}) == {"n": 1}
    assert state.update(path, lambda data: {"n": data["n"] + 1}) == {"n": 2}
    assert state.read_json(path) == {"n": 2}


def test_a_lock_held_elsewhere_delays_a_write_two_seconds_at_most(
    tmp_path: Path, fake_clock: Any
) -> None:
    path = tmp_path / "data.json"

    with locks.exclusive(tmp_path / state.LOCK_NAME, 0):
        state.write_json(path, {"a": 1})

    assert state.read_json(path) == {"a": 1}
    assert state.LOCK_SECONDS <= fake_clock.slept <= state.LOCK_SECONDS + 0.2


def test_an_absent_file_reads_as_none_unnoted(tmp_path: Path) -> None:
    assert state.read_json(tmp_path / "missing.json") is None
    assert not state.rejected_log().exists()


def _rejections() -> list[str]:
    return state.rejected_log().read_text().splitlines()


def test_corrupt_json_reads_as_absent_and_is_noted_once(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_text('{"a": ')

    assert state.read_json(path) is None
    assert state.read_json(path) is None
    assert len(_rejections()) == 1
    assert f" {path} @" in _rejections()[0]
    assert "not JSON" in _rejections()[0]

    path.write_text("[")
    os.utime(path, ns=(0, path.stat().st_mtime_ns + 1_000_000))
    assert state.read_json(path) is None
    assert len(_rejections()) == 2


def test_invalid_utf8_reads_as_absent_and_is_noted_once(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_bytes(b'{"name": "\xff\xfe"}')

    assert state.read_json(path) is None
    assert state.read_json(path) is None
    assert len(_rejections()) == 1
    assert "unreadable" in _rejections()[0]


def test_a_rejection_is_noted_in_a_log_holding_invalid_utf8(tmp_path: Path) -> None:
    state.make_dir(state.state_dir())
    state.rejected_log().write_bytes(b"earlier \xff line\n")
    path = tmp_path / "data.json"
    path.write_text("[")

    assert state.read_json(path) is None

    lines = state.rejected_log().read_text().splitlines()
    assert len(lines) == 2
    assert "not JSON" in lines[1]


def test_content_a_loader_rejects_is_noted(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_text(json.dumps([1]))

    state.rejected(path, "not an object")
    state.rejected(path, "not an object")

    assert len(_rejections()) == 1
    assert _rejections()[0].endswith("not an object")


@pytest.mark.parametrize(
    "record_id",
    ["3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", "0123456789ab", "agent_7", "s1"],
)
def test_an_id_of_letters_digits_dashes_and_underscores_names_a_record(
    tmp_path: Path, record_id: str
) -> None:
    assert state.is_id(record_id)
    assert state.record_path(tmp_path, record_id) == tmp_path / f"{record_id}.json"


@pytest.mark.parametrize(
    "record_id", ["", "..", "../x", "a/b", "/etc/x", "a.b", "a b", "a\n", "é", None]
)
def test_any_other_id_names_no_record(tmp_path: Path, record_id: Any) -> None:
    assert not state.is_id(record_id)
    with pytest.raises(state.InvalidId):
        state.record_path(tmp_path, record_id)


def test_the_state_directory_is_for_its_owner_only_whatever_the_umask() -> None:
    root = state.state_dir()

    with umask(0o002):
        state.write_json(root / "sessions" / "s1.json", {"a": 1})
        state.update(root / "waiting" / "deep" / "trail.json", lambda data: {"n": 1})
        state.write_text(root / "order", "tabs")
        state.rejected(root / "sessions" / "s1.json", "set aside")

    assert open_to_others(root) == {}
    assert mode(root / "sessions" / "s1.json") == 0o600
    assert mode(root / "sessions" / state.LOCK_NAME) == 0o600
    assert mode(state.rejected_log()) == 0o600
    assert mode(root / "waiting" / "deep") == 0o700


def test_the_directory_holding_the_state_directory_follows_the_umask() -> None:
    root = state.state_dir()

    with umask(0o002):
        state.write_text(root / "order", "tabs")

    assert mode(root.parent) == 0o775


def test_a_state_directory_an_earlier_version_left_open_is_narrowed() -> None:
    root = state.state_dir()
    with umask(0o002):
        (root / "sessions").mkdir(parents=True)
        (root / "runs").mkdir()
        (root / "sessions" / "s1.json").write_text("{}")
    assert mode(root) == mode(root / "sessions") == 0o775

    state.write_json(root / "sessions" / "s1.json", {"a": 1})

    assert mode(root) == 0o700
    assert mode(root / "sessions") == 0o700
    assert mode(root / "sessions" / "s1.json") == 0o600
    # Out of reach behind the state directory, narrowed once written to.
    assert mode(root / "runs") == 0o775
    state.touch(root / "runs" / "stamp")
    assert mode(root / "runs") == 0o700


def test_a_directory_outside_the_state_directory_keeps_its_modes(
    tmp_path: Path,
) -> None:
    with umask(0o002):
        state.write_json(tmp_path / "elsewhere" / "data.json", {"a": 1})

    assert mode(tmp_path / "elsewhere") == 0o775
    assert mode(tmp_path / "elsewhere" / "data.json") == 0o600


def test_a_script_is_written_for_its_owner_to_run() -> None:
    script = state.state_dir() / "plans" / "run.sh"

    with umask(0o002):
        state.write_text(script, "#!/bin/sh\n", mode=state.SCRIPT_MODE)
        state.write_text(script, "#!/bin/sh\ntrue\n", mode=state.SCRIPT_MODE)

    assert mode(script) == 0o700
    assert script.read_text() == "#!/bin/sh\ntrue\n"
    assert open_to_others(state.state_dir()) == {}


def test_touching_a_file_creates_it_for_its_owner_then_marks_it_changed() -> None:
    stamp = state.state_dir() / "waiting" / "stamp"

    with umask(0o002):
        state.touch(stamp)
    os.utime(stamp, (1, 1))
    state.touch(stamp)

    assert stamp.stat().st_mtime > 1
    assert stamp.read_text() == ""
    assert open_to_others(state.state_dir()) == {}


def test_a_file_added_to_is_created_for_its_owner_and_keeps_its_content() -> None:
    log = state.state_dir() / "waiting" / "events.log"

    with umask(0o002):
        for line in ("one\n", "two\n"):
            with state.open_append(log) as handle:
                handle.write(line)

    assert log.read_text() == "one\ntwo\n"
    assert open_to_others(state.state_dir()) == {}


def test_a_lock_and_the_directory_made_for_it_are_for_their_owner_only(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state" / "cc-ghostty" / "open-tab.lock"

    with umask(0o002), locks.exclusive(path, 0):
        pass

    assert mode(path) == 0o600
    assert mode(path.parent) == 0o700
    assert mode(path.parent.parent) == 0o775
