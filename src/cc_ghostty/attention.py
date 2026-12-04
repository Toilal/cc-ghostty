"""Whether a Claude session waits for its user, and the bell that says so on its tab.

A session is `working`, `waiting` (a question, a permission or a dialog to answer) or
`done` (its turn is over, it waits for a prompt), as Claude Code tells the mod
(`session.state`), which records it here (`cc-ghostty signal`). Ringing its terminal's
bell has Ghostty mark the tab (a 🔔 in its title, and the window's urgency hint:
`bell-features` `title` and `attention`, on by default) until the user visits it.

The sessions waiting or done form the queue of the band (module `waiting`); a session
the user visited is `served` and leaves it until its state changes.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from cc_ghostty import procs, registry

WORKING = "working"
WAITING = "waiting"
DONE = "done"
STATES = (WORKING, WAITING, DONE)

SETTING_ALL = "all"
SETTING_QUESTIONS = "questions"
SETTING_OFF = "off"
SETTINGS = (SETTING_ALL, SETTING_QUESTIONS, SETTING_OFF)

DEFAULT_DELAY_SECONDS = 3.0


@dataclass
class Attention:
    state: str
    at: float = field(default_factory=time.time)
    auto_switch: str = SETTING_ALL
    delay: float = DEFAULT_DELAY_SECONDS
    served: bool = False


def _dir() -> Path:
    return registry.state_dir() / "attention"


def _path(session_id: str) -> Path:
    return _dir() / f"{session_id}.json"


def _save(session_id: str, attention: Attention) -> None:
    path = _path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(asdict(attention)))
    tmp.replace(path)


def record(
    session_id: str,
    state: str,
    auto_switch: str = SETTING_ALL,
    delay: float = DEFAULT_DELAY_SECONDS,
) -> Attention:
    attention = Attention(state, auto_switch=auto_switch, delay=delay)
    _save(session_id, attention)
    return attention


def mark_served(session_id: str, served: bool = True) -> None:
    found = recorded(session_id)
    if found and found.served != served:
        found.served = served
        _save(session_id, found)


def forget(session_id: str) -> None:
    _path(session_id).unlink(missing_ok=True)


def recorded(session_id: str) -> Attention | None:
    """The session's last state, None when it never recorded one (it started before
    the plugin was loaded)."""
    try:
        data = json.loads(_path(session_id).read_text())
        return Attention(
            state=str(data["state"]),
            at=float(data["at"]),
            auto_switch=setting(str(data.get("auto_switch", ""))),
            delay=float(data.get("delay", DEFAULT_DELAY_SECONDS)),
            served=bool(data.get("served", False)),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def all_recorded() -> dict[str, Attention]:
    found = {}
    for path in _dir().glob("*.json"):
        if attention := recorded(path.stem):
            found[path.stem] = attention
    return found


def setting(value: str) -> str:
    """A `notify` or `auto_switch` option's value, `all` when unset or unknown."""
    return value if value in SETTINGS else SETTING_ALL


def applies(state: str, value: str) -> bool:
    """Whether a `notify` or `auto_switch` setting covers a session in `state`."""
    if state == WAITING:
        return value in (SETTING_ALL, SETTING_QUESTIONS)
    return state == DONE and value == SETTING_ALL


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


def signal(
    session_id: str,
    state: str,
    *,
    bell: bool,
    auto_switch: str = SETTING_ALL,
    delay: float = DEFAULT_DELAY_SECONDS,
    claude_pid: int | None = None,
) -> Attention:
    """Record the session's state and, when `bell`, ring its tab: the terminal of
    `claude_pid`, else of the Claude process this one runs under."""
    attention = record(session_id, state, auto_switch, delay)
    if bell and (
        claude_pid or (in_ghostty() and (claude_pid := procs.find_claude_pid()))
    ):
        ring(claude_pid)
    return attention


def prune(max_age_seconds: float) -> None:
    cutoff = time.time() - max_age_seconds
    for path in _dir().glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue
