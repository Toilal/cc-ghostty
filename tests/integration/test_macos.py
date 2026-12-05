"""On macOS, cc-ghostty leaves Ghostty closed when it is not running, but for the
tabs it opens (see conftest.py)."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from cc_ghostty.ghostty import Unsupported, macos
from cc_ghostty.sessions import Session
from tests.integration.conftest import (
    MACOS,
    Ghostty,
    kill_macos_ghostty,
    macos_ghostty_process,
    macos_ghostty_running,
    open_macos_ghostty,
    wait_for,
)

pytestmark = pytest.mark.skipif(not MACOS, reason="AppleScript is macOS's")

GUARDED = sorted(
    name
    for name, value in vars(macos).items()
    if name.isupper()
    and isinstance(value, str)
    and value.startswith("on run argv")
    and name != "OPEN_TABS"
)


@pytest.fixture
def ghostty_quit(ghostty: Ghostty) -> Iterator[Ghostty]:
    """Ghostty not running, then running again for the tests that follow."""
    kill_macos_ghostty()
    wait_for(lambda: not macos_ghostty_running(), 15, "AppleScript to see Ghostty go")
    try:
        yield ghostty
    finally:
        open_macos_ghostty()


def _still_closed() -> bool:
    # A launch would happen before the script answers: a moment covers the process
    # showing up.
    time.sleep(1)
    return not macos_ghostty_process() and not macos_ghostty_running()


def test_reading_ghostty_leaves_it_closed(ghostty_quit: Ghostty) -> None:
    backend = macos.MacOSBackend()
    nobody = Session("s", 1, str(ghostty_quit.home), "nobody", None, None, None, None)

    assert backend.layout() == []
    assert backend.terminals() == []
    assert backend.focus(nobody) is False
    assert backend.focused_title() is None
    for name in GUARDED:
        assert macos.osascript(getattr(macos, name), "focus", "0", "") == "", name
    with pytest.raises(Unsupported, match="not running"):
        backend.split("true", "right")
    assert ghostty_quit.cli("snapshot").stdout.strip() == "null"

    assert _still_closed()


def test_opening_a_tab_starts_ghostty(ghostty_quit: Ghostty) -> None:
    ghostty_quit.cli("open-tab", str(ghostty_quit.repo("relaunched")))

    assert ghostty_quit.started("relaunched", timeout=60)
    assert macos_ghostty_process()
