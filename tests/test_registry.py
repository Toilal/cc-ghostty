from __future__ import annotations

import json
import os
import threading
import time
import uuid

import pytest

from cc_tty import __version__, procs, registry, state


def test_record_start_records_the_plugin_version(monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))

    registry.record_start({"session_id": "s1", "cwd": "/repo"})

    assert registry.get("s1").plugin_version == __version__


def test_a_turn_records_the_plugin_updated_under_the_session():
    registry.SessionRecord(session_id="s1", cwd="/repo", plugin_version="0.0.1").save()

    registry.record_turn({"session_id": "s1", "cwd": "/repo"})

    assert registry.get("s1").plugin_version == __version__


def test_a_record_without_plugin_version_loads():
    path = registry.sessions_dir() / "old.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"session_id": "old", "cwd": "/repo"}))

    record = registry.get("old")

    assert record is not None
    assert record.plugin_version is None


def test_a_record_with_invalid_utf8_reads_as_absent_beside_the_others():
    registry.SessionRecord(session_id="s1", cwd="/repo").save()
    broken = registry.sessions_dir() / "broken.json"
    broken.write_bytes(b'{"session_id": "broken", "cwd": "/re\xffpo"}')

    assert registry.get("broken") is None
    assert [r.session_id for r in registry.all_records()] == ["s1"]
    assert [r.session_id for r in registry.all_records()] == ["s1"]

    noted = state.rejected_log().read_text().splitlines()
    assert len(noted) == 1
    assert f" {broken} @" in noted[0]


def test_a_record_with_invalid_utf8_is_pruned_once_old():
    registry.SessionRecord(session_id="s1", cwd="/repo").save()
    broken = registry.sessions_dir() / "broken.json"
    broken.write_bytes(b"\xff")

    registry.prune(3600)
    assert broken.exists()

    a_day_ago = time.time() - 86400
    os.utime(broken, (a_day_ago, a_day_ago))
    os.utime(registry.sessions_dir() / "s1.json", (a_day_ago, a_day_ago))
    registry.prune(3600)

    assert not broken.exists()
    assert [r.session_id for r in registry.all_records()] == ["s1"]


def test_a_record_keeps_a_key_a_later_version_stored_through_a_change():
    registry.SessionRecord(session_id="s1", cwd="/repo").save()
    path = registry.sessions_dir() / "s1.json"
    stored = json.loads(path.read_text())
    path.write_text(json.dumps({**stored, "added_later": {"by": "a later version"}}))

    registry.record_end({"session_id": "s1", "reason": "prompt_input_exit"})

    after = json.loads(path.read_text())
    assert after["added_later"] == {"by": "a later version"}
    assert after["end_reason"] == "prompt_input_exit"
    assert "other" not in after

    record = registry.get("s1")
    record.save()
    assert json.loads(path.read_text()) == after


def test_record_start_captures_session_context(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "0xabc")

    record = registry.record_start(
        {"session_id": "s1", "cwd": "/repo", "transcript_path": "/t"}
    )

    saved = registry.get("s1")
    assert saved == record
    assert saved.config_dir == str(tmp_path / "work")
    assert saved.claude_pid == os.getpid()
    assert saved.terminal_id == "0xabc"
    assert saved.running


