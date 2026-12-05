from __future__ import annotations

import argparse
import sys


def run(args: argparse.Namespace) -> int:
    del args
    if sys.platform == "darwin":
        print(
            "Nothing to set up on macOS: cc-ghostty drives Ghostty through AppleScript."
        )
        return 0
    from cc_ghostty.ghostty import linux

    if linux.repair_pane_config():
        print(
            f"Emptied the `command` an interrupted split left in {linux.pane_config()}."
        )
    if linux.pane_config_included():
        print(f"Ghostty already includes {linux.pane_config()}.")
        return 0
    changed = linux.include_pane_config()
    print(f"Added `{linux.include_line()}` to {changed}.")
    print("Restart Ghostty (or reload its config) for `cc-ghostty split` to work.")
    return 0
