from __future__ import annotations

import os

from cc_ghostty import registry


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
