from __future__ import annotations

import importlib
import json
import os
import time
from pathlib import Path

import pytest

from cc_ghostty import accounts, claude, dbus, procs, runs, waiting
from cc_ghostty.ghostty import a11y, linux

# Integration tests drive a real Ghostty: opt in with CC_GHOSTTY_INTEGRATION=1.
collect_ignore = [] if os.environ.get("CC_GHOSTTY_INTEGRATION") else ["integration"]


class FakeClock:
    """`time` for the modules that wait: a sleep moves the clock on at once, so a
    wait for a deadline ends without the test waiting."""

    def __init__(self) -> None:
        self.slept = 0.0

    def sleep(self, seconds: float) -> None:
        self.slept += seconds

    def monotonic(self) -> float:
        return time.monotonic() + self.slept

    def time(self) -> float:
        return time.time() + self.slept

    def time_ns(self) -> int:
        return time.time_ns() + int(self.slept * 1e9)


WAITING_MODULES = (
    "cc_ghostty.waiting",
    "cc_ghostty.commands.open_tab",
    "cc_ghostty.commands.settle",
    "cc_ghostty.ghostty.linux",
)


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    clock = FakeClock()
    # By name: a test that drops command modules from sys.modules gets them anew.
    for name in WAITING_MODULES:
        monkeypatch.setattr(importlib.import_module(name), "time", clock)
    return clock


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    for var in (
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_PID",
        "CLAUDE_CODE_ENTRYPOINT",
        "GHOSTTY_SURFACE_ID",
        "CC_GHOSTTY_CONFIG_DIRS",
        "CC_GHOSTTY_SAME_ACCOUNT",
        "CC_GHOSTTY_RUN_ID",
        "DBUS_SESSION_BUS_ADDRESS",
    ):
        monkeypatch.delenv(var, raising=False)
    # The test process runs in a real terminal: never read its tab from /proc, and
    # never depend on which `claude` is installed.
    monkeypatch.setattr(procs, "environ_var", lambda pid, name: None)
    monkeypatch.setattr(claude, "executable", lambda: "claude")
    # Asking the user's shell which account a new terminal picks runs their startup
    # files.
    monkeypatch.setattr(accounts, "new_terminal_config_dir", lambda directory: None)
    # A detached process outliving the test, in a home that goes with it.
    monkeypatch.setattr(runs, "settle_later", lambda: None)
    monkeypatch.setattr(waiting, "ensure_watching", lambda: None)
    monkeypatch.setattr(dbus, "_connections", {})
    monkeypatch.setattr(linux, "_ghostty", None)
    monkeypatch.setattr(a11y, "_address", None)
    monkeypatch.setattr(a11y, "_app", None)
    claude.account_email.cache_clear()
    yield home
    claude.account_email.cache_clear()


def write_transcript(
    config_dir: Path,
    session_id: str,
    cwd: str,
    *,
    title: str | None = None,
    entrypoint: str = "cli",
    mtime: float | None = None,
) -> Path:
    project = config_dir / "projects" / cwd.replace("/", "-")
    project.mkdir(parents=True, exist_ok=True)
    path = project / f"{session_id}.jsonl"
    entries = [
        {"type": "user", "cwd": cwd, "entrypoint": entrypoint, "sessionId": session_id}
    ]
    if title:
        entries.append(
            {"type": "custom-title", "customTitle": title, "sessionId": session_id}
        )
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def write_account(state_file: Path, email: str) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"oauthAccount": {"emailAddress": email}}))
