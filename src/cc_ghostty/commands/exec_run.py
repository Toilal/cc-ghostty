from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from types import FrameType

from cc_ghostty import claude, procs, runs, sessions

FOLLOW_INTERVAL_SECONDS = 2.0


def _claude_session(child_pid: int) -> claude.LiveSession | None:
    """The Claude session running under the tab's shell, if any."""
    for live in claude.live_sessions(sessions.known_config_dirs()):
        pid: int | None = live.pid
        while pid is not None and pid > 1:
            if pid == child_pid:
                return live
            found = procs.info(pid)
            pid = found.parent if found else None
    return None


def _leave_to_the_command(signum: int, frame: FrameType | None) -> None:
    del signum, frame


def _follow_claude(record: runs.RunRecord, child: subprocess.Popen[bytes]) -> None:
    """Keep the record on the session running in the tab (its id changes on
    `/clear`)."""
    while child.poll() is None:
        session = _claude_session(child.pid)
        current = record.reload()
        if current.end_reason is not None:
            return
        if session is not None:
            if (current.session_id, current.config_dir) != (
                session.session_id,
                session.config_dir,
            ):
                current.session_id = session.session_id
                current.config_dir = session.config_dir
                current.save()
        time.sleep(FOLLOW_INTERVAL_SECONDS)


def run(args: argparse.Namespace) -> int:
    record = runs.get(args.run_id)
    if record is None:
        print(f"cc-ghostty: no run {args.run_id}", file=sys.stderr)
        return 1
    started: list[subprocess.Popen[bytes]] = []

    def interrupted(signum: int, frame: FrameType | None) -> None:
        del frame
        current = record.reload()
        if current.end_reason is None:
            current.ended_at, current.end_reason = time.time(), runs.INTERRUPTED
            current.save()
            runs.settle_later()
        for child in started:
            child.send_signal(signum)
        sys.exit(128 + signum)

    # Before the record says the tab runs: a signal from then on is recorded.
    for signum in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(signum, interrupted)
    # Ctrl-C is for the command, in the same process group. Caught rather than
    # ignored: an ignored signal stays ignored in the command, across exec.
    signal.signal(signal.SIGINT, _leave_to_the_command)
    record.pid = os.getpid()
    record.proc_start = procs.proc_start(record.pid)
    record.ghostty_surface_id = os.environ.get("GHOSTTY_SURFACE_ID")
    ghostty = procs.terminal_of(record.pid)
    record.ghostty_pid, record.ghostty_start = ghostty or (None, None)
    record.ended_at = record.end_reason = None
    record.save()

    sys.stdout.write(f"\033]2;{runs.TITLE_PREFIX}{record.name}\a")
    sys.stdout.flush()
    shell = os.environ.get("SHELL") or "/bin/bash"
    try:
        os.chdir(record.cwd)
    except OSError as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    child = subprocess.Popen(
        [shell, "-lc", record.command],
        env={**os.environ, runs.RUN_ID_ENV: record.run_id},
    )
    started.append(child)

    if record.kind == "claude":
        threading.Thread(
            target=_follow_claude, args=(record, child), daemon=True
        ).start()
    code = child.wait()
    current = record.reload()
    if current.end_reason is None:
        current.ended_at, current.end_reason = time.time(), runs.EXITED
        current.save()
    if record.kind == "claude" and code == 0:
        # Claude was quit (`/exit`): its tab goes with it.
        return 0
    # Over, nothing left to restore: the tab becomes a plain shell, so a command's
    # output, or Claude's error, can still be read.
    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, signal.SIG_DFL)
    os.execvp(shell, [shell])
    return 0  # never reached: execvp replaces the process
