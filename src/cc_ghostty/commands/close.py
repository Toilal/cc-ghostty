from __future__ import annotations

import argparse
import os
import signal
import sys

from cc_ghostty import ghostty, procs, registry, runs
from cc_ghostty.commands._pick import one_session


def _mark_closed(session_id: str, cwd: str, config_dir: str | None, pid: int) -> None:
    """Record a deliberate end, so restore leaves it closed: in the hooks' registry
    and in the record of the tab cc-ghostty opened for it."""
    for record in runs.all_records():
        if record.key == session_id and record.running:
            runs.mark_closed(record)
    if not session_id.startswith("run:"):
        registry.mark_closed(session_id, cwd, config_dir, pid)


def run(args: argparse.Namespace) -> int:
    session = one_session(args.session)
    if session is None:
        return 1
    if session.pid == procs.find_claude_pid():
        print("cc-ghostty: refusing to close the session running this command.")
        return 1

    _mark_closed(session.session_id, session.cwd, session.config_dir, session.pid)
    label = session.name or session.session_id
    if not args.keep_shell and ghostty.backend().close(session):
        print(f"Closed the Ghostty terminal of '{label}'.")
        return 0
    os.kill(session.pid, signal.SIGTERM)
    if args.keep_shell:
        print(f"Stopped '{label}'; its terminal stays open.")
    else:
        print(f"Stopped '{label}' (no Ghostty terminal found).", file=sys.stderr)
    return 0
