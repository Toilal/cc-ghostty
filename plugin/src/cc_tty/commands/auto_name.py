from __future__ import annotations

import argparse
import os
import re
import time
from pathlib import Path

from cc_tty import delegate, procs, registry, repos, runs, sessions

# The mod asks as the session starts, alongside the SessionStart hook that
# records how it started.
START_RECORD_WAIT_SECONDS = 2.0


def is_default_name(name: str, cwd: str) -> bool:
    """Whether `name` is the one Claude Code gives a session by itself: its
    directory's name and a short hex suffix (`myapp-03`, `myapp-4c`)."""
    return re.fullmatch(rf"{re.escape(Path(cwd).name)}-[0-9a-f]+", name) is not None


def _in_a_tab_cc_tty_opened(claude_pid: int | None) -> bool:
    if os.environ.get(runs.RUN_ID_ENV):
        return True
    return bool(claude_pid and procs.environ_var(claude_pid, runs.RUN_ID_ENV))


def _start_record(wait: float) -> registry.SessionRecord | None:
    deadline = time.monotonic() + wait
    while True:
        record = registry.own_record()
        if record is not None or time.monotonic() >= deadline:
            return record
        time.sleep(0.1)


def suggested_name(cwd: str | None = None, wait: float = 0.0) -> str | None:
    """The name for this Claude session: its repository's (else its directory's),
    numbered when taken; None when it already has a name of its own (not Claude
    Code's default one), its start hook recorded a resumed or forked conversation,
    or it runs in a tab cc-tty opened (named or resumed there). `wait` is how long
    to wait for that start record."""
    if os.environ.get("CC_TTY_AUTO_NAME") == "0":
        return None
    own_pid = procs.find_claude_pid()
    if _in_a_tab_cc_tty_opened(own_pid):
        return None
    record = _start_record(wait) if own_pid else None
    if record is not None and record.start_source not in (None, "startup"):
        return None
    live = sessions.live()
    own = next((s for s in live if s.pid == own_pid), None)
    if own is not None and own.name and not is_default_name(own.name, own.cwd):
        return None
    directory = Path(cwd or (own.cwd if own else "") or os.getcwd())
    name = repos.name_for(directory)
    if not name:
        return None
    taken = (s.name for s in live if s.pid != own_pid)
    return delegate.unique_session_name(name, taken)


def run(args: argparse.Namespace) -> int:
    name = suggested_name(args.directory, wait=START_RECORD_WAIT_SECONDS)
    if name:
        print(name)
    return 0
