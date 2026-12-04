from __future__ import annotations

import argparse

from cc_ghostty import ghostty, waiting


def run(args: argparse.Namespace) -> int:
    waiting.watch(ghostty.backend())
    return 0
