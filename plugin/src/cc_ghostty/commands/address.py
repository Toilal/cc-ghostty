from __future__ import annotations

import argparse
import json

from cc_ghostty import sessions


def run(args: argparse.Namespace) -> int:
    print(json.dumps({"address": sessions.address(args.session)}))
    return 0
