from __future__ import annotations

import argparse
import sys
from datetime import datetime

from cc_ghostty import attention, ghostty, procs, sessions
from cc_ghostty.waiting import roster


def run(args: argparse.Namespace) -> int:
    """Goes to the first session of the queue other than this one, marking it
    visited as a switch does: the next call goes to the one after."""
    own_pid = procs.find_claude_pid()
    live = sessions.live()
    states = attention.all_recorded()
    own = next((s.session_id for s in live if s.pid == own_pid), None)
    for entry in roster.queue(live, states, leaving_out=own):
        session = entry.session
        if ghostty.backend().focus(session):
            attention.mark_served(session.session_id, states[session.session_id])
            since = datetime.fromtimestamp(entry.since).strftime("%H:%M")
            what = (
                "waits for your answer"
                if entry.state == attention.WAITING
                else "finished its turn"
            )
            print(f"'{entry.name}' {what} (since {since}).")
            return 0
        print(
            f"cc-ghostty: no Ghostty terminal found for '{session.name}'",
            file=sys.stderr,
        )
    print("No session is waiting for you.")
    return 0
