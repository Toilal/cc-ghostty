"""File modes, for the tests of what writes the state directory."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

OWNER_ONLY_FILES = (0o600, 0o700)


@contextmanager
def umask(mask: int) -> Iterator[None]:
    before = os.umask(mask)
    try:
        yield
    finally:
        os.umask(before)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def open_to_others(root: Path) -> dict[str, str]:
    """The directories (`root` included) and files that are not for their owner
    only, with their modes; and at least one file must be there."""
    found = [root, *root.rglob("*")]
    assert any(path.is_file() for path in found), f"nothing written under {root}"
    return {
        str(path.relative_to(root)): oct(mode(path))
        for path in found
        if mode(path) not in ((0o700,) if path.is_dir() else OWNER_ONLY_FILES)
    }
