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

from cc_ghostty import claude, procs, registry, runs, sessions, state

FOLLOW_INTERVAL_SECONDS = 5.0

HISTORY_ENV = "CC_GHOSTTY_HISTORY"
ZDOTDIR_ENV = "CC_GHOSTTY_ZDOTDIR"
COMMAND_ENV = "CC_GHOSTTY_COMMAND"

# The login shells that parse a line quoted by `shlex` as sh does.
SH_LIKE_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
# What any other login shell runs: no shell expands inside single quotes, so each
# reads it the same, and sh takes the command line from the environment.
RELAY = f"""exec /bin/sh -c 'line=${COMMAND_ENV}; unset {COMMAND_ENV}; eval "$line"'"""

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
    if not path.exists() or path.read_text() != text:
        state.write_text(path, text)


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


def command_argv(shell: str, command: str) -> tuple[list[str], dict[str, str]]:
    """The login shell running `command`, with what it needs in its environment.

    The login shell gives the tab its environment, but `command` is quoted for sh:
    fish, for one, ends a quoted word elsewhere when a backslash stands before a
    quote, and would run part of an argument as commands. A shell that is not
    sh-like gets the line in its environment and hands it to sh.
    """
    if Path(shell).name in SH_LIKE_SHELLS:
        return [shell, "-lc", command], {}
    return [shell, "-lc", RELAY], {COMMAND_ENV: command}


def title_sequence(name: str) -> str:
    """What titles the tab `▶ <name>`, with no control character but its own."""
    return f"\033]2;{runs.TITLE_PREFIX}{runs.clean_name(str(name))}\a"


def _depth_below(pid: int, ancestor: int) -> int | None:
    """How many processes down from `ancestor` `pid` runs, None when it does not
    descend from it."""
    depth = 0
    current: int | None = pid
    while current is not None and current > 1:
        if current == ancestor:
            return depth
        found = procs.info(current)
        current = found.parent if found else None
        depth += 1
    return None


def _claude_session(child_pid: int) -> claude.LiveSession | None:
    """The interactive Claude session running under the tab's shell, if any: the
    nearest to it, the tab's own, when that one runs another `claude` (from Bash,
    a script)."""
    below: list[tuple[int, int, claude.LiveSession]] = []
    with procs.snapshot():
        for live in claude.live_sessions(sessions.known_config_dirs()):
            if not live.interactive:
                continue
            depth = _depth_below(live.pid, child_pid)
            if depth is not None:
                below.append((depth, live.pid, live))
    return min(below, key=lambda found: found[:2])[2] if below else None


def _leave_to_the_command(signum: int, frame: FrameType | None) -> None:
    del signum, frame


def _follow_claude(record: runs.RunRecord, child: subprocess.Popen[bytes]) -> None:
    """Keep the record on the session running in the tab (its id changes on
    `/clear`), and without the tab's first prompt once that session has taken
    it."""
    awaits_prompt = record.prompt is not None
    while child.poll() is None:
        session = _claude_session(child.pid)
        if session is not None:
            followed = runs.follow(
                record.run_id,
                session.session_id,
                session.config_dir,
                awaits_prompt
                and claude.has_taken_a_prompt(session.config_dir, session.session_id),
            )
            if followed is None or followed.end_reason is not None:
                return
            awaits_prompt = followed.prompt is not None
        time.sleep(FOLLOW_INTERVAL_SECONDS)


def _no_run(run_id: str) -> int:
    print(f"cc-ghostty: no run {run_id}", file=sys.stderr)
    return 1


def run(args: argparse.Namespace) -> int:
    run_id = args.run_id
    if runs.get(run_id) is None:
        return _no_run(run_id)
    started: list[subprocess.Popen[bytes]] = []

    def interrupted(signum: int, frame: FrameType | None) -> None:
        del frame
        if runs.end(run_id, runs.INTERRUPTED):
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
    pid = os.getpid()
    proc_start, ghostty = procs.proc_start(pid), procs.terminal_of(pid)

    def started_here(record: runs.RunRecord) -> bool:
        record.pid, record.proc_start = pid, proc_start
        record.ghostty_surface_id = os.environ.get("GHOSTTY_SURFACE_ID")
        record.ghostty_pid, record.ghostty_start = ghostty or (None, None)
        record.ended_at = record.end_reason = None
        return True

    record = runs.update(run_id, started_here)
    if record is None:
        return _no_run(run_id)

    sys.stdout.write(title_sequence(record.name))
    sys.stdout.flush()
    shell = os.environ.get("SHELL") or "/bin/bash"
    try:
        os.chdir(record.cwd)
    except OSError as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    argv, relayed = command_argv(shell, record.command_line)
    child = subprocess.Popen(
        argv, env={**os.environ, **runs.command_env(record), **relayed}
    )
    started.append(child)

    if record.kind == "claude":
        threading.Thread(
            target=_follow_claude, args=(record, child), daemon=True
        ).start()
    code = child.wait()
    runs.end(run_id, runs.EXITED)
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
