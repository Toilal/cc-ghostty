from __future__ import annotations

from pathlib import Path

import pytest

from cc_ghostty import attention, procs, waiting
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


@pytest.mark.parametrize(
    ("setting", "waiting", "done"),
    [("all", True, True), ("questions", True, False), ("off", False, False)],
)
def test_which_states_a_setting_covers(setting: str, waiting: bool, done: bool) -> None:
    assert attention.applies(attention.WAITING, setting) is waiting
    assert attention.applies(attention.DONE, setting) is done
    assert not attention.applies(attention.WORKING, setting)


def test_settings_default_to_all() -> None:
    assert attention.setting("") == "all"
    assert attention.setting("bogus") == "all"
    assert attention.setting("off") == "off"


def test_signal_records_the_state_and_rings_the_tab(tty: Path) -> None:
    argv = ["signal", "done", "--session", "s1", "--bell", "--auto-switch", "questions"]
    assert main([*argv, "--delay", "5"]) == 0

    assert tty.read_bytes() == b"\a"
    found = attention.recorded("s1")
    assert found is not None
    assert (found.state, found.auto_switch, found.delay) == ("done", "questions", 5.0)
    assert not found.served


def test_without_bell_nothing_rings(tty: Path) -> None:
    assert main(["signal", "working", "--session", "s1"]) == 0

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is not None


def test_outside_ghostty_nothing_rings(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    monkeypatch.delenv("GHOSTTY_SURFACE_ID")
    monkeypatch.delenv("TERM_PROGRAM", raising=False)

    assert main(["signal", "waiting", "--session", "s1", "--bell"]) == 0

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is not None


def test_any_state_of_a_session_in_ghostty_starts_the_watcher(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(waiting, "ensure_watching", lambda: started.append(True))

    main(["signal", "working", "--session", "s1"])
    main(["signal", "done", "--session", "s1", "--auto-switch", "off"])

    assert started == [True, True]


def test_a_new_state_is_not_served_yet() -> None:
    attention.record("s1", attention.DONE)
    attention.mark_served("s1")
    assert attention.recorded("s1").served  # type: ignore[union-attr]

    attention.record("s1", attention.WAITING)

    assert not attention.recorded("s1").served  # type: ignore[union-attr]


def test_the_end_of_a_session_forgets_its_state(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    import io
    import json

    attention.record("s1", attention.DONE)
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(json.dumps({"session_id": "s1", "reason": "prompt_input_exit"})),
    )

    assert main(["hook", "session-end"]) == 0

    assert attention.recorded("s1") is None


def test_the_bell_goes_to_the_session_terminal(tty: Path) -> None:
    assert attention.ring(4242)
    assert not attention.ring(1)
    assert tty.read_bytes() == b"\a"
