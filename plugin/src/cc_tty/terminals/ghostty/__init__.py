"""Ghostty, the reference terminal: one backend per platform.

- Linux (GTK): `ghostty +new-tab` / `+new-window` and D-Bus (`linux.py`), its windows
  and tabs read from the accessibility tree (`a11y.py`).
- macOS: Ghostty's AppleScript dictionary, Ghostty 1.3+ (`macos.py`).
"""
