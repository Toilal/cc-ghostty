from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import FrameType

from cc_ghostty import claude, procs, registry, runs, sessions

FOLLOW_INTERVAL_SECONDS = 5.0
# Finding them reads every record cc-ghostty keeps: a tab follows its Claude
# session for hours.
CONFIG_DIRS_REFRESH_SECONDS = 60.0

HISTORY_ENV = "CC_GHOSTTY_HISTORY"
ZDOTDIR_ENV = "CC_GHOSTTY_ZDOTDIR"

# Run as the shell's rc file: the user's own, then the command in the history once
# it is loaded, before the first prompt.
BASHRC = f"""[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"
__cc_ghostty_history() {{
  [ -n "${{{HISTORY_ENV}-}}" ] && history -s "${HISTORY_ENV}"
  unset {HISTORY_ENV}
  PROMPT_COMMAND=${{PROMPT_COMMAND#__cc_ghostty_history;}}
}}
PROMPT_COMMAND="__cc_ghostty_history;${{PROMPT_COMMAND-}}"
"""

# zsh reads its rc files from ZDOTDIR: these relay to the user's.
ZSHENV = f"""__cc_ghostty_zdotdir=$ZDOTDIR
ZDOTDIR=${{{ZDOTDIR_ENV}:-$HOME}}
[[ -f $ZDOTDIR/.zshenv ]] && . $ZDOTDIR/.zshenv
ZDOTDIR=$__cc_ghostty_zdotdir
"""
ZSHRC = f"""ZDOTDIR=${{{ZDOTDIR_ENV}:-$HOME}}
unset {ZDOTDIR_ENV} __cc_ghostty_zdotdir
[[ -f $ZDOTDIR/.zshrc ]] && . $ZDOTDIR/.zshrc
autoload -Uz add-zsh-hook
__cc_ghostty_history() {{
  [[ -n ${HISTORY_ENV} ]] && print -s -- "${HISTORY_ENV}"
  unset {HISTORY_ENV}
  add-zsh-hook -d precmd __cc_ghostty_history
}}
add-zsh-hook precmd __cc_ghostty_history
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


def shell_with_history(shell: str, command: str) -> tuple[list[str], dict[str, str]]:
    """The interactive shell a command's tab becomes, `command` already in its
    history: Up brings it back, to run it again (bash and zsh; another shell as is).
    """
    env = dict(os.environ)
    directory = registry.state_dir() / "shell"
    name = Path(shell).name
    if name == "bash":
        _write(directory / "bashrc", BASHRC)
        env[HISTORY_ENV] = command
        return [shell, "--rcfile", str(directory / "bashrc")], env
    if name == "zsh":
        zdotdir = directory / "zsh"
        _write(zdotdir / ".zshenv", ZSHENV)
        _write(zdotdir / ".zshrc", ZSHRC)
        env[ZDOTDIR_ENV] = env.get("ZDOTDIR", "")
        env["ZDOTDIR"] = str(zdotdir)
        env[HISTORY_ENV] = command
        return [shell], env
    return [shell], env


def _claude_session(
    child_pid: int, config_dirs: list[str | None] | None = None
) -> claude.LiveSession | None:
    """The Claude session running under the tab's shell, if any."""
    if config_dirs is None:
        config_dirs = sessions.known_config_dirs()
    with procs.snapshot():
        for live in claude.live_sessions(config_dirs):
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
    config_dirs: list[str | None] = []
    found_at = float("-inf")
    while child.poll() is None:
        if time.time() - found_at >= CONFIG_DIRS_REFRESH_SECONDS:
            config_dirs, found_at = sessions.known_config_dirs(), time.time()
        session = _claude_session(child.pid, config_dirs)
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
    # output, or Claude's error, can still be read, and the command run again.
    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, signal.SIG_DFL)
    if record.kind == "command":
        argv, env = shell_with_history(shell, record.command)
        os.execvpe(shell, argv, env)
    os.execvp(shell, [shell])
    return 0  # never reached: execvp replaces the process
