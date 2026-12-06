from __future__ import annotations

import argparse
import sys

from cc_ghostty import ghostty
from cc_ghostty.commands._pick import one_session


def run(args: argparse.Namespace) -> int:
    session = one_session(args.session)
    if session is None:
        return 1
    if not ghostty.backend().focus(session):
        print(
            f"cc-ghostty: no Ghostty terminal found for '{args.session}'",
            file=sys.stderr,
        )
        return 1
    return 0
