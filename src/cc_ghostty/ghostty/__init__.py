"""Drive Ghostty: one backend per platform, picked at run time.

- Linux (GTK): `ghostty +new-tab` / `+new-window` and D-Bus (`linux.py`).
- macOS: Ghostty's AppleScript dictionary, Ghostty 1.3+ (`macos.py`).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from cc_ghostty.sessions import Session

SplitDirection = Literal["right", "left", "down", "up"]
Target = Literal["new-window", "current-window"]


@dataclass(frozen=True)
class Beside:
    """The terminal a split opens next to: its surface (Linux) and its title
    (macOS), as its tab's launcher recorded them."""

    surface_id: str | None
    title: str


class Error(Exception):
    """Ghostty could not do what it was asked."""


class Unsupported(Error):
    """The operation is not available with this platform's Ghostty."""


class Unresponsive(Error):
    """Ghostty, or the bus to it, did not answer in time."""


class Backend(Protocol):
    name: str

    def available(self) -> bool:
        """Whether Ghostty can be driven from here."""

    def missing(self) -> str | None:
        """What keeps Ghostty from being driven from here (`gdbus not found`), None
        when nothing does."""

    def open_tabs(self, commands: Sequence[str], target: Target) -> None:
        """Open one tab per shell command, in a new window or the focused one, each
        after the focused tab."""

    def split(
        self, command: str, direction: SplitDirection, beside: Beside | None = None
    ) -> None:
        """Split the calling session's terminal, or `beside`, the new pane running a
        shell command; raises `Error` when that terminal is not found or the pane
        does not run the command."""

    def equalize_splits(self, beside: Beside) -> bool:
        """Give the panes of `beside`'s tab equal sizes; False where Ghostty offers
        no way to."""

    def focus_caller(self) -> bool:
        """Bring back the terminal this process runs in (or its Claude session's);
        False when there is none."""

    def caller_window_tabs(self) -> int | None:
        """How many tabs the window this process runs in (or its Claude session's)
        holds; None when it cannot be told."""

    def focus(self, session: Session) -> bool:
        """Bring a session's terminal to the front; False when it is not found."""

    def close(self, session: Session, closing: Callable[[], None]) -> bool:
        """Close a session's terminal (tab or pane), calling `closing` once it is
        found, before anything in it is ended; False when it is not found."""

    def layout(self) -> list[list[str]]:
        """Each window's tab titles, in order (the panes of a tab in a row); empty
        when it cannot be read."""

    def focused_title(self) -> str | None:
        """The title of the terminal that has the keyboard (the focused window's:
        Ghostty titles a window after its focused tab's focused pane), None when
        Ghostty is not the focused application or it cannot be told."""


def backend() -> Backend:
    if sys.platform == "darwin":
        from cc_ghostty.ghostty.macos import MacOSBackend

        return MacOSBackend()
    from cc_ghostty.ghostty.linux import LinuxBackend

    return LinuxBackend()
