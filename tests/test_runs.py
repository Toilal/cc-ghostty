from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cc_ghostty import claude, procs, restore, runs, selfcmd, sessions
from cc_ghostty.cli import main
from cc_ghostty.commands import exec_run
from tests.conftest import FakeClock


def _exec_run(run_id: str) -> list[str]:
    """`exec-run` in a child Python, without the detached `settle` a signal starts:
    the test's own stub does not reach the child."""
    code = (
        f"import sys; sys.path.insert(0, {str(selfcmd.SRC)!r}); "
        "from cc_ghostty import runs; runs.settle_later = lambda: None; "
        f"from cc_ghostty.cli import main; sys.exit(main(['exec-run', {run_id!r}]))"
    )
    return [sys.executable, "-c", code]


def _launch(
    record: runs.RunRecord,
    stdin: int = subprocess.DEVNULL,
    stdout: int = subprocess.DEVNULL,
) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        _exec_run(record.run_id),
        env={**os.environ, "SHELL": "/bin/sh"},
        stdout=stdout,
        stdin=stdin,
    )


def _wait(predicate, timeout: float = 10) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


@pytest.mark.spawns
def test_a_command_that_exits_ends_deliberately(isolated_home: Path) -> None:
    record = runs.create("command", isolated_home, "true", "quick")

    # Then the tab's shell reads stdin, empty here, and exits.
    _launch(record).wait(10)

    ended = runs.get(record.run_id)
    assert ended is not None
    assert ended.end_reason == runs.EXITED
    assert not ended.interrupted


@pytest.mark.spawns
def test_the_command_knows_it_runs_in_a_tab_cc_ghostty_opened(
    isolated_home: Path,
) -> None:
    record = runs.create(
        "command", isolated_home, f'echo "${runs.RUN_ID_ENV}" > run-id', "probe"
    )

    _launch(record).wait(10)

    assert (isolated_home / "run-id").read_text().strip() == record.run_id


@pytest.mark.spawns
def test_the_command_knows_the_session_that_handed_its_task_over(
    isolated_home: Path,
) -> None:
    record = runs.create(
        "command",
        isolated_home,
        f'echo "${runs.HANDED_OVER_BY_ENV}" > handed-over-by',
        "probe",
        handed_over_by="web-id",
    )

    _launch(record).wait(10)

    assert (isolated_home / "handed-over-by").read_text().strip() == "web-id"


@pytest.mark.spawns
def test_ctrl_c_reaches_the_command(isolated_home: Path) -> None:
    probe = (
        "import signal; open('sigint', 'w')"
        ".write(str(signal.getsignal(signal.SIGINT) is signal.SIG_IGN))"
    )
    record = runs.create("command", isolated_home, f'python3 -c "{probe}"', "probe")

    _launch(record).wait(10)

    assert (isolated_home / "sigint").read_text() == "False"


@pytest.mark.spawns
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


@pytest.mark.spawns
def test_sigterm_reaches_the_command_and_leaves_the_tab_restorable(
    isolated_home: Path,
) -> None:
    command = (
        "trap 'kill $!; echo term > trapped; exit 0' TERM; sleep 30 & touch ready; wait"
    )
    record = runs.create("command", isolated_home, command, "server")
    process = _launch(record)
    _wait((isolated_home / "ready").exists)

    process.terminate()

    assert process.wait(10) == 128 + signal.SIGTERM
    _wait((isolated_home / "trapped").exists)
    assert (isolated_home / "trapped").read_text() == "term\n"
    ended = runs.get(record.run_id)
    assert ended is not None
    assert ended.end_reason == runs.INTERRUPTED


class _Child:
    """A tab's process still running for `polls` polls."""

    pid = 4242

    def __init__(self, polls: int) -> None:
        self.polls = polls

    def poll(self) -> int | None:
        self.polls -= 1
        return None if self.polls >= 0 else 0


def _live(session_id: str) -> claude.LiveSession:
    return claude.LiveSession(session_id, 4243, "/work/api", "/home/user/.claude", None)


