from __future__ import annotations

import argparse
import shlex
import sys

from cc_ghostty import ghostty, runs
from cc_ghostty.commands.open_tab import describe, new_tab_record


def run(args: argparse.Namespace) -> int:
    record = new_tab_record(args)
    if record is None:
        return 1
    terminal = ghostty.backend()
    if args.dry_run or not terminal.available():
        print(f"cd {shlex.quote(record.cwd)} && {record.command}")
        return 0
    try:
        terminal.split(runs.tab_command(record), args.direction)
    except ghostty.Unsupported as error:
        runs.mark_closed(record)
        print(f"cc-ghostty: {error}.", file=sys.stderr)
        return 1
    print(f"Opened a pane ({args.direction}) running {describe(record)}.")
    return 0
