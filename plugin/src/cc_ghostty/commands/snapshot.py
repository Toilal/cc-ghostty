from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from cc_ghostty import ghostty, layout


def run(args: argparse.Namespace) -> int:
    if args.show:
        saved = layout.snapshots()
        snapshot = saved[0] if saved else None
    else:
        terminal = ghostty.backend()
        if not terminal.available():
            return 1
        snapshot = layout.take(terminal)
    print(json.dumps(asdict(snapshot) if snapshot else None, indent=2))
    return 0
