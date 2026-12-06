"""Run cc-ghostty itself in another process, installed or not (the plugin runs it
from its folder)."""

from __future__ import annotations

import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
SRC = PACKAGE.parent


def argv(*args: str) -> list[str]:
    """The command running `cc-ghostty ARGS` with this interpreter and this code.

    Isolated (`-I`): such a process starts in a session's or a tab's directory, and
    `-c` alone would look every module up there first, so a repository's `types.py`
    would stand in for the standard one.
    """
    code = (
        f"import sys; sys.path.insert(0, {str(SRC)!r}); "
        f"from cc_ghostty.cli import main; sys.exit(main({list(args)!r}))"
    )
    return [sys.executable, "-I", "-c", code]
