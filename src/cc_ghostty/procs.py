"""Process helpers: `/proc` on Linux, `ps` elsewhere (macOS)."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")
LINUX = sys.platform.startswith("linux")


@dataclass(frozen=True)
class ProcInfo:
    parent: int
    comm: str
    start: str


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


def _ps(pid: int, *columns: str) -> str | None:
    try:
        done = subprocess.run(
            ["ps", "-ww", "-p", str(pid), "-o", ",".join(f"{c}=" for c in columns)],
            capture_output=True,
            text=True,
            timeout=5,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = done.stdout.strip()
    return out if done.returncode == 0 and out else None


def _ps_info(pid: int) -> ProcInfo | None:
    # `lstart` has spaces (e.g. "Wed Dec  2 11:26:49 2026") and `comm` may too:
    # ask for them one at a time.
    parent = _ps(pid, "ppid")
    start = _ps(pid, "lstart")
    comm = _ps(pid, "comm")
    if parent is None or start is None or comm is None:
        return None
    return ProcInfo(
        parent=int(parent), comm=Path(comm).name, start=" ".join(start.split())
    )


def info(pid: int) -> ProcInfo | None:
    return _linux_info(pid) if LINUX else _ps_info(pid)


def proc_start(pid: int) -> str | None:
    """Start time of a process, to tell a live pid from a recycled one."""
    found = info(pid)
    return found.start if found else None


def is_alive(pid: int, start: str | None) -> bool:
    current = proc_start(pid)
    return current is not None and (start is None or current == start)


def is_alive_per_claude(pid: int, claude_proc_start: str | None) -> bool:
    """Liveness of a session listed by Claude Code, whose `procStart` is the kernel
    start time on Linux (as `proc_start`) and not comparable elsewhere."""
    return is_alive(pid, claude_proc_start if LINUX else None)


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


def _ps_environ_var(pid: int, name: str) -> str | None:
    # macOS `ps -E` appends the environment to the command line: best effort, a
    # value holding spaces is cut at the first one.
    line = _ps_e(pid)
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
