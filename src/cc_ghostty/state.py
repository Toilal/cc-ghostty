"""The files cc-ghostty keeps its state in, written whole or not at all.

Every write goes to a temporary file of its own beside the target, then replaces it:
a reader never sees half a file, and two processes writing one file both succeed.
Writes, and the read-modify-writes of `update`, hold the lock of their directory
(`<directory>/.lock`), waited for LOCK_SECONDS at most: past that they go on
unlocked, since a hook must not hang and the launcher's signal handler may interrupt
its own write. Content that cannot be read is noted in `rejected.log`, once per file
and version, and read as absent.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from cc_ghostty import locks

LOCK_NAME = ".lock"
# Its own: a file found unreadable under its directory's lock may lie in the state
# directory itself.
REJECTED_LOCK_NAME = ".rejected.lock"
LOCK_SECONDS = 2.0
# A write holds the lock for well under a millisecond: waiters try again often.
LOCK_POLL_SECONDS = 0.01
REJECTED_KEPT = 200
_ID = re.compile(r"[A-Za-z0-9_-]+")


class InvalidId(ValueError):
    """An id that cannot name a record's file."""


def state_dir() -> Path:
    if base := os.environ.get("XDG_STATE_HOME"):
        return Path(base) / "cc-ghostty"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "cc-ghostty"
    return Path.home() / ".local" / "state" / "cc-ghostty"


def rejected_log() -> Path:
    return state_dir() / "rejected.log"


def is_id(value: object) -> bool:
    """Whether `value` may name a record's file: letters, digits, `-` and `_` only,
    as the ids of Claude Code's sessions and of cc-ghostty's tabs are. An id given
    on the command line, or read from a file, could otherwise name a file anywhere.
    """
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def record_path(directory: Path, record_id: str) -> Path:
    """The file of the record `record_id` among those of `directory`."""
    if not is_id(record_id):
        raise InvalidId(f"not an id: {record_id!r}")
    return directory / f"{record_id}.json"


@contextmanager
def _locked(directory: Path, name: str = LOCK_NAME) -> Iterator[None]:
    with ExitStack() as stack:
        with suppress(locks.Held):
            stack.enter_context(
                locks.exclusive(directory / name, LOCK_SECONDS, LOCK_POLL_SECONDS)
            )
        yield


def _replace(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _locked(path.parent):
        _replace(path, text)


def write_json(path: Path, data: object, *, indent: int | None = None) -> None:
    write_text(path, json.dumps(data, indent=indent))


def read_json(path: Path) -> Any:
    """The file's content, None when it is absent or cannot be read."""
    try:
        text = path.read_text()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        rejected(path, f"unreadable: {error}")
        return None
    try:
        return json.loads(text)
    except ValueError as error:
        rejected(path, f"not JSON: {error}")
        return None


def update(
    path: Path, change: Callable[[Any], Any], *, indent: int | None = None
) -> Any:
    """Read the file (None when absent), and write what `change` makes of it, under
    one lock; `change` returning None leaves the file as it is. What the file holds
    afterwards."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _locked(path.parent):
        current = read_json(path)
        changed = change(current)
        if changed is None:
            return current
        _replace(path, json.dumps(changed, indent=indent))
        return changed


def rejected(path: Path, why: str) -> None:
    """Note in `rejected.log` that a file's content was set aside, once per version
    of the file."""
    try:
        version = path.stat().st_mtime_ns
    except OSError:
        version = 0
    key = f" {path} @{version}:"
    log = rejected_log()
    with suppress(OSError):
        log.parent.mkdir(parents=True, exist_ok=True)
        with _locked(log.parent, REJECTED_LOCK_NAME):
            try:
                lines = log.read_text().splitlines()
            except FileNotFoundError:
                lines = []
            if any(key in line for line in lines):
                return
            lines.append(f"{datetime.now():%Y-%m-%d %H:%M:%S}{key} {why}")
            _replace(log, "\n".join(lines[-REJECTED_KEPT:]) + "\n")
