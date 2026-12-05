"""Ghostty's windows as the accessibility tree (AT-SPI) shows them, on Linux.

Ghostty has no D-Bus call listing its windows or tabs; the accessibility tree does,
in order. Run as a script with the system Python, which has PyGObject and AT-SPI's
typelib (the package itself stays standard library only):

    /usr/bin/python3 atspi.py PID

prints a JSON list of windows: `{"title", "active", "tabs"}`, in creation order (the
order of Ghostty's `/com/mitchellh/ghostty/window/N` objects). With `--serve PID` it
prints that list, without the tabs, again for each line read on stdin, until stdin
closes, with the tabs for a line reading `tabs`: what a process asking every second
keeps running, rather than start Python and walk every tab each time.
"""

from __future__ import annotations

import json
import sys
from typing import Any

MAX_DEPTH = 30


def _tabs(node: Any, found: list[str], depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        return
    if node.get_role_name() == "page tab":
        found.append(node.get_name())
        return
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        if child is not None:
            _tabs(child, found, depth + 1)


def windows(pid: int, with_tabs: bool = True) -> list[dict[str, Any]]:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    desktop = Atspi.get_desktop(0)
    found = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None or app.get_process_id() != pid:
            continue
        for j in range(app.get_child_count()):
            frame = app.get_child_at_index(j)
            tabs: list[str] = []
            if with_tabs:
                _tabs(frame, tabs)
            active = frame.get_state_set().contains(Atspi.StateType.ACTIVE)
            found.append({"title": frame.get_name(), "active": active, "tabs": tabs})
    return found


def serve(pid: int) -> None:
    for line in sys.stdin:
        print(json.dumps(windows(pid, with_tabs=line.strip() == "tabs")), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        serve(int(sys.argv[2]))
    else:
        print(json.dumps(windows(int(sys.argv[1]))))
