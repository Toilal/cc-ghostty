from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cc_ghostty import accounts, claude, procs, runs

# Integration tests drive a real Ghostty: opt in with CC_GHOSTTY_INTEGRATION=1.
collect_ignore = [] if os.environ.get("CC_GHOSTTY_INTEGRATION") else ["integration"]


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
