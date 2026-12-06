from __future__ import annotations

import os
import signal
import subprocess
import sys

import pytest

from tests.conftest import loaded_modules, swapped_modules

Failed = pytest.fail.Exception


def test_the_desktop_is_out_of_reach() -> None:
    with pytest.raises(Failed, match="gdbus"):
        subprocess.run(["gdbus", "call", "--session"], check=False)


def test_a_detached_process_is_refused() -> None:
    with pytest.raises(Failed, match=r"detached.*sleep"):
        subprocess.Popen(["sleep", "30"], start_new_session=True)


def test_a_signal_to_a_process_the_test_did_not_start_is_refused() -> None:
    with pytest.raises(Failed, match="signal 15 to pid 1"):
        os.kill(1, signal.SIGTERM)


def test_an_unmarked_test_starts_no_program() -> None:
    with pytest.raises(Failed, match=r"'true'.*spawns"):
        subprocess.run(["true"], check=False)


def test_exec_is_refused() -> None:
    with pytest.raises(Failed, match=r"os\.execv"):
        os.execv(sys.executable, [sys.executable])


@pytest.mark.spawns
def test_a_marked_test_starts_programs_and_signals_them() -> None:
    assert subprocess.run(["true"], check=False).returncode == 0
    process = subprocess.Popen(["sleep", "30"])
    process.terminate()
    assert process.wait(10) == -signal.SIGTERM


def test_signal_zero_only_asks_whether_a_process_lives() -> None:
    os.kill(os.getpid(), 0)


def test_a_module_dropped_from_sys_modules_is_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = loaded_modules()

    monkeypatch.delitem(sys.modules, "cc_ghostty.cli")

    assert swapped_modules(before) == ["cc_ghostty.cli"]
