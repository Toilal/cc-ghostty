from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from cc_tty import (
    claude,
    locks,
    procs,
    registry,
    restore,
    runs,
    selfcmd,
    sessions,
    state,
)
from cc_tty.cli import main
from cc_tty.commands import exec_run
from tests.conftest import FakeClock


def _exec_run(run_id: str) -> list[str]:
    """`exec-run` in a child Python, without the detached `settle` a signal starts:
    the test's own stub does not reach the child."""
    code = (
        f"import sys; sys.path.insert(0, {str(selfcmd.SRC)!r}); "
        "from cc_tty import runs; runs.settle_later = lambda: None; "
        f"from cc_tty.cli import main; sys.exit(main(['exec-run', {run_id!r}]))"
    )
    return [sys.executable, "-I", "-c", code]


def _launch(
    record: runs.RunRecord,
    stdin: int = subprocess.DEVNULL,
    stdout: int = subprocess.DEVNULL,
    shell: str = "/bin/sh",
) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        _exec_run(record.run_id),
        env={**os.environ, "SHELL": shell},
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
def test_the_command_knows_it_runs_in_a_tab_cc_tty_opened(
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


def _prompted(isolated_home: Path) -> runs.RunRecord:
    return runs.create(
        "claude", isolated_home, "claude --name api", "api", prompt="Fix the login"
    )


def _transcript(isolated_home: Path, session_id: str, *entries: dict[str, Any]) -> None:
    project = isolated_home / ".claude" / "projects" / "-work-api"
    project.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(entry) for entry in entries]
    (project / f"{session_id}.jsonl").write_text("\n".join(lines) + "\n")


STARTED = (
    {"type": "custom-title", "customTitle": "api"},
    {"type": "mode", "mode": "normal"},
    {"type": "user", "isMeta": True, "message": {"content": "<context>"}},
)


