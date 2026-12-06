"""Process helpers: `/proc` on Linux, `ps` elsewhere (macOS)."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

PROC = Path("/proc")
LINUX = sys.platform.startswith("linux")
# `etime` counts whole seconds, and Claude Code writes its entry once started.
START_TOLERANCE_SECONDS = 10.0


@dataclass(frozen=True)
class ProcInfo:
    parent: int
    comm: str
    start: str
    # Off Linux: when the process started, from its elapsed time, to the second.
    started_at: float | None = field(default=None, compare=False)


def _linux_info(pid: int) -> ProcInfo | None:
    try:
        stat = (PROC / str(pid) / "stat").read_text()
        comm = (PROC / str(pid) / "comm").read_text().strip()
    except OSError:
        return None
    # The command name (field 2) may contain spaces or parentheses:
    # split after its last ')'.
    fields = stat.rsplit(")", 1)[1].split()
    return ProcInfo(parent=int(fields[1]), comm=comm, start=fields[19])


def _run_ps(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["ps", *args],
            capture_output=True,
            text=True,
            timeout=5,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = done.stdout.strip()
    return out if done.returncode == 0 and out else None


def _columns(*names: str) -> str:
    return ",".join(f"{name}=" for name in names)


def _ps(pid: int, *columns: str) -> str | None:
    return _run_ps("-ww", "-p", str(pid), "-o", _columns(*columns))


def etime_seconds(value: str) -> int | None:
    """`ps`'s elapsed time, `[[dd-]hh:]mm:ss`, in seconds."""
    days, _, clock = value.rpartition("-")
    parts = clock.split(":")
    if not 2 <= len(parts) <= 3 or (days and len(parts) != 3):
        return None
    if not all(part.isdigit() for part in parts) or (days and not days.isdigit()):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds + int(days or 0) * 86400


# `etime` has no space, `lstart` five words ("Wed Dec  2 11:26:49 2026" under
# LC_ALL=C), and `comm`, last, is the executable's path, its spaces kept.
INFO_COLUMNS = ("ppid", "etime", "lstart", "comm")
INFO_FIELDS = 8


def _parse_info(fields: list[str], now: float) -> ProcInfo | None:
    if len(fields) != INFO_FIELDS or not fields[0].isdigit():
        return None
    age = etime_seconds(fields[1])
    return ProcInfo(
        parent=int(fields[0]),
        comm=Path(fields[7]).name,
        start=" ".join(fields[2:7]),
        started_at=None if age is None else now - age,
    )


def _ps_info(pid: int) -> ProcInfo | None:
    line = _ps(pid, *INFO_COLUMNS)
    if line is None:
        return None
    return _parse_info(line.split(None, INFO_FIELDS - 1), time.time())


def _ps_table() -> dict[int, ProcInfo] | None:
    out = _run_ps("-axww", "-o", _columns("pid", *INFO_COLUMNS))
    if out is None:
        return None
    now = time.time()
    table = {}
    for line in out.splitlines():
        fields = line.split(None, INFO_FIELDS)
        found = _parse_info(fields[1:], now)
        if found is not None and fields[0].isdigit():
            table[int(fields[0])] = found
    # `ps` lists itself at least: an empty table is one it failed to read, which
    # must not call every process dead.
    return table or None


class _Snapshot(threading.local):
    active = False
    table: dict[int, ProcInfo] | None = None


_snapshot = _Snapshot()


@contextlib.contextmanager
def snapshot() -> Iterator[None]:
    """Within it, off Linux, `info` answers from one `ps` table of every process,
    taken on entry, a pid missing from it being dead; if `ps` fails, per pid. For
    one poll: liveness answers must not age."""
    if LINUX or _snapshot.active:
        yield
        return
    _snapshot.active, _snapshot.table = True, _ps_table()
    try:
        yield
    finally:
        _snapshot.active, _snapshot.table = False, None


def info(pid: int) -> ProcInfo | None:
    if LINUX:
        return _linux_info(pid)
    if _snapshot.table is not None:
        return _snapshot.table.get(pid)
    return _ps_info(pid)


def proc_start(pid: int) -> str | None:
    """Start time of a process, to tell a live pid from a recycled one."""
    found = info(pid)
    return found.start if found else None


def is_alive(pid: int, start: str | None) -> bool:
    current = proc_start(pid)
    return current is not None and (start is None or current == start)


