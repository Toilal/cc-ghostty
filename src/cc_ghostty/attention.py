"""Whether a Claude session waits for its user, and the bell that says so on its tab.

A session is `working`, `waiting` (a question or a permission to answer) or `done`
(its turn is over, it waits for a prompt). The hooks and the mod record the last state
of each session. Ringing its terminal's bell has Ghostty mark the tab (a 🔔 in its
title, and the window's urgency hint: `bell-features` `title` and `attention`, on by
default) until the user visits it.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from cc_ghostty import claude, procs, registry

WORKING = "working"
WAITING = "waiting"
DONE = "done"
STATES = (WORKING, WAITING, DONE)

NOTIFY_OPTION = "notify"
NOTIFY_ALL = "all"
NOTIFY_QUESTIONS = "questions"
NOTIFY_OFF = "off"
NOTIFY_CHOICES = (NOTIFY_ALL, NOTIFY_QUESTIONS, NOTIFY_OFF)

# A permission prompt leaves no trace once answered but the conversation going on.
MOVED_ON_GRACE_SECONDS = 2.0


@dataclass
class Attention:
    state: str
    at: float


def _dir() -> Path:
    return registry.state_dir() / "attention"


def _path(session_id: str) -> Path:
    return _dir() / f"{session_id}.json"


def record(session_id: str, state: str) -> None:
    path = _path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"state": state, "at": time.time()}))
    tmp.replace(path)


def forget(session_id: str) -> None:
    _path(session_id).unlink(missing_ok=True)


def recorded(session_id: str) -> Attention | None:
    try:
        data = json.loads(_path(session_id).read_text())
        return Attention(state=str(data["state"]), at=float(data["at"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _moved_on(transcript: Path, since: float) -> bool:
    try:
        if transcript.stat().st_mtime <= since + MOVED_ON_GRACE_SECONDS:
            return False
    except OSError:
        return False
    last = claude.read_activity(transcript).last_active
    return last is not None and last > since + MOVED_ON_GRACE_SECONDS


def state_of(session_id: str, transcript: Path | None) -> Attention | None:
    """The session's state, None when it never recorded one (it started before the
    plugin was loaded)."""
    found = recorded(session_id)
    if (
        found
        and found.state == WAITING
        and transcript
        and _moved_on(transcript, found.at)
    ):
        return Attention(WORKING, found.at)
    return found


def of_session(session_id: str, config_dir: str | None) -> Attention | None:
    """`state_of` a running session, its transcript found through its records."""
    record = registry.get(session_id)
    path = record.transcript_path if record and record.transcript_path else None
    transcript = Path(path) if path else claude.find_transcript(config_dir, session_id)
    return state_of(session_id, transcript)


def notify_setting(options: dict[str, str]) -> str:
    """The `notify` plugin option: which states ring the session's tab."""
    value = options.get(NOTIFY_OPTION, "")
    return value if value in NOTIFY_CHOICES else NOTIFY_ALL


def rings(state: str, notify: str) -> bool:
    if state == WAITING:
        return notify in (NOTIFY_ALL, NOTIFY_QUESTIONS)
    return state == DONE and notify == NOTIFY_ALL


def in_ghostty() -> bool:
    """Whether this process, a hook or the mod's command, runs in a Ghostty tab."""
    return bool(os.environ.get("GHOSTTY_SURFACE_ID")) or (
        os.environ.get("TERM_PROGRAM") == "ghostty"
    )


def ring(claude_pid: int) -> bool:
    """Ring the bell of the terminal the Claude process draws in."""
    tty = procs.tty_of(claude_pid)
    if tty is None:
        return False
    try:
        fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        os.write(fd, b"\a")
    except OSError:
        return False
    finally:
        os.close(fd)
    return True


def signal(session_id: str, state: str, *, bell: bool) -> None:
    """Record the session's state and, when `bell`, ring its tab."""
    record(session_id, state)
    if bell and in_ghostty() and (claude_pid := procs.find_claude_pid()):
        ring(claude_pid)


def is_permission_prompt(hook_input: dict[str, object]) -> bool:
    """A `Notification` hook asking for a permission, not the reminder Claude Code
    sends after a minute without a prompt."""
    if hook_input.get("notification_type") == "permission_prompt":
        return True
    return "permission" in str(hook_input.get("message", "")).lower()


def prune(max_age_seconds: float) -> None:
    cutoff = time.time() - max_age_seconds
    for path in _dir().glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue
