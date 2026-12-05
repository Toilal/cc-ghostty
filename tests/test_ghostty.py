from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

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


RECORDER = """#!{python}
import json, os, sys
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]) + "\\n")
"""


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_a_new_window_opens_each_command_intact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name in ("ghostty", "gdbus", "shell"):
        (stubs / name).write_text(RECORDER.format(python=sys.executable))
        (stubs / name).chmod(0o755)
    (stubs / "sleep").write_text("#!/bin/sh\n")
    (stubs / "sleep").chmod(0o755)
    log = tmp_path / "log"
    monkeypatch.setenv("SHELL", str(stubs / "shell"))
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "0x1a")
    commands = [
        "claude --resume s1",
        """echo "it's $HOME" > 'a file'""",
        "npm run dev -- --port=3000 \\$PORT",
    ]
    real_run = subprocess.run
    windows: list[list[str]] = []

    def run(argv: list[str], check: bool = False) -> None:
        windows.append(argv[:4])
        real_run(
            ["bash", argv[4]],
            env={**os.environ, "PATH": f"{stubs}:/usr/bin:/bin", "STUB_LOG": str(log)},
            check=True,
        )

    monkeypatch.setattr(ghostty.subprocess, "run", run)

    ghostty.LinuxBackend().open_tabs(commands, "new-window")

    assert windows == [["ghostty", "+new-window", "-e", "bash"]]
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    shell = str(stubs / "shell")
    present = [c for c in calls if c[0] == "gdbus"]
    assert len(present) == 2
    assert present[0][-2] == "[<uint64 26>]"
    assert [c for c in calls if c[0] != "gdbus"] == [
        ["ghostty", "+new-tab", "-e", shell, "-lc", commands[1]],
        ["ghostty", "+new-tab", "-e", shell, "-lc", commands[2]],
        ["shell", "-lc", commands[0]],
    ]
    assert not list((tmp_path / "state").rglob("restore-*"))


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
