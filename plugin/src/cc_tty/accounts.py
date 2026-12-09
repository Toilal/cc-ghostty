"""The Claude account a new terminal would start `claude` on, in a given directory.

Account switchers set CLAUDE_CONFIG_DIR in ways a tab's non-interactive shell never
runs: a shell hook (claude-switch's `claude-acc init`, a `chpwd` function), direnv's
`.envrc`, the shell's startup files. A tab started for a new session asks the shell a
new terminal would run instead, then pins what it said.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from functools import cache
from pathlib import Path

PROBE_TIMEOUT = 10.0
MARKER = "--cc-tty--"
# What `printenv` prints after the marker: startup files may print before it.
PROBE = f"echo {MARKER}; printenv CLAUDE_CONFIG_DIR"


def _probe_env() -> dict[str, str]:
    """This environment without Claude's own: a new terminal does not inherit it."""
    return {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CLAUDE", "CC_TTY", "DIRENV_"))
    }


def _after_marker(argv: list[str], directory: Path) -> str | None:
    try:
        done = subprocess.run(
            argv,
            cwd=directory,
            env=_probe_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT,
            # An interactive shell sharing the session's terminal takes it, or stops
            # the session's job (SIGTTIN) when another probe holds it: none gets one.
            start_new_session=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    _, found, value = done.stdout.rpartition(MARKER)
    if not found:
        return None
    return value.strip() or None


def _from_direnv(directory: Path) -> str | None:
    """What the directory's `.envrc` sets, when direnv is installed and allows it:
    direnv loads it from the prompt hook, which a shell started for one command
    skips."""
    if shutil.which("direnv") is None:
        return None
    return _after_marker(
        ["direnv", "exec", str(directory), "sh", "-c", PROBE], directory
    )


def _from_shell(directory: Path) -> str | None:
    """What the user's interactive shell sets on starting in the directory."""
    shell = os.environ.get("SHELL") or "/bin/sh"
    return _after_marker([shell, "-i", "-c", PROBE], directory)


@cache
def new_terminal_config_dir(directory: Path) -> str | None:
    """The CLAUDE_CONFIG_DIR a terminal opened in `directory` would have, None for
    none (the default account, or a switcher that swaps the default's credentials)
    or when the shell cannot tell."""
    return _from_direnv(directory) or _from_shell(directory)