def test_a_claude_tab_follows_its_session_across_a_clear(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    record = runs.create("claude", isolated_home, "claude", "api")
    answers = iter([None, _live("s1"), _live("s1"), _live("s2")])
    monkeypatch.setattr(exec_run, "time", FakeClock())
    monkeypatch.setattr(sessions, "known_config_dirs", lambda: [None])
    monkeypatch.setattr(exec_run, "_claude_session", lambda pid: next(answers))

    exec_run._follow_claude(record, _Child(polls=4))  # type: ignore[arg-type]

    followed = runs.get(record.run_id)
    assert followed is not None
    assert (followed.session_id, followed.config_dir) == ("s2", "/home/user/.claude")


def test_a_claude_tab_stops_following_once_its_run_ended(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    record = runs.create("claude", isolated_home, "claude", "api")
    record.ended_at, record.end_reason = time.time(), runs.INTERRUPTED
    record.save()
    monkeypatch.setattr(exec_run, "time", FakeClock())
    monkeypatch.setattr(sessions, "known_config_dirs", lambda: [None])
    monkeypatch.setattr(exec_run, "_claude_session", lambda pid: _live("s1"))
    child = _Child(polls=10)

    exec_run._follow_claude(record, child)  # type: ignore[arg-type]

    assert child.polls == 9
    assert runs.get(record.run_id).session_id is None  # type: ignore[union-attr]


def test_the_claude_session_of_a_tab_is_found_up_its_process_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parents = {300: 200, 200: 100}
    monkeypatch.setattr(
        claude,
        "live_sessions",
        lambda dirs: [
            claude.LiveSession("elsewhere", 900, "/work/web", None, None),
            claude.LiveSession("mine", 300, "/work/api", None, None),
        ],
    )
    monkeypatch.setattr(
        procs,
        "info",
        lambda pid: procs.ProcInfo(parents[pid], "x", "0") if pid in parents else None,
    )

    found = exec_run._claude_session(100)

    assert found is not None
    assert found.session_id == "mine"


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


DEAD_PID = 2**22 + 1
DAY = 86400


def _written(record: runs.RunRecord, written_at: float) -> None:
    os.utime(runs._path(record.run_id), (written_at, written_at))


def test_prune_keeps_a_tab_gone_with_no_recorded_end_until_it_is_dated(
    isolated_home: Path,
) -> None:
    now = time.time()
    crashed = runs.create("command", isolated_home, "npm run dev", "dev")
    crashed.pid = DEAD_PID
    crashed.save()
    _written(crashed, now - 20 * DAY)

    runs.prune(14 * DAY)

    assert [r.run_id for r in runs.all_records()] == [crashed.run_id]

    runs.note_lost(crashed.run_id, now - 20 * DAY)
    runs.prune(14 * DAY)

    assert runs.all_records() == []


def test_prune_removes_a_tab_ended_long_ago_and_one_never_started(
    isolated_home: Path,
) -> None:
    now = time.time()
    ended = runs.create("command", isolated_home, "make", "ended")
    ended.pid, ended.ended_at, ended.end_reason = DEAD_PID, now - 20 * DAY, runs.EXITED
    ended.save()
    never_started = runs.create("command", isolated_home, "make", "never")
    _written(never_started, now - 20 * DAY)
    recent = runs.create("command", isolated_home, "make", "recent")
    recent.pid, recent.ended_at, recent.end_reason = DEAD_PID, now - DAY, runs.EXITED
    recent.save()

    runs.prune(14 * DAY)

    assert [r.name for r in runs.all_records()] == ["recent"]


def test_a_tab_gone_with_no_end_then_reopened_stays_interrupted_until_it_starts(
    isolated_home: Path,
) -> None:
    lost_at = time.time() - 3600
    record = runs.create("command", isolated_home, "npm run dev", "dev")
    record.pid, record.lost_at = DEAD_PID, lost_at
    record.ghostty_pid, record.ghostty_start = os.getpid(), "1"

    record.reopen()

    assert record.interrupted
    assert (record.ended_at, record.end_reason) == (lost_at, runs.INTERRUPTED)
    assert (record.pid, record.lost_at, record.ghostty_pid) == (None, None, None)
    assert record.awaited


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


@pytest.mark.spawns
def test_quitting_claude_closes_its_tab(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "true", "api")
    # A shell left behind would wait on this open stdin: the tab must not.
    process = _launch(record, stdin=subprocess.PIPE)

    assert process.wait(10) == 0
    assert runs.get(record.run_id).end_reason == runs.EXITED  # type: ignore[union-attr]


@pytest.mark.spawns
def test_a_failed_claude_leaves_a_shell(isolated_home: Path) -> None:
    record = runs.create("claude", isolated_home, "exit 3", "api")
    process = _launch(record, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    out, _ = process.communicate(b"echo still-here\nexit\n", timeout=10)

    assert b"still-here" in out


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


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_a_command_tab_s_bash_has_the_command_in_its_history(
    isolated_home: Path,
) -> None:
    from cc_ghostty.commands.exec_run import shell_with_history

    (isolated_home / ".bash_history").write_text("echo before\n")
    (isolated_home / ".bashrc").write_text("HISTFILE=$HOME/.bash_history\n")
    argv, env = shell_with_history("/bin/bash", "npm run dev -- --port 3000")

    done = subprocess.run(
        [*argv, "-i"],
        env=env,
        input="history 3\nexit\n",
        capture_output=True,
        text=True,
        timeout=10,
    )

    listed = [line.split(None, 1)[1] for line in done.stdout.splitlines() if line]
    assert listed == ["echo before", "npm run dev -- --port 3000", "history 3"]


def test_a_command_tab_s_zsh_relays_to_the_user_s_rc_files(isolated_home: Path) -> None:
    from cc_ghostty.commands import exec_run

    argv, env = exec_run.shell_with_history("/usr/bin/zsh", "make serve")

    assert argv == ["/usr/bin/zsh"]
    assert env["CC_GHOSTTY_HISTORY"] == "make serve"
    zdotdir = Path(env["ZDOTDIR"])
    assert (zdotdir / ".zshrc").read_text() == exec_run.ZSHRC
    assert env["CC_GHOSTTY_ZDOTDIR"] == ""


def test_another_shell_is_left_as_is() -> None:
    from cc_ghostty.commands.exec_run import shell_with_history

    argv, env = shell_with_history("/usr/bin/fish", "make serve")

    assert argv == ["/usr/bin/fish"]
    assert "CC_GHOSTTY_HISTORY" not in env
