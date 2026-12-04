from __future__ import annotations

import argparse
import json
import sys

from cc_ghostty import attention, layout, registry, runs

RECORD_RETENTION_SECONDS = 14 * 24 * 3600
# A new tab changes the layout: snapshot it sooner than after a turn.
START_SNAPSHOT_INTERVAL = 3.0


def run(args: argparse.Namespace) -> int:
    # A hook must never break the Claude session: swallow every error.
    try:
        hook_input = json.loads(sys.stdin.read() or "{}")
        session_id = hook_input.get("session_id")
        notify = attention.notify_setting(registry.plugin_options())
        if args.event == "session-start":
            registry.record_start(hook_input)
            registry.prune(RECORD_RETENTION_SECONDS)
            runs.prune(RECORD_RETENTION_SECONDS)
            attention.prune(RECORD_RETENTION_SECONDS)
            if registry.is_interactive_session():
                runs.settle_closed_tabs()
                layout.snapshot_soon(START_SNAPSHOT_INTERVAL)
        elif args.event == "session-end":
            ended = registry.record_end(hook_input)
            if session_id:
                attention.forget(session_id)
            if ended is not None and ended.end_reason == registry.SIGNALLED:
                runs.settle_later()
        elif not registry.is_interactive_session():
            return 0
        elif args.event == "notification":
            if session_id and attention.is_permission_prompt(hook_input):
                bell = attention.rings(attention.WAITING, notify)
                attention.signal(session_id, attention.WAITING, bell=bell)
        else:
            if session_id:
                bell = attention.rings(attention.DONE, notify)
                attention.signal(session_id, attention.DONE, bell=bell)
            registry.record_turn(hook_input)
            runs.settle_closed_tabs()
            layout.snapshot_soon()
    except Exception as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    return 0
