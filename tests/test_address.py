from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cc_ghostty import procs, sessions
from cc_ghostty.cli import main


@pytest.fixture
def live_session(monkeypatch: pytest.MonkeyPatch, isolated_home: Path) -> int:
    """A live session `api-id` under an account's config dir; its pid."""
    config = isolated_home / "account"
    (config / "sessions").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    pid = os.getpid()
    entry = {
        "pid": pid,
        "sessionId": "api-id",
        "cwd": str(isolated_home),
        "procStart": procs.proc_start(pid),
        "kind": "interactive",
    }
    (config / "sessions" / f"{pid}.json").write_text(json.dumps(entry))
    monkeypatch.setattr(procs, "find_claude_pid", lambda: None)
    return pid


def _socket(pid: int) -> Path:
    socket = Path(os.environ["XDG_RUNTIME_DIR"]) / "cc-socks" / f"{pid}.sock"
    socket.parent.mkdir(parents=True, exist_ok=True)
    socket.parent.chmod(0o700)
    socket.touch()
    return socket


def test_a_live_session_is_reached_at_its_socket(live_session: int) -> None:
    socket = _socket(live_session)

    assert sessions.address("api-id") == f"uds:{socket}"


def test_no_address_without_the_socket(live_session: int) -> None:
    assert sessions.address("api-id") is None


def test_no_address_for_a_session_not_running(live_session: int) -> None:
    _socket(live_session)

    assert sessions.address("gone-id") is None


def test_no_address_in_a_folder_others_can_write_to(live_session: int) -> None:
    socket = _socket(live_session)
    socket.parent.chmod(0o777)

    assert sessions.address("api-id") is None


def test_the_command_prints_the_address_as_json(
    live_session: int, capsys: pytest.CaptureFixture[str]
) -> None:
    socket = _socket(live_session)

    assert main(["address", "api-id"]) == 0
    assert json.loads(capsys.readouterr().out) == {"address": f"uds:{socket}"}
