from __future__ import annotations

import subprocess
from dataclasses import dataclass

import pytest

from cc_ghostty import procs


@dataclass
class Proc:
    ppid: int
    comm: str
    lstart: str = "Wed Dec  2 11:26:49 2026"
    tty: str = "??"
    command: str = ""


class FakePs:
    """`ps` as macOS answers it, for the processes of `table`."""

    def __init__(self, table: dict[int, Proc]) -> None:
        self.table = table
        self.calls: list[list[str]] = []

    def __call__(
        self, argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        found = self.table.get(int(argv[argv.index("-p") + 1]))
        if found is None:
            return subprocess.CompletedProcess(argv, 1, "", "")
        if "-E" in argv:
            return subprocess.CompletedProcess(argv, 0, f"{found.command}\n", "")
        column = argv[argv.index("-o") + 1].rstrip("=")
        return subprocess.CompletedProcess(argv, 0, f"  {getattr(found, column)}\n", "")


@pytest.fixture
def ps(monkeypatch: pytest.MonkeyPatch) -> FakePs:
    fake = FakePs(
        {
            400: Proc(300, "/usr/local/bin/node", tty="ttys003"),
            300: Proc(200, "/bin/zsh", tty="ttys003"),
            200: Proc(100, "claude", tty="ttys003"),
            100: Proc(1, "/Applications/Ghostty.app/Contents/MacOS/ghostty"),
            50: Proc(1, "/Applications/My App.app/Contents/MacOS/My Helper"),
        }
    )
    monkeypatch.setattr(procs, "LINUX", False)
    monkeypatch.setattr(procs.subprocess, "run", fake)
    return fake


def test_a_process_from_ps(ps: FakePs) -> None:
    found = procs.info(400)

    assert found == procs.ProcInfo(300, "node", "Wed Dec 2 11:26:49 2026")
    assert all(call[:2] == ["ps", "-ww"] for call in ps.calls)


def test_a_command_name_with_spaces(ps: FakePs) -> None:
    found = procs.info(50)

    assert found is not None
    assert found.comm == "My Helper"


def test_a_process_ps_does_not_know(ps: FakePs) -> None:
    assert procs.info(999) is None
    assert not procs.is_alive(999, None)


def test_no_ps_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(argv: list[str], **kwargs: object) -> None:
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(procs, "LINUX", False)
    monkeypatch.setattr(procs.subprocess, "run", missing)

    assert procs.info(400) is None
    assert procs.tty_of(400) is None


def test_claude_s_start_time_is_not_compared_on_macos(ps: FakePs) -> None:
    assert procs.is_alive_per_claude(400, "1764674809000")
    assert not procs.is_alive(400, "Thu Dec  3 00:00:00 2026")


def test_the_terminal_and_the_tab_of_a_process(ps: FakePs) -> None:
    assert procs.terminal_of(400) == (100, "Wed Dec 2 11:26:49 2026")
    assert procs.tab_processes(400) == [300, 200]
    assert procs.terminal_of(50) is None
    assert procs.tab_processes(50) == []


def test_claude_found_among_the_parents(
    monkeypatch: pytest.MonkeyPatch, ps: FakePs
) -> None:
    monkeypatch.setattr(procs.os, "getppid", lambda: 300)

    assert procs.find_claude_pid() == 200


def test_the_terminal_device_of_a_process(ps: FakePs) -> None:
    assert procs.tty_of(400) == "/dev/ttys003"
    assert procs.tty_of(100) is None


def test_an_environment_variable_from_ps_e(ps: FakePs) -> None:
    ps.table[
        200
    ].command = "claude --resume s1 GHOSTTY_SURFACE_ID=0x1a HOME=/Users/user PROMPT=a b"

    assert procs._ps_environ_var(200, "GHOSTTY_SURFACE_ID") == "0x1a"
    assert procs._ps_environ_var(200, "PROMPT") == "a"
    assert procs._ps_environ_var(200, "TERM_PROGRAM") is None
    assert procs._ps_environ_var(999, "HOME") is None
    assert ["ps", "-E", "-ww", "-p", "200", "-o", "command="] in ps.calls
