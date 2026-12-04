from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import pytest

from cc_ghostty import attention, procs
from cc_ghostty.cli import main


@pytest.fixture
def tty(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The session's terminal, a plain file, and this process playing Claude."""
    device = tmp_path / "pts-7"
    device.write_bytes(b"")
    monkeypatch.setattr(procs, "find_claude_pid", lambda: 4242)
    monkeypatch.setattr(
        procs, "tty_of", lambda pid: str(device) if pid == 4242 else None
    )
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "1a2b")
    return device


def _hook(monkeypatch: pytest.MonkeyPatch, event: str, **hook_input: object) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(hook_input)))
    assert main(["hook", event]) == 0


@pytest.mark.parametrize(
    ("notify", "waiting", "done"),
    [("all", True, True), ("questions", True, False), ("off", False, False)],
)
def test_which_states_ring(notify: str, waiting: bool, done: bool) -> None:
    assert attention.rings(attention.WAITING, notify) is waiting
    assert attention.rings(attention.DONE, notify) is done
    assert not attention.rings(attention.WORKING, notify)


def test_notify_defaults_to_all() -> None:
    assert attention.notify_setting({}) == "all"
    assert attention.notify_setting({"notify": "bogus"}) == "all"
    assert attention.notify_setting({"notify": "off"}) == "off"


def test_a_finished_turn_rings_the_tab_and_is_recorded(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    _hook(monkeypatch, "stop", session_id="s1")

    assert tty.read_bytes() == b"\a"
    found = attention.recorded("s1")
    assert found is not None
    assert found.state == attention.DONE


def test_notify_questions_leaves_finished_turns_quiet(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_NOTIFY", "questions")

    _hook(monkeypatch, "stop", session_id="s1")
    assert tty.read_bytes() == b""
    _hook(
        monkeypatch,
        "notification",
        session_id="s1",
        message="Claude needs your permission to use Bash",
    )

    assert tty.read_bytes() == b"\a"
    found = attention.recorded("s1")
    assert found is not None
    assert found.state == attention.WAITING


def test_the_idle_reminder_is_no_question(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    _hook(
        monkeypatch,
        "notification",
        session_id="s1",
        message="Claude is waiting for your input",
    )

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is None


def test_outside_ghostty_nothing_rings(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    monkeypatch.delenv("GHOSTTY_SURFACE_ID")
    monkeypatch.delenv("TERM_PROGRAM", raising=False)

    _hook(monkeypatch, "stop", session_id="s1")

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is not None


def test_the_end_of_a_session_forgets_its_state(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    attention.record("s1", attention.DONE)

    _hook(monkeypatch, "session-end", session_id="s1", reason="prompt_input_exit")

    assert attention.recorded("s1") is None


def test_the_mod_signals_questions_and_answers(tty: Path) -> None:
    assert main(["signal", "waiting", "--session", "s1", "--bell"]) == 0
    assert tty.read_bytes() == b"\a"
    assert main(["signal", "working", "--session", "s1"]) == 0

    found = attention.recorded("s1")
    assert found is not None
    assert found.state == attention.WORKING
    assert tty.read_bytes() == b"\a"


def test_an_answered_permission_prompt_is_work_again(tmp_path: Path) -> None:
    attention.record("s1", attention.WAITING)
    transcript = tmp_path / "s1.jsonl"
    asked_at = attention.recorded("s1").at  # type: ignore[union-attr]
    later = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(asked_at + 30))
    transcript.write_text(
        json.dumps({"type": "user", "timestamp": later, "message": {"content": "ok"}})
        + "\n"
    )
    os.utime(transcript, (asked_at + 30, asked_at + 30))

    found = attention.state_of("s1", transcript)

    assert found is not None
    assert found.state == attention.WORKING
    assert attention.state_of("s1", None).state == attention.WAITING  # type: ignore[union-attr]


def test_the_bell_goes_to_the_session_terminal(tty: Path) -> None:
    assert attention.ring(4242)
    assert not attention.ring(1)
    assert tty.read_bytes() == b"\a"
