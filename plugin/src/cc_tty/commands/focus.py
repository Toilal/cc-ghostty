from __future__ import annotations

import argparse
import sys

from cc_tty import terminals
from cc_tty.commands._pick import one_session


def run(args: argparse.Namespace) -> int:
    session = one_session(args.session)
    if session is None:
        return 1
    if not terminals.backend().focus(session):
        print(
            f"cc-tty: no terminal found for '{args.session}'",
            file=sys.stderr,
        )
        return 1
    return 0
