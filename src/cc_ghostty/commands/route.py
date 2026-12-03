from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from cc_ghostty import delegate


def run(args: argparse.Namespace) -> int:
    print(json.dumps(asdict(delegate.route(args.path)), indent=2))
    return 0
