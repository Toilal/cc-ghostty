from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import (
    desktop_stubs,
    fail_if_desktop_reached,
    loaded_modules,
    swapped_modules,
)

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


def test_a_fork_is_refused() -> None:
    with pytest.raises(Failed, match=r"os\.fork"):
        os.fork()


def test_a_program_spawned_without_subprocess_is_held_to_the_same_rules() -> None:
    with pytest.raises(Failed, match=r"'true'.*spawns"):
        os.posix_spawn("/usr/bin/true", ["true"], os.environ)
    with pytest.raises(Failed, match="osascript"):
        os.posix_spawnp("osascript", ["osascript", "-e", "beep"], os.environ)


@pytest.mark.spawns
@pytest.mark.parametrize("program", ["ghostty", "gdbus", "osascript"])
def test_a_desktop_program_run_by_a_child_process_fails_the_test(
    program: str, tmp_path: Path
) -> None:
    child = subprocess.run(
        ["sh", "-c", f"{program} +new-tab"], capture_output=True, text=True, check=False
    )

    assert child.returncode == 97
    assert f"{program} +new-tab" in child.stderr
    with pytest.raises(Failed, match=rf"reached the desktop.*{program} \+new-tab"):
        fail_if_desktop_reached(desktop_stubs(tmp_path))


def test_the_runtime_directory_is_the_tests_own(tmp_path: Path) -> None:
    assert Path(os.environ["XDG_RUNTIME_DIR"]).parent == tmp_path


def test_signal_zero_only_asks_whether_a_process_lives() -> None:
    os.kill(os.getpid(), 0)


def test_a_module_dropped_from_sys_modules_is_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = loaded_modules()

    monkeypatch.delitem(sys.modules, "cc_ghostty.cli")

    assert swapped_modules(before) == ["cc_ghostty.cli"]
