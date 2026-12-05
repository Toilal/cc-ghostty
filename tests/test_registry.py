from __future__ import annotations

import json
import os

import pytest

from cc_ghostty import __version__, registry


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
    assert saved.ghostty_surface_id == "0xabc"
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
