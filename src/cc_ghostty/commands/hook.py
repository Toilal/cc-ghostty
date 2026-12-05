from __future__ import annotations

import argparse
import json
import sys
import time

from cc_ghostty import attention, layout, registry, runs

RECORD_RETENTION_SECONDS = 14 * 24 * 3600
# A new tab changes the layout: snapshot it sooner than after a turn.
START_SNAPSHOT_INTERVAL = 3.0
# Settling reads every record cc-ghostty keeps: after a turn, at most this often
# across sessions.
TURN_SETTLE_INTERVAL = 60.0


def _due(name: str, interval: float) -> bool:
    stamp = registry.state_dir() / name
    try:
        if time.time() - stamp.stat().st_mtime < interval:
            return False
    except OSError:
        pass
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    return True


def _snapshot_soon(interval: float = layout.MIN_INTERVAL_SECONDS) -> None:
    """A snapshot in the background, unless the watcher runs: it takes them itself,
    from the tabs it reads anyway, without starting a process."""
    from cc_ghostty.waiting import watcher

    if not watcher.is_watching():
        layout.snapshot_soon(interval)


def run(args: argparse.Namespace) -> int:
    # A hook must never break the Claude session: swallow every error.
    try:
        hook_input = json.loads(sys.stdin.read() or "{}")
        session_id = hook_input.get("session_id")
        if args.event == "session-start":
            registry.record_start(hook_input)
            registry.prune(RECORD_RETENTION_SECONDS)
            runs.prune(RECORD_RETENTION_SECONDS)
            attention.prune(RECORD_RETENTION_SECONDS)
            if registry.is_interactive_session():
                runs.settle_closed_tabs()
                _snapshot_soon(START_SNAPSHOT_INTERVAL)
            if sys.platform != "darwin":
                from cc_ghostty.ghostty import linux

                linux.repair_pane_config()
        elif args.event == "session-end":
            ended = registry.record_end(hook_input)
            if session_id:
                attention.forget(session_id)
            if ended is not None and ended.end_reason == registry.SIGNALLED:
                runs.settle_later()
        elif registry.is_interactive_session():
            registry.record_turn(hook_input)
            if _due("settle.stamp", TURN_SETTLE_INTERVAL):
                runs.settle_closed_tabs()
            _snapshot_soon()
    except Exception as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    return 0
