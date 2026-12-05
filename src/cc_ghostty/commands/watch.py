from __future__ import annotations

import argparse
from contextlib import suppress

from cc_ghostty import ghostty, waiting
from cc_ghostty.waiting import files


def run(args: argparse.Namespace) -> int:
    # Started detached, its output to /dev/null: a failure is only seen in the log.
    try:
        waiting.watch(ghostty.backend())
    except Exception as error:
        with suppress(OSError):
            files.write_error_log(error)
        return 1
    return 0
