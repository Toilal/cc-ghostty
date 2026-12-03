"""Resolve a session or a command tab given on the command line by name or id."""

from __future__ import annotations

import sys

from cc_ghostty import repos, runs, sessions


def as_session(record: runs.RunRecord) -> sessions.Session:
    """A command tab, seen as a session by the Ghostty backends."""
    root = repos.repo_root(record.cwd)
    return sessions.Session(
        session_id=record.key,
        pid=record.pid or 0,
        cwd=record.cwd,
        name=f"{runs.TITLE_PREFIX.strip()} {record.name}",
        account=None,
        config_dir=None,
        repo=str(root) if root else None,
        ghostty_surface_id=record.ghostty_surface_id,
        in_ghostty=True,
    )


def one_session(query: str) -> sessions.Session | None:
    matches = sessions.find(query)
    if not matches:
        matches = [as_session(r) for r in runs.find(query)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        print(
            f"cc-ghostty: no running session or tab named or with id '{query}'",
            file=sys.stderr,
        )
    else:
        print(f"cc-ghostty: '{query}' matches several sessions:", file=sys.stderr)
        for s in matches:
            print(f"  {s.session_id}  {s.name or '-'}  {s.cwd}", file=sys.stderr)
    return None
