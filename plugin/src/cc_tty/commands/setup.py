from __future__ import annotations

import argparse

from cc_tty import terminals


def run(args: argparse.Namespace) -> int:
    del args
    done = terminals.backend().setup()
    for line in done:
        print(line)
    if not done:
        print("Nothing to set up: the terminal is ready for cc-tty.")
    return 0
