"""The files cc-ghostty keeps its state in, written whole or not at all.

Every write goes to a temporary file of its own beside the target, then replaces it:
a reader never sees half a file, and two processes writing one file both succeed.
The state directory, the directories under it and their files are for their owner
only, whatever the umask: some are run (a tab's record, a pane's script) or included
by Ghostty (the pane config).
Writes, and the read-modify-writes of `update`, hold the lock of their directory
(`<directory>/.lock`), waited for LOCK_SECONDS at most: past that they go on
unlocked, since a hook must not hang and the launcher's signal handler may interrupt
its own write. Content that cannot be read is noted in `rejected.log`, once per file
and version, and read as absent.
Every installed version of cc-ghostty shares the directory: a record keeps the keys
its version has no field for (`OTHER`) and writes them back, so that an earlier
version changing a record leaves what a later one stored in it.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import asdict, fields
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import IO, Any

from cc_ghostty import locks

LOCK_NAME = ".lock"
# Its own: a file found unreadable under its directory's lock may lie in the state
# directory itself.
REJECTED_LOCK_NAME = ".rejected.lock"
LOCK_SECONDS = 2.0
# A write holds the lock for well under a millisecond: waiters try again often.
LOCK_POLL_SECONDS = 0.01
REJECTED_KEPT = 200
DIR_MODE = 0o700
FILE_MODE = 0o600
SCRIPT_MODE = 0o700
_ID = re.compile(r"[A-Za-z0-9_-]+")
# The field of a record holding the keys of its file that it has no field for.
OTHER = "other"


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


def make_dir(directory: Path) -> None:
    """Create `directory` and its missing parents. The state directory and those
    under it are made for their owner only, and brought back to it when found open
    to others (an earlier version made them as the umask said)."""
    root = state_dir()
    try:
        below = directory.relative_to(root).parts
    except ValueError:
        directory.mkdir(parents=True, exist_ok=True)
        return
    private = [root]
    for part in below:
        private.append(private[-1] / part)
    for path in private:
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            path.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)
            continue
        if mode & 0o077:
            with suppress(PermissionError):
                path.chmod(DIR_MODE)


def open_append(path: Path) -> IO[str]:
    """Open a file of the state directory to add to it, creating it, for its owner
    only, when it is missing."""
    make_dir(path.parent)
    return open(path, "a", opener=partial(os.open, mode=FILE_MODE))


def touch(path: Path) -> None:
    """Create the file, or mark it as changed now."""
    with open_append(path):
        os.utime(path)


@contextmanager
def _locked(directory: Path, name: str = LOCK_NAME) -> Iterator[None]:
    with ExitStack() as stack:
        with suppress(locks.Held):
            stack.enter_context(
                locks.exclusive(directory / name, LOCK_SECONDS, LOCK_POLL_SECONDS)
            )
        yield


def _replace(path: Path, text: str, mode: int = FILE_MODE) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            # `mkstemp` makes the file for its owner only.
            if mode != FILE_MODE:
                os.fchmod(handle.fileno(), mode)
        os.replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def write_text(path: Path, text: str, *, mode: int = FILE_MODE) -> None:
    make_dir(path.parent)
    with _locked(path.parent):
        _replace(path, text, mode)


def write_json(path: Path, data: object, *, indent: int | None = None) -> None:
    write_text(path, json.dumps(data, indent=indent))


def read_json(path: Path) -> Any:
    """The file's content, None when it is absent or cannot be read."""
    try:
        text = path.read_text()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, UnicodeDecodeError) as error:
        rejected(path, f"unreadable: {error}")
        return None
    try:
        return json.loads(text)
    except ValueError as error:
        rejected(path, f"not JSON: {error}")
        return None


def other_keys(kind: type[Any], data: dict[str, Any]) -> dict[str, Any]:
    """What `data`, a record's content, holds that the dataclass `kind` has no field
    for."""
    known = {f.name for f in fields(kind)} - {OTHER}
    return {key: value for key, value in data.items() if key not in known}


def record_arguments(kind: type[Any], data: dict[str, Any]) -> dict[str, Any]:
    """`data`, a record's content, as the arguments of the dataclass `kind`: its
    fields, and under `OTHER` the keys it has no field for."""
    other = other_keys(kind, data)
    return {**{k: v for k, v in data.items() if k not in other}, OTHER: other}


def as_data(record: Any) -> dict[str, Any]:
    """A record's content as its file holds it: its fields, and beside them the
    keys it kept under `OTHER`."""
    data = asdict(record)
    other = data.pop(OTHER)
    return {**data, **other}


def drop_unreadable(
    directory: Path, load: Callable[[Path], object | None], cutoff: float
) -> None:
    """Remove the records of `directory` that `load` cannot read and that were last
    written before `cutoff`: none of them will ever tell when it ended."""
    for path in directory.glob("*.json"):
        with suppress(OSError):
            if path.stat().st_mtime < cutoff and load(path) is None:
                path.unlink()


def update(
    path: Path, change: Callable[[Any], Any], *, indent: int | None = None
) -> Any:
    """Read the file (None when absent), and write what `change` makes of it, under
    one lock; `change` returning None leaves the file as it is. What the file holds
    afterwards."""
    make_dir(path.parent)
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
        make_dir(log.parent)
        with _locked(log.parent, REJECTED_LOCK_NAME):
            try:
                lines = log.read_text(errors="replace").splitlines()
            except FileNotFoundError:
                lines = []
            if any(key in line for line in lines):
                return
            lines.append(f"{datetime.now():%Y-%m-%d %H:%M:%S}{key} {why}")
            _replace(log, "\n".join(lines[-REJECTED_KEPT:]) + "\n")
