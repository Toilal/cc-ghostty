from __future__ import annotations

import pytest

from cc_ghostty.ghostty import linux as ghostty
from cc_ghostty.sessions import Session


def test_bootstrap_focuses_once_then_opens_siblings_and_execs_first(monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/bash")

    script = ghostty.bootstrap_script(["first", "second", "third"]).splitlines()

    present = ghostty.present_surface_command()
    tab_lines = [
        i for i, line in enumerate(script) if line.startswith("ghostty +new-tab")
    ]
    assert len(tab_lines) == 2
    assert script.index(present) < tab_lines[0]
    assert not any(present == script[i + 1] for i in tab_lines), (
        "re-focusing hides new tabs"
    )
    assert script[tab_lines[0]].endswith("/bin/bash -lc second")
    assert script[-1] == "exec /bin/bash -lc first"


def test_bootstrap_signals_once_siblings_are_open(monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", "/bin/bash")
    done = tmp_path / "w.done"

    script = ghostty.bootstrap_script(["first", "second"], done).splitlines()

    assert script.index(f": > {done}") > max(
        i for i, line in enumerate(script) if line.startswith("ghostty +new-tab")
    )
    assert script[-1] == "exec /bin/bash -lc first"


def _windows(*tabs: list[str]) -> list[dict[str, object]]:
    return [{"title": t[0] if t else "", "active": False, "tabs": t} for t in tabs]


def _caller(monkeypatch, name: str | None) -> None:
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "0x10")
    caller = Session("s", 1, "/src", name, None, None, "/src", "0x10")
    monkeypatch.setattr(ghostty.sessions, "live", lambda: [caller])


@pytest.mark.parametrize(
    ("windows", "expected"),
    [
        ([{"title": "✳ api", "active": True, "tabs": []}], 1),
        (_windows(["✳ web", "✳ db"], ["◐ api"]), 1),
        (_windows(["✳ web"], ["✳ db", "◐ api", "~"]), 3),
        (_windows(["✳ api"], ["✳ api", "~"]), None),
        (_windows(["✳ web"], ["✳ db"]), None),
        (None, None),
    ],
)
def test_caller_window_tabs_finds_the_callers_window(monkeypatch, windows, expected):
    _caller(monkeypatch, "api")
    monkeypatch.setattr(ghostty, "accessible_windows", lambda: windows)

    assert ghostty.LinuxBackend().caller_window_tabs() == expected


def test_caller_window_tabs_outside_ghostty(monkeypatch):
    monkeypatch.setattr(ghostty.procs, "find_claude_pid", lambda: None)
    monkeypatch.setattr(ghostty, "accessible_windows", lambda: _windows(["✳ api"]))

    assert ghostty.LinuxBackend().caller_window_tabs() is None


def test_a_tab_opens_in_the_caller_s_window(monkeypatch):
    _caller(monkeypatch, "api")
    calls: list[str] = []
    monkeypatch.setattr(
        ghostty, "_gdbus_activate", lambda path, action, *args: calls.append(action)
    )
    monkeypatch.setattr(
        ghostty.subprocess, "run", lambda argv, **kwargs: calls.append(argv[1])
    )
    monkeypatch.setattr(ghostty.time, "sleep", lambda seconds: None)

    ghostty.LinuxBackend().open_tabs(["first", "second"], "current-window")

    assert calls == ["present-surface", "+new-tab", "+new-tab"]
