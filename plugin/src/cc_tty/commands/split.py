from __future__ import annotations

import argparse
import shlex
import sys

from cc_tty import runs, terminals
from cc_tty.commands.open_tab import describe, drivable, new_tab_record


def run(args: argparse.Namespace) -> int:
    terminal = terminals.backend()
    if not args.dry_run and not drivable(terminal):
        return 1
    record = new_tab_record(args)
    if record is None:
        return 1
    if args.dry_run:
        print(f"cd {shlex.quote(record.cwd)} && {record.command_line}")
        return 0
    try:
        terminal.split(runs.tab_command(record), args.direction)
    except terminals.Error as error:
        runs.mark_closed(record)
        print(f"cc-tty: {error}.", file=sys.stderr)
        return 1
    print(f"Opened a pane ({args.direction}) running {describe(record)}.")
    return 0
