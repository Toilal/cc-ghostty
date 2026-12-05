"""Run cc-ghostty itself in another process, installed or not (the plugin runs it
from its folder)."""

from __future__ import annotations

import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
SRC = PACKAGE.parent


def argv(*args: str) -> list[str]:
    code = (
        f"import sys; sys.path.insert(0, {str(SRC)!r}); "
        f"from cc_ghostty.cli import main; sys.exit(main({list(args)!r}))"
    )
    return [sys.executable, "-c", code]