def test_non_interactive_sessions_are_not_recorded(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-cli")

    assert registry.record_start({"session_id": "s1", "cwd": "/repo"}) is None
    assert registry.all_records() == []


def test_record_end_marks_reason():
    registry.SessionRecord(session_id="s1", cwd="/repo").save()

    registry.record_end({"session_id": "s1", "reason": "prompt_input_exit"})

    record = registry.get("s1")
    assert record.ended_at is not None
    assert record.deliberately_ended
    assert not record.running


def test_killed_session_is_neither_running_nor_deliberately_ended():
    registry.SessionRecord(session_id="s1", cwd="/repo", claude_pid=2**22 + 1).save()

    registry.record_end({"session_id": "s1", "reason": "other"})

    record = registry.get("s1")
    assert not record.running
    assert not record.deliberately_ended


def test_prune_removes_old_finished_records():
    registry.SessionRecord(
        session_id="old", cwd="/repo", started_at=0, ended_at=1
    ).save()
    registry.SessionRecord(session_id="new", cwd="/repo").save()

    assert registry.prune(3600) == 1
    assert [r.session_id for r in registry.all_records()] == ["new"]


DAY = 86400


def test_prune_keeps_a_session_with_no_recorded_end_however_long_ago_it_started():
    registry.SessionRecord(
        session_id="crashed", cwd="/repo", claude_pid=2**22 + 1, started_at=1
    ).save()

    assert registry.prune(14 * DAY) == 0
    assert registry.get("crashed") is not None


def test_prune_removes_a_session_found_gone_long_ago():
    now = time.time()
    for session_id, lost_at in (("long-ago", now - 20 * DAY), ("yesterday", now - DAY)):
        registry.SessionRecord(
            session_id=session_id, cwd="/repo", started_at=1, lost_at=lost_at
        ).save()

    assert registry.prune(14 * DAY) == 1
    assert [r.session_id for r in registry.all_records()] == ["yesterday"]


def _live_entry(home, session_id, **entry):
    sessions = home / ".claude" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    entry = {
        "pid": pid,
        "sessionId": session_id,
        "procStart": procs.proc_start(pid),
        **entry,
    }
    (sessions / f"{session_id}.json").write_text(json.dumps(entry))


def test_a_conversation_back_from_the_background_is_no_longer_noted_as_parked(
    isolated_home,
):
    registry.SessionRecord(session_id="tab", cwd="/repo", parked_into="job").save()
    _live_entry(isolated_home, "tab")

    registry.record_turn({"session_id": "tab", "cwd": "/repo"})

    assert registry.get("tab").parked_into is None


@pytest.mark.parametrize("entry", [{"parkedJobId": "job1"}, None])
def test_a_conversation_still_in_the_background_stays_noted_as_parked(
    isolated_home, entry
):
    registry.SessionRecord(session_id="tab", cwd="/repo", parked_into="job").save()
    if entry is not None:
        _live_entry(isolated_home, "tab", **entry)

    registry.record_turn({"session_id": "tab", "cwd": "/repo"})

    assert registry.get("tab").parked_into == "job"


def test_a_turn_of_a_session_never_parked_reads_no_entry_of_claude(monkeypatch):
    from cc_tty import claude

    registry.SessionRecord(session_id="s1", cwd="/repo").save()
    monkeypatch.setattr(claude, "live_sessions", lambda dirs: pytest.fail("read"))

    registry.record_turn({"session_id": "s1", "cwd": "/repo"})


def test_a_session_start_indexes_its_config_dir_once(monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/cfg/work")
    registry.record_start({"session_id": "s1", "cwd": "/repo"})
    registry.record_start({"session_id": "s2", "cwd": "/repo"})
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/cfg/perso")
    registry.record_start({"session_id": "s3", "cwd": "/repo"})
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    registry.record_start({"session_id": "s4", "cwd": "/repo"})

    monkeypatch.setattr(registry, "all_records", lambda: pytest.fail("records"))
    assert registry.config_dirs() == ["/cfg/work", "/cfg/perso"]


def test_two_sessions_starting_at_once_both_index_their_config_dir(monkeypatch):
    from cc_tty import locks

    monkeypatch.setattr(locks, "time", time)
    registry._index_config_dirs("/cfg/first")
    read = state.read_json
    other: list[threading.Thread] = []

    def read_json(path):
        if not other:
            other.append(
                threading.Thread(target=registry._index_config_dirs, args=("/cfg/b",))
            )
            other[0].start()
            other[0].join(0.2)
        return read(path)

    monkeypatch.setattr(state, "read_json", read_json)

    registry._index_config_dirs("/cfg/a")
    other[0].join()

    assert registry.config_dirs() == ["/cfg/first", "/cfg/a", "/cfg/b"]


def test_prune_drops_a_config_dir_with_its_last_record():
    registry.SessionRecord(
        session_id="old", cwd="/repo", config_dir="/cfg/old", started_at=0, ended_at=1
    ).save()
    registry.SessionRecord(session_id="new", cwd="/repo", config_dir="/cfg/new").save()
    assert sorted(registry.config_dirs()) == ["/cfg/new", "/cfg/old"]

    registry.prune(3600)

    assert registry.config_dirs() == ["/cfg/new"]


@pytest.mark.parametrize("index", [None, "{not json", '{"a": 1}', "[1]"])
def test_a_missing_or_unreadable_index_is_rebuilt_from_the_records(index):
    registry.SessionRecord(session_id="s1", cwd="/repo", config_dir="/cfg/a").save()
    path = registry.state_dir() / "config-dirs.json"
    if index is not None:
        path.write_text(index)

    assert registry.config_dirs() == ["/cfg/a"]
    assert json.loads(path.read_text()) == ["/cfg/a"]


def test_two_interleaved_saves_of_one_record_both_succeed(monkeypatch):
    record = registry.SessionRecord(session_id="s1", cwd="/repo")
    real_replace = os.replace
    nested = []

    def replace(src, dst):
        if not nested:
            nested.append(True)
            registry.SessionRecord(session_id="s1", cwd="/other").save()
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)

    record.save()

    assert registry.get("s1").cwd == "/repo"
    assert not list(registry.sessions_dir().glob("*.tmp"))


def test_concurrent_settles_never_raise():
    alive = {
        "terminal_pid": os.getpid(),
        "terminal_start": procs.proc_start(os.getpid()),
    }
    for n in range(4):
        registry.SessionRecord(
            session_id=f"s{n}",
            cwd="/repo",
            ended_at=1.0,
            end_reason=registry.SIGNALLED,
            **alive,
        ).save()
    errors = []

    def settle():
        try:
            registry.settle_closed_tabs(min_age=0)
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=settle) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert {r.end_reason for r in registry.all_records()} == {registry.TAB_CLOSED}


