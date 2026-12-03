from __future__ import annotations

import argparse
import json
import sys

from cc_ghostty import layout, registry, runs

RECORD_RETENTION_SECONDS = 14 * 24 * 3600
# A new tab changes the layout: snapshot it sooner than after a turn.
START_SNAPSHOT_INTERVAL = 3.0


def run(args: argparse.Namespace) -> int:
    # A hook must never break the Claude session: swallow every error.
    try:
        hook_input = json.loads(sys.stdin.read() or "{}")
        if args.event == "session-start":
            registry.record_start(hook_input)
            registry.prune(RECORD_RETENTION_SECONDS)
            runs.prune(RECORD_RETENTION_SECONDS)
            if registry.is_interactive_session():
                runs.settle_closed_tabs()
                layout.snapshot_soon(START_SNAPSHOT_INTERVAL)
        elif args.event == "session-end":
            ended = registry.record_end(hook_input)
            if ended is not None and ended.end_reason == registry.SIGNALLED:
                runs.settle_later()
        elif registry.is_interactive_session():
            registry.record_turn(hook_input)
            runs.settle_closed_tabs()
            layout.snapshot_soon()
    except Exception as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    return 0
