from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from cc_ghostty import delegate, procs, repos, runs, sessions


def is_default_name(name: str, cwd: str) -> bool:
    """Whether `name` is the one Claude Code gives a session by itself: its
    directory's name and a short hex suffix (`myapp-03`, `myapp-4c`)."""
    return re.fullmatch(rf"{re.escape(Path(cwd).name)}-[0-9a-f]+", name) is not None


def _in_a_tab_cc_ghostty_opened(claude_pid: int | None) -> bool:
    if os.environ.get(runs.RUN_ID_ENV):
        return True
    return bool(claude_pid and procs.environ_var(claude_pid, runs.RUN_ID_ENV))


def suggested_name(cwd: str | None = None) -> str | None:
    """The name for this Claude session: its repository's (else its directory's),
    numbered when taken; None when it already has a name of its own (not Claude
    Code's default one) or runs in a tab cc-ghostty opened (named or resumed
    there)."""
    if os.environ.get("CC_GHOSTTY_AUTO_NAME") == "0":
        return None
    own_pid = procs.find_claude_pid()
    if _in_a_tab_cc_ghostty_opened(own_pid):
        return None
    live = sessions.live()
    own = next((s for s in live if s.pid == own_pid), None)
    if own is not None and own.name and not is_default_name(own.name, own.cwd):
        return None
    directory = Path(cwd or (own.cwd if own else "") or os.getcwd())
    root = repos.repo_root(directory) or directory.resolve()
    if not root.name:
        return None
    taken = (s.name for s in live if s.pid != own_pid)
    return delegate.unique_session_name(root.name, taken)


def run(args: argparse.Namespace) -> int:
    name = suggested_name(args.directory)
    if name:
        print(name)
    return 0
