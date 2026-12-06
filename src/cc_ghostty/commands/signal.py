from __future__ import annotations

import argparse
import sys

from cc_ghostty import attention, procs, sessions, state
from cc_ghostty.waiting import roster, watcher


def run(args: argparse.Namespace) -> int:
    if not state.is_id(args.session):
        print(f"cc-ghostty: not a session id: {args.session!r}", file=sys.stderr)
        return 2
    # Run by the mod as the session's state changes: never fail it.
    try:
        with procs.snapshot():
            session_id = sessions.canonical_id(args.session)
            live = sessions.live()
        tab = next((s for s in live if s.session_id == session_id), None)
        auto_switch = attention.setting(args.auto_switch or "")
        attention.signal(
            session_id,
            args.state,
            bell=args.bell,
            auto_switch=auto_switch,
            delay=args.delay,
            claude_pid=tab.pid if tab and tab.in_ghostty else None,
        )
        in_ghostty = tab.in_ghostty if tab else attention.in_ghostty()
        # The watcher lists the sessions for the band, switching or not.
        if in_ghostty:
            if args.order:
                roster.set_order(args.order)
            roster.note_state(session_id, args.state)
            watcher.ensure_watching()
    except OSError as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    return 0
