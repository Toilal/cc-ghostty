"""Which repository a path belongs to, worktrees counted with their main repository."""

from __future__ import annotations

import tempfile
from pathlib import Path


def _git_marker(path: Path) -> Path | None:
    for directory in [path, *path.parents]:
        marker = directory / ".git"
        if marker.exists():
            return marker
    return None


def repo_root(path: str | Path) -> Path | None:
    """Root of the main working tree holding `path`, or None outside any repository.

    A linked worktree's `.git` is a file pointing at `<main>/.git/worktrees/<name>`,
    whose `commondir` leads back to the main `.git`.
    """
    start = Path(path).expanduser().resolve()
    marker = _git_marker(start)
    if marker is None:
        return None
    if marker.is_dir():
        return marker.parent
    try:
        gitdir_line = marker.read_text().strip()
    except OSError:
        return marker.parent
    if not gitdir_line.startswith("gitdir:"):
        return marker.parent
    gitdir = (marker.parent / gitdir_line.removeprefix("gitdir:").strip()).resolve()
    try:
        common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
    except OSError:
        return marker.parent
    return common.parent if common.name == ".git" else marker.parent


def temp_dirs() -> list[Path]:
    return [Path(d).resolve() for d in {tempfile.gettempdir(), "/tmp", "/var/tmp"}]


def is_temporary(path: str | Path) -> bool:
    """Whether `path` lies in a temporary directory, as a Claude session's scratchpad
    and what it clones there do."""
    resolved = Path(path).expanduser().resolve()
    return any(resolved.is_relative_to(d) for d in temp_dirs())