def test_a_claude_tab_keeps_its_first_prompt_until_its_session_has_taken_it(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    record = _prompted(isolated_home)
    session = claude.LiveSession("s1", 4243, "/work/api", None, None)
    monkeypatch.setattr(exec_run, "time", FakeClock())
    monkeypatch.setattr(exec_run, "_claude_session", lambda pid: session)

    exec_run._follow_claude(record, _Child(polls=1))  # type: ignore[arg-type]
    _transcript(isolated_home, "s1", *STARTED)
    exec_run._follow_claude(record, _Child(polls=1))  # type: ignore[arg-type]

    followed = runs.get(record.run_id)
    assert followed is not None
    assert (followed.session_id, followed.prompt) == ("s1", "Fix the login")
    assert followed.command_line == "claude --name api -- 'Fix the login'"


def test_a_claude_tab_forgets_its_first_prompt_once_its_session_has_taken_it(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    record = _prompted(isolated_home)
    session = claude.LiveSession("s1", 4243, "/work/api", None, None)
    monkeypatch.setattr(exec_run, "time", FakeClock())
    monkeypatch.setattr(exec_run, "_claude_session", lambda pid: session)
    taken = {"type": "user", "message": {"content": "Fix the login"}}
    _transcript(isolated_home, "s1", *STARTED, taken)

    exec_run._follow_claude(record, _Child(polls=1))  # type: ignore[arg-type]

    followed = runs.get(record.run_id)
    assert followed is not None
    assert (followed.session_id, followed.prompt) == ("s1", None)
    assert followed.command_line == "claude --name api"
    assert "Fix the login" not in runs._path(record.run_id).read_text()


def test_a_session_followed_while_another_process_ends_the_tab_keeps_both(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    monkeypatch.setattr(locks, "time", time)
    monkeypatch.setattr(exec_run, "time", FakeClock())
    monkeypatch.setattr(exec_run, "_claude_session", lambda pid: _live("s1"))
    record = runs.create("claude", isolated_home, "claude", "api")
    read_by_the_follower = runs._from_data
    closing: list[threading.Thread] = []

    def from_data(data: Any, path: Path) -> runs.RunRecord | None:
        if not closing:
            closing.append(threading.Thread(target=runs.mark_closed, args=(record,)))
            closing[0].start()
            closing[0].join(0.2)
        return read_by_the_follower(data, path)

    monkeypatch.setattr(runs, "_from_data", from_data)

    exec_run._follow_claude(record, _Child(polls=1))  # type: ignore[arg-type]
    closing[0].join()

    after = runs.get(record.run_id)
    assert after is not None
    assert (after.session_id, after.end_reason) == ("s1", registry.CLOSED)


def test_the_end_of_the_command_leaves_the_end_a_close_recorded(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, "make", "build")
    runs.mark_closed(record)

    assert not runs.end(record.run_id, runs.EXITED)

    after = runs.get(record.run_id)
    assert after is not None
    assert after.end_reason == registry.CLOSED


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


def _tree(monkeypatch: pytest.MonkeyPatch, parents: dict[int, int]) -> None:
    monkeypatch.setattr(
        procs,
        "info",
        lambda pid: procs.ProcInfo(parents[pid], "x", "0") if pid in parents else None,
    )


@pytest.mark.parametrize("nested_first", [True, False])
def test_a_tab_follows_its_interactive_session_not_a_non_interactive_one_below_it(
    monkeypatch: pytest.MonkeyPatch, nested_first: bool
) -> None:
    _tree(monkeypatch, {400: 300, 300: 200, 200: 100})
    entries = [
        claude.LiveSession("scripted", 400, "/work/api", None, "sdk"),
        claude.LiveSession("mine", 300, "/work/api", None, "interactive"),
    ]
    listed = entries if nested_first else entries[::-1]
    monkeypatch.setattr(claude, "live_sessions", lambda dirs: listed)

    found = exec_run._claude_session(100)

    assert found is not None
    assert found.session_id == "mine"


@pytest.mark.parametrize("nested_first", [True, False])
def test_of_two_interactive_sessions_a_tab_follows_the_nearest_to_its_process(
    monkeypatch: pytest.MonkeyPatch, nested_first: bool
) -> None:
    _tree(monkeypatch, {500: 400, 400: 300, 300: 200, 200: 100})
    entries = [
        claude.LiveSession("nested", 500, "/work/api", None, None),
        claude.LiveSession("mine", 300, "/work/api", None, "interactive"),
    ]
    listed = entries if nested_first else entries[::-1]
    monkeypatch.setattr(claude, "live_sessions", lambda dirs: listed)

    found = exec_run._claude_session(100)

    assert found is not None
    assert found.session_id == "mine"


def test_a_tab_whose_only_session_is_a_background_job_follows_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tree(monkeypatch, {300: 200, 200: 100})
    job = claude.LiveSession("job", 300, "/work/api", None, "bg", job_id="j1")
    monkeypatch.setattr(claude, "live_sessions", lambda dirs: [job])

    assert exec_run._claude_session(100) is None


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

    monkeypatch.setattr("cc_tty.terminals.backend", Backend)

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


def test_a_tab_record_keeps_a_key_a_later_version_stored_through_a_change(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, "make", "build")
    path = runs._path(record.run_id)
    stored = json.loads(path.read_text())
    path.write_text(json.dumps({**stored, "added_later": ["by a later version"]}))

    runs.mark_closed(runs.get(record.run_id))

    after = json.loads(path.read_text())
    assert after["added_later"] == ["by a later version"]
    assert after["end_reason"] == "closed"
    assert "other" not in after

    runs.get(record.run_id).save()
    assert json.loads(path.read_text()) == after


def test_a_tab_record_with_invalid_utf8_reads_as_absent_and_is_pruned_once_old(
    isolated_home: Path,
) -> None:
    kept = runs.create("command", isolated_home, "make", "kept")
    broken = runs.runs_dir() / "broken.json"
    broken.write_bytes(b'{"run_id": "broken", "name": "\xff"}')

    assert runs.get("broken") is None
    assert [r.run_id for r in runs.all_records()] == [kept.run_id]

    long_ago = time.time() - 20 * DAY
    os.utime(broken, (long_ago, long_ago))
    runs.prune(14 * DAY)

    assert not broken.exists()
    assert [r.run_id for r in runs.all_records()] == [kept.run_id]


def test_a_tab_gone_with_no_end_then_reopened_stays_interrupted_until_it_starts(
    isolated_home: Path,
) -> None:
    lost_at = time.time() - 3600
    record = runs.create("command", isolated_home, "npm run dev", "dev")
    record.pid, record.lost_at = DEAD_PID, lost_at
    record.terminal_pid, record.terminal_start = os.getpid(), "1"

    record.reopen()

    assert record.interrupted
    assert (record.ended_at, record.end_reason) == (lost_at, runs.INTERRUPTED)
    assert (record.pid, record.lost_at, record.terminal_pid) == (None, None, None)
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
    (isolated_home / ".bash_history").write_text("echo before\n")
    (isolated_home / ".bashrc").write_text("HISTFILE=$HOME/.bash_history\n")
    argv, env = exec_run.shell_after("/bin/bash", "npm run dev -- --port 3000", "dev")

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
    argv, env = exec_run.shell_after("/usr/bin/zsh", "make serve", "serve")

    assert argv == ["/usr/bin/zsh"]
    assert env["CC_TTY_HISTORY"] == "make serve"
    zdotdir = Path(env["ZDOTDIR"])
    assert (zdotdir / ".zshrc").read_text() == exec_run.ZSHRC
    assert env["CC_TTY_ZDOTDIR"] == ""


def test_another_shell_is_left_as_is() -> None:
    argv, env = exec_run.shell_after("/bin/dash", "make serve", "serve")

    assert argv == ["/bin/dash"]
    assert "CC_TTY_HISTORY" not in env
    assert "CC_TTY_TITLE" not in env


def test_fish_gets_the_title_once_its_config_is_read() -> None:
    argv, env = exec_run.shell_after("/usr/bin/fish", "make serve", "serve\x1b]2;x")

    assert argv == ["/usr/bin/fish", "-C", exec_run.FISH_INIT]
    assert env["CC_TTY_TITLE"] == "serve]2;x"


def _titles(argv: list[str], env: dict[str, str], lines: list[str]) -> list[str]:
    """The titles a shell gives its terminal as `lines` are typed, each once the
    prompt (`READY`) is back."""
    import pty
    import re
    import select

    master, slave = pty.openpty()
    shell = subprocess.Popen(argv, env=env, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    out = b""

    def prompts(count: int) -> None:
        nonlocal out
        deadline = time.monotonic() + 10
        while out.count(b"READY") < count and time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    out += os.read(master, 4096)
                except OSError:
                    return
        # The rest of the prompt, drawn after the marker.
        while select.select([master], [], [], 0.2)[0]:
            try:
                out += os.read(master, 4096)
            except OSError:
                return

    prompts(1)
    for count, line in enumerate(lines, start=2):
        os.write(master, line.encode() + b"\r")
        prompts(count)
    os.write(master, b"exit\r")
    # Read on until the shell is gone: macOS's small pty buffer, once full, would
    # block it before it reads `exit`.
    deadline = time.monotonic() + 10
    while shell.poll() is None and time.monotonic() < deadline:
        if select.select([master], [], [], 0.1)[0]:
            try:
                if not os.read(master, 4096):
                    break
            except OSError:
                break
    shell.wait(timeout=10)
    os.close(master)
    titles = re.findall(rb"\x1b\][02];([^\x07]*)\x07", out)
    return [title.decode() for title in titles]


def _changes(titles: list[str]) -> list[str]:
    """The titles one after the other, a title drawn again in a row counted once."""
    return [t for i, t in enumerate(titles) if i == 0 or t != titles[i - 1]]


TYPED = ["make serve", "", "git status --short --branch", "echo done"]
TITLES = [
    "■ serve",
    "▶ serve",
    "■ serve",
    "■ serve",
    "▶ git status --short",
    "■ serve",
    "▶ echo done",
    "■ serve",
]


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_a_stopped_command_tab_s_bash_keeps_its_title(isolated_home: Path) -> None:
    # Ubuntu's prompt titles the terminal itself. The marker comes from
    # PROMPT_COMMAND: bash 3.2's readline (macOS) draws PS1 again at each key typed.
    (isolated_home / ".bashrc").write_text(
        "PROMPT_COMMAND='printf READY'\n"
        "PS1='\\[\\e]0;\\u@\\h: \\w\\a\\]$ '\nmake() { :; }\n"
    )
    argv, env = exec_run.shell_after(shutil.which("bash") or "", "make serve", "serve")

    titles = [t for t in _titles(argv, env, TYPED) if "@" not in t]

    assert _changes(titles) == _changes(TITLES)


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_a_debug_trap_of_the_user_s_own_is_left_alone(isolated_home: Path) -> None:
    (isolated_home / ".bashrc").write_text(
        "PS1='READY$ '\ntrap 'echo -n' DEBUG\nmake() { :; }\n"
    )
    argv, env = exec_run.shell_after(shutil.which("bash") or "", "make serve", "serve")

    assert set(_titles(argv, env, TYPED)) == {"■ serve"}


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("zsh") is None, reason="no zsh")
def test_a_stopped_command_tab_s_zsh_keeps_its_title(isolated_home: Path) -> None:
    # A prompt that titles the terminal at each prompt and command, as Oh My Zsh does.
    (isolated_home / ".zshrc").write_text(
        "PROMPT='READY%% '\nmake() { :; }\n"
        "precmd() { print -n $'\\e]2;own\\a' }\n"
        "preexec() { print -n $'\\e]2;own\\a' }\n"
    )
    argv, env = exec_run.shell_after(shutil.which("zsh") or "", "make serve", "serve")

    titles = [t for t in _titles(argv, env, TYPED) if t != "own"]

    assert titles == TITLES


@pytest.mark.spawns
@pytest.mark.skipif(shutil.which("fish") is None, reason="no fish")
def test_a_stopped_command_tab_s_fish_keeps_its_title(isolated_home: Path) -> None:
    config = isolated_home / ".config" / "fish" / "config.fish"
    config.parent.mkdir(parents=True)
    config.write_text(
        "function fish_prompt; echo -n 'READY> '; end\nfunction make; end\n"
    )
    argv, env = exec_run.shell_after(shutil.which("fish") or "", "make serve", "serve")

    titles = _titles(argv, env, TYPED)

    assert titles[-1:] == ["■ serve"]
    assert "▶ serve" in titles
    assert "▶ git status --short" in titles


BAD_IDS = ["../outside", "nested/inside", "..", ""]


def _run_file_at(run_id: str, isolated_home: Path) -> Path:
    """A well-formed record where a path built from `run_id` would land: its command
    leaves a marker when run."""
    path = runs.runs_dir() / f"{run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = runs.create("command", isolated_home, "touch ran", "decoy", save=False)
    path.write_text(json.dumps(asdict(record)))
    return path


@pytest.mark.parametrize("run_id", BAD_IDS)
def test_a_run_id_that_is_no_file_name_reads_as_no_record(
    isolated_home: Path, run_id: str
) -> None:
    _run_file_at(run_id, isolated_home)

    assert runs.get(run_id) is None


@pytest.mark.parametrize("run_id", BAD_IDS)
def test_a_run_id_that_is_no_file_name_is_never_written(
    isolated_home: Path, run_id: str
) -> None:
    path = _run_file_at(run_id, isolated_home)
    before = path.read_text()
    record = runs.create("command", isolated_home, "true", save=False)
    record.run_id = run_id

    with pytest.raises(state.InvalidId):
        record.save()
    with pytest.raises(state.InvalidId):
        runs.mark_closed(record)

    assert path.read_text() == before


@pytest.mark.parametrize("run_id", BAD_IDS)
def test_exec_run_refuses_a_run_id_that_is_no_file_name(
    isolated_home: Path, run_id: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _run_file_at(run_id, isolated_home)
    before = path.read_text()

    code = main(["exec-run", run_id])

    assert code == 1
    assert "no run" in capsys.readouterr().err
    assert path.read_text() == before
    assert not (isolated_home / "ran").exists()


def test_a_record_naming_another_file_as_its_run_reads_as_absent(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, "true", save=False)
    path = runs.runs_dir() / f"{record.run_id}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({**asdict(record), "run_id": "../outside"}))

    assert runs.get(record.run_id) is None
    assert runs.all_records() == []
    assert str(path) in state.rejected_log().read_text()


def test_the_run_ids_cc_tty_gives_name_a_record(isolated_home: Path) -> None:
    record = runs.create("command", isolated_home, "true")

    assert state.is_id(record.run_id)
    assert runs.get(record.run_id) == record


ESC, BEL, CSI, ST = "\x1b", "\x07", "\x9b", "\x9c"
DIRTY_NAMES = [
    f"web{ESC}]2;other title{BEL}",
    f"web{ESC}[2J{ESC}c",
    "web\nserver",
    f"web{CSI}2J{ST}",
    "web\x00\x7f\x85",
    f"\t web {BEL}",
]


def _controls(text: str) -> list[str]:
    return [c for c in text if ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F]


@pytest.mark.parametrize("name", DIRTY_NAMES)
def test_a_record_stores_its_name_without_control_characters(
    isolated_home: Path, name: str
) -> None:
    record = runs.create("command", isolated_home, "true", name)

    stored = runs.get(record.run_id)
    assert stored is not None
    assert _controls(stored.name) == []
    assert stored.name.startswith("web")
    assert stored.name == stored.name.strip()


def test_a_line_break_in_a_name_becomes_a_space(isolated_home: Path) -> None:
    record = runs.create("command", isolated_home, "true", "fix the\r\n\tparser")

    assert record.name == "fix the parser"


def test_a_name_made_of_control_characters_gives_way_to_the_command_s(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, "npm run dev", f"{ESC}{BEL}\n")

    assert record.name == "npm run dev"


def test_a_name_taken_from_the_command_holds_no_control_character(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, f"echo 'a\nb{ESC}[2J' c")

    assert record.name == "echo a b[2J c"


@pytest.mark.parametrize("name", [*DIRTY_NAMES, "plain", "café ▶ 日本"])
def test_the_title_sequence_holds_no_control_character_but_its_own(name: str) -> None:
    written = exec_run.title_sequence(name).encode()

    assert written.startswith(b"\x1b]2;")
    assert written.endswith(b"\x07")
    title = written[len(b"\x1b]2;") : -1].decode()
    assert _controls(title) == []
    assert title.startswith(runs.TITLE_PREFIX)


@pytest.mark.spawns
def test_the_launcher_titles_the_tab_of_an_older_record_without_its_control_characters(
    isolated_home: Path,
) -> None:
    record = runs.create("command", isolated_home, "true", "web")
    record.name = f"web{ESC}]2;other title{BEL}{CSI}2J\nserver"
    record.save()

    launcher = _launch(record, stdout=subprocess.PIPE)
    written, _ = launcher.communicate(timeout=10)

    # What follows the sequence is the login shell's, if it prints anything.
    title, end, _ = written.partition(b"\x07")
    assert end
    assert title == f"\x1b]2;{runs.TITLE_PREFIX}web]2;other title2J server".encode()


TRICKY_PROMPT = """it's a \\' test: $(touch pwned) `touch pwned` "$HOME" \\
two lines; touch pwned & 'quoted' \\"""


@pytest.mark.parametrize(
    "shell", ["/bin/bash", "/usr/bin/zsh", "/bin/sh", "dash", "ksh"]
)
def test_an_sh_like_login_shell_parses_the_command_line_itself(shell: str) -> None:
    line = shlex.join(["claude", "--", TRICKY_PROMPT])

    assert exec_run.command_argv(shell, line) == ([shell, "-lc", line], {})


@pytest.mark.parametrize("shell", ["/usr/bin/fish", "/opt/homebrew/bin/nu", "tcsh"])
def test_another_login_shell_gets_the_command_line_in_its_environment(
    shell: str,
) -> None:
    line = shlex.join(["claude", "--", TRICKY_PROMPT])

    argv, env = exec_run.command_argv(shell, line)

    assert argv == [shell, "-lc", exec_run.RELAY]
    assert env == {exec_run.COMMAND_ENV: line}
    # One single-quoted word without a backslash: every shell reads it alike.
    before, script, after = exec_run.RELAY.split("'")
    assert (before, after) == ("exec /bin/sh -c ", "")
    assert "\\" not in script


def _recorder(directory: Path) -> Path:
    """A stand-in for `claude` that writes down its arguments and what is left of
    the launcher's variable."""
    path = directory / "claude-stub"
    path.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "seen = {'args': sys.argv[1:], "
        f"'left': os.environ.get({exec_run.COMMAND_ENV!r})}}\n"
        "json.dump(seen, open('seen.json', 'w'))\n"
    )
    path.chmod(0o700)
    return path


def _login_shell(kind: str, directory: Path) -> str:
    """`/bin/sh`, or a shell that is not sh-like by its name: what such a shell is
    given to parse is plain enough for sh to stand in for it."""
    if kind == "sh":
        return "/bin/sh"
    shell = directory / kind
    shell.symlink_to("/bin/sh")
    return str(shell)


@pytest.mark.spawns
@pytest.mark.parametrize("kind", ["sh", "fish"])
def test_a_prompt_reaches_claude_as_one_argument_whatever_the_login_shell(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path, kind: str
) -> None:
    from cc_tty import delegate

    monkeypatch.setattr(claude, "executable", lambda: str(_recorder(isolated_home)))
    line = delegate.claude_command(isolated_home, "it's \\' api")
    shell = _login_shell(kind, isolated_home)
    record = runs.create("claude", isolated_home, line, "api", prompt=TRICKY_PROMPT)

    assert _launch(record, shell=shell).wait(10) == 0

    seen = json.loads((isolated_home / "seen.json").read_text())
    assert seen["args"] == ["--name", "it's \\' api", "--", TRICKY_PROMPT]
    assert seen["left"] is None
    assert not (isolated_home / "pwned").exists()
