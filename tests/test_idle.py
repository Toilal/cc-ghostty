from __future__ import annotations

import subprocess

import pytest

from cc_ghostty import idle, procs

T0 = 1_000_000.0


def test_idle_time_from_mutter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", True)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "(uint64 12058,)\n"),
    )

    assert idle.seconds() == pytest.approx(12.058)


def test_idle_time_from_iokit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", False)
    out = '    | |   "HIDIdleTime" = 4500000000\n'
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, out),
    )

    assert idle.seconds() == pytest.approx(4.5)


def test_no_idle_time_without_mutter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", True)

    def refuse(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(subprocess, "run", refuse)

    assert idle.seconds() is None


def test_a_lone_input_does_not_end_an_idle_spell() -> None:
    activity = idle.Activity()
    activity.observe(T0, 30)

    activity.observe(T0 + 5, 0.2)

    assert activity.idle_for(T0 + 5) == pytest.approx(35)
    assert activity.input_after(T0)


def test_input_seen_again_within_a_second_ends_an_idle_spell() -> None:
    activity = idle.Activity()
    activity.observe(T0, 30)

    activity.observe(T0 + 5, 0.6)
    activity.observe(T0 + 5.25, 0.1)

    assert activity.idle_for(T0 + 5.25) == pytest.approx(0.1)


def test_input_seconds_apart_is_two_lone_inputs() -> None:
    activity = idle.Activity()
    activity.observe(T0, 30)

    activity.observe(T0 + 5, 0.1)
    activity.observe(T0 + 10, 0.1)

    assert activity.idle_for(T0 + 10) == pytest.approx(40)


def test_a_keystroke_alone_ends_an_idle_spell() -> None:
    activity = idle.Activity()
    activity.observe(T0, 30, keystroke=T0 - 60)

    activity.observe(T0 + 5, 35, keystroke=T0 + 2)

    assert activity.idle_for(T0 + 5) == pytest.approx(3)
    assert activity.input_after(T0 + 1)


def test_no_input_before_the_first_sample() -> None:
    assert not idle.Activity().input_after(0)
