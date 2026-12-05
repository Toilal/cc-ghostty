from __future__ import annotations

import sys
from pathlib import Path

import pytest

from cc_ghostty.cli import main
from cc_ghostty.ghostty import Unsupported, linux
from cc_ghostty.sessions import Session


@pytest.mark.skipif(sys.platform == "darwin", reason="setup is a no-op on macOS")
def test_setup_includes_the_pane_config_once(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    config = isolated_home / ".config" / "ghostty" / "config"
    config.parent.mkdir(parents=True)
    config.write_text("theme = dark")

    assert main(["setup"]) == 0
    assert main(["setup"]) == 0

    lines = config.read_text().splitlines()
    assert lines[0] == "theme = dark"
    assert lines.count(linux.include_line()) == 1
    assert linux.pane_config_included()
    assert linux.pane_config().exists()
    assert "already includes" in capsys.readouterr().out


def test_setup_prefers_config_ghostty(isolated_home: Path) -> None:
    new_style = isolated_home / ".config" / "ghostty" / "config.ghostty"
    new_style.parent.mkdir(parents=True)
    new_style.touch()

    linux.include_pane_config()

    assert linux.include_line() in new_style.read_text()
    assert not (new_style.parent / "config").exists()


def test_split_needs_the_setup(isolated_home: Path) -> None:
    with pytest.raises(Unsupported, match="cc-ghostty setup"):
        linux.LinuxBackend().split("claude", "right")


def test_split_sets_the_command_for_the_split_only(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    linux.include_pane_config()
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "0x10")
    monkeypatch.setattr(linux, "active_window_path", lambda: "/w/2")
    monkeypatch.setattr(linux, "_focused_known_surface", lambda: None)
    calls: list[tuple[str, str]] = []
    seen_config: list[str] = []

    def activate(path: str, action: str, parameter: str = "[]") -> None:
        calls.append((path, action))
        if action.startswith("split-"):
            seen_config.append(linux.pane_config().read_text())
            script = Path(seen_config[-1].split()[-1])
            assert script.read_text().endswith("claude --name api\n")
            script.unlink()

    monkeypatch.setattr(linux, "_gdbus_activate", activate)

    linux.LinuxBackend().split("claude --name api", "down")

    assert calls == [
        (linux.DBUS_PATH, "present-surface"),
        (linux.DBUS_PATH, "reload-config"),
        (linux.DBUS_PATH, "present-surface"),
        ("/w/2", "split-down"),
        (linux.DBUS_PATH, "reload-config"),
    ]
    assert "\ncommand = " in seen_config[0]
    assert linux.pane_config().read_text() == linux.PANE_CONFIG_IDLE


def test_active_window_is_found_through_accessibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(linux, "window_paths", lambda: ["/w/1", "/w/4"])
    monkeypatch.setattr(
        linux,
        "accessible_windows",
        lambda: [{"active": False}, {"active": True}],
    )

    assert linux.active_window_path() == "/w/4"


def test_active_window_needs_accessibility_with_several_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(linux, "window_paths", lambda: ["/w/1", "/w/4"])
    monkeypatch.setattr(linux, "accessible_windows", lambda: None)

    with pytest.raises(Unsupported, match="accessibility bus"):
        linux.active_window_path()


def test_split_gives_the_focus_back_to_the_tab_that_had_it(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    linux.include_pane_config()
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "0x10")
    monkeypatch.setattr(linux, "active_window_path", lambda: "/w/2")
    monkeypatch.setattr(
        linux, "accessible_windows", lambda: [{"title": "✳ web", "active": True}]
    )
    monkeypatch.setattr(
        linux.sessions,
        "live",
        lambda: [
            Session("a", 1, "/src/api", "api", None, None, None, "0x10"),
            Session("w", 2, "/src/web", "web", None, None, None, "0x20"),
        ],
    )
    presented: list[str] = []

    def activate(path: str, action: str, parameter: str = "[]") -> None:
        if action == "present-surface":
            presented.append(parameter)
        if action.startswith("split-"):
            Path(linux.pane_config().read_text().split()[-1]).unlink()

    monkeypatch.setattr(linux, "_gdbus_activate", activate)

    linux.LinuxBackend().split("claude", "right")

    assert presented == ["[<uint64 16>]", "[<uint64 16>]", "[<uint64 32>]"]


def test_known_tab_surface_needs_a_single_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        linux.sessions,
        "live",
        lambda: [
            Session("a", 1, "/a", "web", None, None, None, "0x1"),
            Session("b", 2, "/b", "web", None, None, None, "0x2"),
        ],
    )
    monkeypatch.setattr(linux.runs, "live", lambda kind=None: [])

    assert linux._known_tab_surface("✳ web") is None
    assert linux._known_tab_surface("▶ web") is None
    assert linux._known_tab_surface("bash") is None
