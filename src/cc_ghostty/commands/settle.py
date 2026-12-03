from __future__ import annotations

import argparse
import time

from cc_ghostty import registry, runs


def run(args: argparse.Namespace) -> int:
    del args
    # A shutdown or Ghostty's quit takes a moment to end Ghostty after its tabs.
    time.sleep(registry.SETTLE_DELAY_SECONDS + 1)
    runs.settle_closed_tabs()
    return 0