def is_alive_per_claude(
    pid: int, claude_proc_start: str | None, written_at: float
) -> bool:
    """Liveness of a session listed by Claude Code in an entry last written at
    `written_at`. Its `procStart` is the kernel start time on Linux (as
    `proc_start`), not comparable elsewhere: there, a process started after the
    entry was written did not write it, it got the pid of a dead session."""
    if LINUX:
        return is_alive(pid, claude_proc_start)
    found = info(pid)
    return (
        found is not None
        and found.started_at is not None
        and found.started_at <= written_at + START_TOLERANCE_SECONDS
    )


def _parent_pid(pid: int) -> int | None:
    found = info(pid)
    return found.parent if found else None


def _comm(pid: int) -> str:
    found = info(pid)
    return found.comm if found else ""


def find_claude_pid() -> int | None:
    env_pid = os.environ.get("CLAUDE_PID")
    if env_pid and env_pid.isdigit():
        return int(env_pid)
    pid: int | None = os.getppid()
    while pid is not None and pid > 1:
        if _comm(pid) == "claude":
            return pid
        pid = _parent_pid(pid)
    return None


ENVIRONMENTS_KEPT = 256
_environments: dict[tuple[int, str], str] = {}


def _environment(pid: int) -> str | None:
    """`ps -E`'s line for a process: the environment it started with, which never
    changes. Within a snapshot, which tells the process's start for free, it is
    asked once per process (pid and start) and kept."""
    if _snapshot.table is None:
        return _ps_e(pid)
    found = _snapshot.table.get(pid)
    if found is None:
        return None
    key = (pid, found.start)
    line = _environments.get(key)
    if line is None:
        line = _ps_e(pid)
        if line is None:
            return None
        if len(_environments) >= ENVIRONMENTS_KEPT:
            _environments.clear()
        _environments[key] = line
    return line


def _ps_environ_var(pid: int, name: str) -> str | None:
    # macOS `ps -E` appends the environment to the command line: best effort, a
    # value holding spaces is cut at the first one.
    line = _environment(pid)
    if line is None:
        return None
    prefix = f"{name}="
    for word in line.split(" "):
        if word.startswith(prefix):
            return word[len(prefix) :]
    return None


def _ps_e(pid: int) -> str | None:
    try:
        done = subprocess.run(
            ["ps", "-E", "-ww", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def environ_var(pid: int, name: str) -> str | None:
    if not LINUX:
        return _ps_environ_var(pid, name)
    try:
        raw = (PROC / str(pid) / "environ").read_bytes()
    except OSError:
        return None
    prefix = f"{name}=".encode()
    for item in raw.split(b"\0"):
        if item.startswith(prefix):
            return item[len(prefix) :].decode(errors="replace")
    return None


def commands_ending(text: str) -> list[int]:
    """The user's other processes whose command line ends with `text`."""
    lines: dict[int, str] = {}
    if LINUX:
        for entry in PROC.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid != os.getuid():
                    continue
                raw = (entry / "cmdline").read_bytes()
            except OSError:
                continue
            lines[int(entry.name)] = raw.replace(b"\0", b" ").decode(errors="replace")
    else:
        for line in (_run_ps("-xww", "-o", _columns("pid", "command")) or "").split(
            "\n"
        ):
            pid, _, command = line.strip().partition(" ")
            if pid.isdigit():
                lines[int(pid)] = command
    return [
        pid
        for pid, line in lines.items()
        if line.rstrip().endswith(text) and pid != os.getpid()
    ]


def terminal_of(pid: int, terminal: str = "ghostty") -> tuple[int, str] | None:
    """The terminal emulator `pid` runs under: its pid and start time."""
    parent = _parent_pid(pid)
    while parent is not None and parent > 1:
        found = info(parent)
        if found is None:
            return None
        if found.comm.lower() == terminal:
            return parent, found.start
        parent = found.parent
    return None


def tab_processes(pid: int, terminal: str = "ghostty") -> list[int]:
    """Processes between `pid` and its terminal emulator, nearest first.

    Empty when `pid` does not run under `terminal`. The last one is the tab's own
    process: the terminal closes the tab once it exits.
    """
    chain: list[int] = []
    parent = _parent_pid(pid)
    while parent is not None and parent > 1:
        if _comm(parent).lower() == terminal:
            return chain
        chain.append(parent)
        parent = _parent_pid(parent)
    return []


def tty_of(pid: int) -> str | None:
    """The terminal device a process reads and writes (`/dev/pts/N`, `/dev/ttysN`)."""
    if LINUX:
        for fd in (0, 1, 2):
            try:
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if target.startswith(("/dev/pts/", "/dev/tty")):
                return target
        return None
    name = _ps(pid, "tty")
    if not name or name.strip("?") == "":
        return None
    return name if name.startswith("/dev/") else f"/dev/{name}"
