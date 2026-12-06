from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cc_ghostty import attention, cli, locks, procs
from cc_ghostty.cli import build_parser, main
from cc_ghostty.waiting import roster


@pytest.fixture
def tty(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The session's terminal, a plain file, and this process playing Claude."""
    device = tmp_path / "pts-7"
    device.write_bytes(b"")
    monkeypatch.setattr(procs, "find_claude_pid", lambda: 4242)
    monkeypatch.setattr(
        procs, "tty_of", lambda pid: str(device) if pid == 4242 else None
    )
    monkeypatch.setenv("GHOSTTY_SURFACE_ID", "1a2b")
    return device


@pytest.mark.parametrize(
    ("setting", "waiting", "done"),
    [("all", True, True), ("questions", True, False), ("off", False, False)],
)
def test_which_states_a_setting_covers(setting: str, waiting: bool, done: bool) -> None:
    assert attention.applies(attention.WAITING, setting) is waiting
    assert attention.applies(attention.DONE, setting) is done
    assert not attention.applies(attention.WORKING, setting)


def test_an_unset_or_unknown_auto_switch_reads_as_off() -> None:
    assert attention.auto_switch_setting("") == "off"
    assert attention.auto_switch_setting("bogus") == "off"
    assert attention.auto_switch_setting("questions") == "questions"
    assert attention.auto_switch_setting("all") == "all"


def test_a_signal_without_its_options_is_never_switched_to(tty: Path) -> None:
    assert main(["signal", "done", "--session", "s1"]) == 0

    found = attention.recorded("s1")
    assert found is not None
    assert found.auto_switch == attention.SETTING_OFF
    assert not attention.applies(found.state, found.auto_switch)


@pytest.mark.parametrize(
    "written",
    [
        {"state": "done", "at": 5.0},
        {"state": "waiting", "at": 5.0, "auto_switch": "always"},
        {"state": "waiting", "at": 5.0, "auto_switch": None},
    ],
)
def test_a_record_without_a_known_auto_switch_reads_as_off(
    written: dict[str, Any],
) -> None:
    path = attention._path("s1")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(written))

    found = attention.recorded("s1")

    assert found is not None
    assert found.auto_switch == attention.SETTING_OFF


USER_CONFIG = json.loads(
    (Path(__file__).parent.parent / ".claude-plugin" / "plugin.json").read_text()
)["userConfig"]


def _signal_option(name: str) -> argparse.Action:
    parser = build_parser()
    commands = next(
        a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
    )
    return next(
        a for a in commands.choices["signal"]._actions if name in a.option_strings
    )


def test_the_orders_are_those_of_the_plugin_option() -> None:
    declared = USER_CONFIG["order"]

    assert list(roster.ORDERS) == declared["options"]
    assert list(cli.ORDERS) == declared["options"]
    assert list(_signal_option("--order").choices or []) == declared["options"]
    assert roster.order() == declared["default"]


def test_the_auto_switch_values_are_those_of_the_plugin_option() -> None:
    declared = USER_CONFIG["auto_switch"]

    assert sorted(attention.SETTINGS) == sorted(declared["options"])
    assert sorted(_signal_option("--auto-switch").choices or []) == sorted(
        declared["options"]
    )
    assert declared["default"] == attention.DEFAULT_AUTO_SWITCH
    assert attention.Attention("done").auto_switch == declared["default"]


def test_the_notify_values_are_those_of_the_plugin_option() -> None:
    declared = USER_CONFIG["notify"]

    assert sorted(attention.SETTINGS) == sorted(declared["options"])


def test_the_default_delay_is_the_plugin_option_s() -> None:
    declared = USER_CONFIG["auto_switch_delay"]["default"]

    assert declared == attention.DEFAULT_DELAY_SECONDS
    assert _signal_option("--delay").default == declared
    assert attention.Attention("done").delay == declared


def test_signal_records_the_state_and_rings_the_tab(tty: Path) -> None:
    argv = ["signal", "done", "--session", "s1", "--bell", "--auto-switch", "questions"]
    assert main([*argv, "--delay", "5"]) == 0

    assert tty.read_bytes() == b"\a"
    found = attention.recorded("s1")
    assert found is not None
    assert (found.state, found.auto_switch, found.delay) == ("done", "questions", 5.0)
    assert not found.served


def test_without_bell_nothing_rings(tty: Path) -> None:
    assert main(["signal", "working", "--session", "s1"]) == 0

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is not None


def test_outside_ghostty_nothing_rings(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    monkeypatch.delenv("GHOSTTY_SURFACE_ID")
    monkeypatch.delenv("TERM_PROGRAM", raising=False)

    assert main(["signal", "waiting", "--session", "s1", "--bell"]) == 0

    assert tty.read_bytes() == b""
    assert attention.recorded("s1") is not None


def test_any_state_of_a_session_in_ghostty_starts_the_watcher(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(
        "cc_ghostty.waiting.watcher.ensure_watching", lambda: started.append(True)
    )

    main(["signal", "working", "--session", "s1"])
    main(["signal", "done", "--session", "s1", "--auto-switch", "off"])

    assert started == [True, True]


def test_a_new_state_is_not_served_yet() -> None:
    attention.record("s1", attention.DONE)
    attention.mark_served("s1")
    assert attention.recorded("s1").served  # type: ignore[union-attr]

    attention.record("s1", attention.WAITING)

    assert not attention.recorded("s1").served  # type: ignore[union-attr]


def test_marking_served_the_state_seen_leaves_a_newer_one() -> None:
    attention.record("s1", attention.DONE)
    seen = attention.recorded("s1")
    attention.record("s1", attention.WAITING)

    attention.mark_served("s1", seen)
    assert not attention.recorded("s1").served  # type: ignore[union-attr]

    attention.mark_served("s1", attention.recorded("s1"))
    assert attention.recorded("s1").served  # type: ignore[union-attr]


def test_marking_served_racing_a_new_state_keeps_the_new_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(locks, "time", time)
    attention.record("s1", attention.DONE)
    read, go_on = threading.Event(), threading.Event()
    real_parse = attention._parse

    def parse(path: Path, data: Any) -> attention.Attention | None:
        found = real_parse(path, data)
        if threading.current_thread() is not threading.main_thread():
            read.set()
            go_on.wait(5)
        return found

    monkeypatch.setattr(attention, "_parse", parse)
    serving = threading.Thread(target=attention.mark_served, args=("s1",))
    serving.start()
    read.wait(5)
    recording = threading.Thread(
        target=attention.record, args=("s1", attention.WORKING)
    )
    recording.start()
    time.sleep(0.2)
    go_on.set()
    serving.join()
    recording.join()

    found = attention.recorded("s1")
    assert found is not None
    assert found.state == attention.WORKING
    assert not found.served


def test_the_end_of_a_session_forgets_its_state(
    monkeypatch: pytest.MonkeyPatch, tty: Path
) -> None:
    import io
    import json

    attention.record("s1", attention.DONE)
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(json.dumps({"session_id": "s1", "reason": "prompt_input_exit"})),
    )

    assert main(["hook", "session-end"]) == 0

    assert attention.recorded("s1") is None


def test_the_bell_goes_to_the_session_terminal(tty: Path) -> None:
    assert attention.ring(4242)
    assert not attention.ring(1)
    assert tty.read_bytes() == b"\a"
