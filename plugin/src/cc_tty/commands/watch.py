from __future__ import annotations

import argparse
from contextlib import suppress

from cc_tty import terminals
from cc_tty.waiting import files, watcher


def run(args: argparse.Namespace) -> int:
    # Started detached, its output to /dev/null: a failure is only seen in the log.
    try:
        watcher.watch(terminals.backend(), wait=args.wait)
    except Exception as error:
        with suppress(OSError):
            files.write_error_log(error)
        return 1
    return 0
