from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

from cc_ghostty import procs, restore, runs, selfcmd
from cc_ghostty.cli import main


def _launch(record: runs.RunRecord) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        selfcmd.argv("exec-run", record.run_id),
        env={**os.environ, "SHELL": "/bin/sh"},
        stdout=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )


def _wait(predicate, timeout: float = 10) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_a_command_that_exits_ends_deliberately(isolated_home: Path) -> None:
    record = runs.create("command", isolated_home, "true", "quick")

    # Then the tab's shell reads stdin, empty here, and exits.
    _launch(record).wait(10)

    ended = runs.get(record.run_id)
    assert ended is not None
    assert ended.end_reason == runs.EXITED
    assert not ended.interrupted


def test_the_command_knows_it_runs_in_a_tab_cc_ghostty_opened(
    isolated_home: Path,
) -> None:
    record = runs.create(
        "command", isolated_home, f'echo "${runs.RUN_ID_ENV}" > run-id', "probe"
    )

    _launch(record).wait(10)

    assert (isolated_home / "run-id").read_text().strip() == record.run_id


def test_ctrl_c_reaches_the_command(isolated_home: Path) -> None:
    probe = (
        "import signal; open('sigint', 'w')"
        ".write(str(signal.getsignal(signal.SIGINT) is signal.SIG_IGN))"
    )
    record = runs.create("command", isolated_home, f'python3 -c "{probe}"', "probe")

    _launch(record).wait(10)

    assert (isolated_home / "sigint").read_text() == "False"


def test_a_signal_leaves_the_tab_restorable(isolated_home: Path) -> None:
    record = runs.create("command", isolated_home, "sleep 30", "server")
    process = _launch(record)
    _wait(lambda: (runs.get(record.run_id) or record).running)

    process.send_signal(signal.SIGHUP)
    process.wait(10)

    ended = runs.get(record.run_id)
    assert ended is not None
    assert ended.end_reason == runs.INTERRUPTED
    assert ended.interrupted
    (candidate,) = restore.from_runs(0)
    assert candidate.session_id == f"run:{record.run_id}"


def test_restore_restarts_a_command_tab(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    record = runs.create("command", isolated_home, "npm run dev", "dev")
    record.pid, record.ended_at, record.end_reason = 1, time.time(), runs.INTERRUPTED
    record.save()
    opened: list[list[str]] = []

    class Backend:
        def available(self) -> bool:
            return True

        def open_tabs(self, commands: list[str], target: str) -> None:
            opened.append(list(commands))

        def caller_window_tabs(self) -> int | None:
            return None

    monkeypatch.setattr("cc_ghostty.ghostty.backend", Backend)

    assert main(["restore"]) == 0

    assert len(opened) == 1
    assert record.run_id in opened[0][0]
    assert runs.get(record.run_id).command == "npm run dev"  # type: ignore[union-attr]


def test_closed_and_exited_tabs_are_not_restored(isolated_home: Path) -> None:
    for reason in (runs.EXITED, "closed"):
        record = runs.create("command", isolated_home, "make", reason)
        record.pid, record.ended_at, record.end_reason = 1, time.time(), reason
        record.save()

    assert restore.from_runs(0) == []


def test_a_claude_tab_without_session_yet_is_not_restored(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "claude", "api")
    record.pid, record.ended_at, record.end_reason = 1, time.time(), runs.INTERRUPTED
    record.save()

    assert restore.from_runs(0) == []


def test_a_claude_tab_restores_its_session(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "claude", "api", session_id="s-1")
    record.pid, record.ended_at, record.end_reason = 1, time.time(), runs.INTERRUPTED
    record.save()
    hooked = restore.Candidate("s-1", str(isolated_home), None, time.time())

    (candidate,) = restore.merge(restore.from_runs(0), [hooked])

    assert (candidate.session_id, candidate.run_id) == ("s-1", record.run_id)


def test_quitting_claude_closes_its_tab(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "true", "api")
    process = subprocess.Popen(
        selfcmd.argv("exec-run", record.run_id),
        env={**os.environ, "SHELL": "/bin/sh"},
        stdout=subprocess.DEVNULL,
        # A shell left behind would wait on this open stdin: the tab must not.
        stdin=subprocess.PIPE,
    )

    assert process.wait(10) == 0
    assert runs.get(record.run_id).end_reason == runs.EXITED  # type: ignore[union-attr]


def test_a_failed_claude_leaves_a_shell(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "exit 3", "api")
    process = subprocess.Popen(
        selfcmd.argv("exec-run", record.run_id),
        env={**os.environ, "SHELL": "/bin/sh"},
        stdout=subprocess.DEVNULL,
        stdin=subprocess.PIPE,
    )

    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(2)
    process.communicate(b"exit\n", timeout=10)


def _open_tab(isolated_home: Path, name: str) -> runs.RunRecord:
    record = runs.create("command", isolated_home, "npm run dev", name)
    record.pid = os.getpid()
    record.proc_start = procs.proc_start(record.pid)
    record.save()
    return record


@pytest.mark.parametrize("query", ["web", "▶ web", "▶web", "{id}", "run:{id}"])
def test_find_a_command_tab_as_ps_shows_it(isolated_home: Path, query: str) -> None:
    record = _open_tab(isolated_home, "web")

    (found,) = runs.find(query.format(id=record.run_id))

    assert found.run_id == record.run_id


def test_find_a_tab_left_as_a_shell_once_its_command_is_over(
    isolated_home: Path,
) -> None:
    record = _open_tab(isolated_home, "web")
    record.ended_at, record.end_reason = time.time(), runs.EXITED
    record.save()

    (found,) = runs.find("web")

    assert found.run_id == record.run_id
    assert not found.running


def test_find_prefers_the_tab_still_running_its_command(isolated_home: Path) -> None:
    over = _open_tab(isolated_home, "web")
    over.ended_at, over.end_reason = time.time(), runs.EXITED
    over.save()
    running = _open_tab(isolated_home, "web")

    assert [r.run_id for r in runs.find("web")] == [running.run_id]
