from __future__ import annotations

import argparse
import sys
from datetime import datetime

from cc_ghostty import attention, ghostty, procs, sessions

URGENCY = {attention.WAITING: 0, attention.DONE: 1}
WHAT = {attention.WAITING: "waits for your answer", attention.DONE: "finished its turn"}


def waiting() -> list[tuple[sessions.Session, attention.Attention]]:
    """Sessions in Ghostty waiting for their user, other than this one: questions
    and permissions first, then finished turns, the longest waiting first."""
    own_pid = procs.find_claude_pid()
    found = []
    for session in sessions.live():
        if session.pid == own_pid or not session.in_ghostty:
            continue
        state = attention.of_session(session.session_id, session.config_dir)
        if state and state.state in URGENCY:
            found.append((session, state))
    return sorted(found, key=lambda pair: (URGENCY[pair[1].state], pair[1].at))


def run(args: argparse.Namespace) -> int:
    for session, state in waiting():
        if ghostty.backend().focus(session):
            since = datetime.fromtimestamp(state.at).strftime("%H:%M")
            name = session.name or session.session_id[:8]
            print(f"'{name}' {WHAT[state.state]} (since {since}).")
            return 0
        print(
            f"cc-ghostty: no Ghostty terminal found for '{session.name}'",
            file=sys.stderr,
        )
    print("No session is waiting for you.")
    return 0
