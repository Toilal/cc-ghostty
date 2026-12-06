from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cc_ghostty import locks, state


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
