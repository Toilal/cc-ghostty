from __future__ import annotations

import argparse
import sys

from cc_ghostty import attention


def run(args: argparse.Namespace) -> int:
    # Run by the mod around a session's questions and prompts: never fail it.
    try:
        attention.signal(args.session, args.state, bell=args.bell)
    except OSError as error:
        print(f"cc-ghostty: {error}", file=sys.stderr)
    return 0