@pytest.mark.parametrize("content", ['{"session_id": ', "[1]", '{"cwd": "/repo"}'])
def test_a_corrupt_record_reads_as_absent_and_is_noted(content):
    path = registry.sessions_dir() / "bad.json"
    path.parent.mkdir(parents=True)
    path.write_text(content)

    assert registry.get("bad") is None
    assert registry.all_records() == []
    lines = state.rejected_log().read_text().splitlines()
    assert len(lines) == 1
    assert str(path) in lines[0]


def test_record_end_keeps_a_session_closed_on_purpose():
    registry.mark_closed("s1", "/repo", None, None)

    record = registry.record_end({"session_id": "s1", "reason": "other"})

    assert record.end_reason == registry.CLOSED
    assert registry.get("s1").end_reason == registry.CLOSED


BAD_IDS = ["../outside", "nested/inside", "..", ""]


def _session_file_at(session_id):
    """A well-formed record where a path built from `session_id` would land."""
    path = registry.sessions_dir() / f"{session_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"session_id": "s1", "cwd": "/repo"}))
    return path


@pytest.mark.parametrize("session_id", BAD_IDS)
def test_a_session_id_that_is_no_file_name_reads_as_no_record(session_id):
    _session_file_at(session_id)

    assert registry.get(session_id) is None


@pytest.mark.parametrize("session_id", BAD_IDS)
def test_a_session_id_that_is_no_file_name_is_never_written(session_id):
    path = _session_file_at(session_id)
    before = path.read_text()

    with pytest.raises(state.InvalidId):
        registry.SessionRecord(session_id=session_id, cwd="/repo").save()
    with pytest.raises(state.InvalidId):
        registry.record_end({"session_id": session_id, "reason": "other"})
    with pytest.raises(state.InvalidId):
        registry.mark_closed(session_id, "/repo", None, None)

    assert path.read_text() == before


def test_a_record_naming_another_file_as_its_session_reads_as_absent():
    path = registry.sessions_dir() / "s1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"session_id": "../outside", "cwd": "/repo"}))

    assert registry.get("s1") is None
    assert registry.all_records() == []
    assert str(path) in state.rejected_log().read_text()


def test_the_session_ids_claude_code_gives_name_a_record():
    session_id = str(uuid.uuid4())

    registry.record_end({"session_id": session_id, "reason": "other"})
    registry.SessionRecord(session_id=session_id, cwd="/repo").save()

    assert registry.get(session_id).session_id == session_id
