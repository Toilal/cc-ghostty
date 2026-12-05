from __future__ import annotations

import inspect
import subprocess
from typing import Any

import pytest

from cc_ghostty.ghostty import Unsupported, macos
from cc_ghostty.sessions import Session

LISTING = "\n".join(
    [
        "11\t✳ api\t/src/api",
        "12\t◐ api2\t/src/api",
        "13\t~\t/home",
        "14\tvim\t/src/web",
    ]
)


def _session(name: str | None, cwd: str) -> Session:
    return Session("s", 1, cwd, name, None, None, cwd, None)


def test_terminal_title_drops_claude_glyph() -> None:
    assert [t.title for t in macos.parse_terminals(LISTING)] == [
        "api",
        "api2",
        "~",
        "vim",
    ]


def test_find_terminal_of_a_command_tab() -> None:
    terminals = [macos.Terminal("21", "▶ dev", ""), macos.Terminal("22", "✳ api", "")]

    found = macos.find_terminal(terminals, _session("▶ dev", "/src/web"))

    assert found is not None
    assert found.id == "21"


def test_find_terminal_by_name_then_unique_directory() -> None:
    terminals = macos.parse_terminals(LISTING)

    assert macos.find_terminal(terminals, _session("api2", "/src/api")).id == "12"  # type: ignore[union-attr]
    assert macos.find_terminal(terminals, _session(None, "/src/web")).id == "14"  # type: ignore[union-attr]
    assert macos.find_terminal(terminals, _session(None, "/src/api")) is None
    assert macos.find_terminal(terminals, _session("gone", "/nowhere")) is None


@pytest.fixture
def osascript_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"argv": argv, "script": kwargs["input"]})
        stdout = LISTING if kwargs["input"] == macos.LIST_TERMINALS else "ok"
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(macos.subprocess, "run", fake_run)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    return calls


def test_values_go_as_arguments_not_script_text(
    osascript_calls: list[dict[str, Any]],
) -> None:
    macos.MacOSBackend().open_tabs(['echo "hi"; claude'], "new-window")

    (call,) = osascript_calls
    assert call["argv"] == [
        "osascript",
        "-",
        "new-window",
        "/bin/zsh -lc 'echo \"hi\"; claude'",
    ]
    assert "echo" not in call["script"]


def test_split_passes_direction(
    osascript_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(macos.procs, "find_claude_pid", lambda: None)
    monkeypatch.setattr(macos.sessions, "live", list)
    macos.MacOSBackend().split("claude", "down")

    assert osascript_calls[-1]["argv"][2:] == ["down", "/bin/zsh -lc claude", ""]


def test_split_targets_the_caller_terminal(
    osascript_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(macos.procs, "find_claude_pid", lambda: 1)
    monkeypatch.setattr(macos.sessions, "live", lambda: [_session("api2", "/src/api")])
    macos.MacOSBackend().split("claude", "right")

    assert osascript_calls[-1]["argv"][2:] == ["right", "/bin/zsh -lc claude", "12"]
    assert "focus previous" in osascript_calls[-1]["script"]


def test_focus_finds_then_focuses_by_id(osascript_calls: list[dict[str, Any]]) -> None:
    assert macos.MacOSBackend().focus(_session("api", "/src/api"))

    assert osascript_calls[-1]["argv"][2:] == ["focus", "11"]


@pytest.mark.parametrize(("count", "expected"), [("1", 1), ("3", 3), ("", None)])
def test_caller_window_tabs_counts_the_tabs_of_the_callers_window(
    monkeypatch: pytest.MonkeyPatch, count: str, expected: int | None
) -> None:
    monkeypatch.setattr(macos.procs, "find_claude_pid", lambda: 1)
    monkeypatch.setattr(macos.sessions, "live", lambda: [_session("api2", "/src/api")])
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        stdout = LISTING if kwargs["input"] == macos.LIST_TERMINALS else count
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(macos.subprocess, "run", fake_run)

    assert macos.MacOSBackend().caller_window_tabs() == expected
    assert calls[-1][2:] == ["12"]


def test_caller_window_tabs_without_a_caller_session(
    osascript_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(macos.procs, "find_claude_pid", lambda: None)
    monkeypatch.setattr(macos.sessions, "live", list)

    assert macos.MacOSBackend().caller_window_tabs() is None
    assert osascript_calls == []


SCRIPTS = {
    name: value
    for name, value in vars(macos).items()
    if name.isupper() and isinstance(value, str) and value.startswith("on run argv")
}


@pytest.mark.parametrize("name", sorted(set(SCRIPTS) - {"OPEN_TABS"}))
def test_a_script_starts_nothing_when_ghostty_is_not_running(name: str) -> None:
    statements = [line.strip() for line in SCRIPTS[name].splitlines() if line.strip()]

    assert statements[:2] == ["on run argv", macos.NOT_RUNNING_GUARD]


def test_opening_tabs_launches_ghostty() -> None:
    assert len(SCRIPTS) == 8
    assert macos.NOT_RUNNING_GUARD not in SCRIPTS["OPEN_TABS"]


def test_the_guard_is_written_once() -> None:
    assert inspect.getsource(macos).count("is not running then") == 1


@pytest.fixture
def ghostty_not_running(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """`osascript` as the guard makes it answer when Ghostty is not running."""
    scripts: list[str] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        scripts.append(kwargs["input"])
        return subprocess.CompletedProcess(argv, 0, stdout="\n", stderr="")

    monkeypatch.setattr(macos.subprocess, "run", fake_run)
    monkeypatch.setattr(macos.procs, "find_claude_pid", lambda: 1)
    monkeypatch.setattr(macos.sessions, "live", lambda: [_session("api", "/src/api")])
    return scripts


def test_nothing_is_found_when_ghostty_is_not_running(
    ghostty_not_running: list[str],
) -> None:
    backend = macos.MacOSBackend()
    session = _session("api", "/src/api")

    assert backend.layout() == []
    assert backend.terminals() == []
    assert backend.focus(session) is False
    assert backend.close(session) is False
    assert backend.focused_title() is None
    assert backend.caller_window_tabs() is None
    assert backend.focus_caller() is False
    with pytest.raises(Unsupported, match="not running"):
        backend.split("claude", "right")


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(1, ["osascript"], stderr="(-1743)"),
        subprocess.TimeoutExpired(["osascript"], macos.TIMEOUT_SECONDS),
        FileNotFoundError(2, "osascript"),
    ],
)
def test_focus_and_layout_keep_their_word_when_osascript_fails(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(argv: list[str], **kwargs: Any) -> None:
        raise error

    monkeypatch.setattr(macos.subprocess, "run", fail)
    backend = macos.MacOSBackend()

    assert backend.focus(_session("api", "/src/api")) is False
    assert backend.layout() == []
