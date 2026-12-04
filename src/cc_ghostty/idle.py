"""How long the user has touched neither keyboard nor mouse, on this desktop.

GNOME's Mutter tells it on Linux (`org.gnome.Mutter.IdleMonitor`, Wayland and X11),
IOKit's `HIDIdleTime` on macOS. Elsewhere it cannot be told.
"""

from __future__ import annotations

import re
import subprocess

from cc_ghostty import procs

TIMEOUT = 2.0
_MUTTER = [
    "gdbus",
    "call",
    "--session",
    "--dest",
    "org.gnome.Mutter.IdleMonitor",
    "--object-path",
    "/org/gnome/Mutter/IdleMonitor/Core",
    "--method",
    "org.gnome.Mutter.IdleMonitor.GetIdletime",
]
_MUTTER_REPLY = re.compile(r"\(uint64 (\d+),\)")
_HID_IDLE = re.compile(r'"HIDIdleTime"\s*=\s*(\d+)')


def _output(argv: list[str]) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def seconds() -> float | None:
    """Seconds since the last keyboard or mouse input, None when it cannot be told."""
    if procs.LINUX:
        found = _MUTTER_REPLY.search(_output(_MUTTER) or "")
        return int(found.group(1)) / 1000 if found else None
    found = _HID_IDLE.search(_output(["ioreg", "-c", "IOHIDSystem", "-d", "4"]) or "")
    return int(found.group(1)) / 1e9 if found else None
