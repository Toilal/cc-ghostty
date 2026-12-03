from __future__ import annotations

import subprocess
from typing import Any

import pytest

from cc_ghostty.ghostty import macos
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
