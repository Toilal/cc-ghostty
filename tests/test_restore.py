from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

import pytest

from cc_ghostty import claude, procs, registry, restore, runs
from cc_ghostty.cli import main
from tests.conftest import write_account, write_transcript

DEAD_PID = 2**22 + 1


def _dead_record(session_id, cwd, config_dir=None, **kwargs):
    record = registry.SessionRecord(
        session_id=session_id,
        cwd=cwd,
        config_dir=config_dir,
        claude_pid=DEAD_PID,
        **kwargs,
    )
    record.save()
    return record


def test_from_registry_keeps_killed_sessions_only(isolated_home):
    claude_dir = isolated_home / ".claude"
    now = time.time()
    write_transcript(claude_dir, "killed", "/repo", title="api", mtime=now)
    _dead_record("killed", "/repo")
    _dead_record("exited", "/repo", ended_at=now, end_reason="prompt_input_exit")

    candidates = restore.from_registry(since=now - 60)

    assert [(c.session_id, c.title) for c in candidates] == [("killed", "api")]


@pytest.mark.parametrize("reason", ["resume", "clear", "logout", "a_later_reason"])
def test_a_session_left_for_any_reason_but_a_signal_is_not_restored(
    isolated_home, reason
):
    _dead_record("left", "/repo", ended_at=time.time(), end_reason=reason)

    assert restore.from_registry(since=0) == []
    assert restore.from_registry(since=0, closed=True) == []
    assert restore.from_transcripts(since=0, config_dirs=[None]) == []


def test_a_signalled_session_and_one_with_no_end_are_restored(isolated_home):
    _dead_record("signalled", "/repo", ended_at=time.time(), end_reason="other")
    _dead_record("no-end", "/repo")

    found = restore.from_registry(since=0)

    assert sorted(c.session_id for c in found) == ["no-end", "signalled"]


def test_from_registry_skips_sessions_live_in_claude_registry(isolated_home):
    import json
    import os

    sessions = isolated_home / ".claude" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / f"{os.getpid()}.json").write_text(
        json.dumps({"pid": os.getpid(), "sessionId": "s1"})
    )
    _dead_record("s1", "/repo", ended_at=time.time(), end_reason="other")

    assert restore.from_registry(since=0) == []


def test_off_linux_a_stale_entry_whose_pid_was_reused_is_restored(
    isolated_home, fake_ps
):
    sessions = isolated_home / ".claude" / "sessions"
    sessions.mkdir(parents=True)
    entry = sessions / "4242.json"
    entry.write_text(json.dumps({"pid": 4242, "sessionId": "crashed"}))
    before_the_reboot = time.time() - 3600
    os.utime(entry, (before_the_reboot, before_the_reboot))
    fake_ps.processes[4242] = (1, "00:03", "/bin/sleep")
    write_transcript(isolated_home / ".claude", "crashed", "/repo", title="api")
    _dead_record("crashed", "/repo", started_at=before_the_reboot - 60)

    candidates = restore.from_registry(since=0)

    assert [c.session_id for c in candidates] == ["crashed"]


DAY = 86400


def _no_read(monkeypatch, *paths):
    """Fail the test when a transcript is read: in full, or `paths` opened."""
    monkeypatch.setattr(
        claude, "read_transcript", lambda path: pytest.fail(f"{path} read")
    )
    real_open = Path.open

    def guarded_open(self, *args, **kwargs):
        if self in paths:
            pytest.fail(f"{self} opened")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)


def test_a_session_ended_before_since_is_skipped_unlooked_for(
    isolated_home, monkeypatch
):
    now = time.time()
    write_transcript(isolated_home / ".claude", "old", "/repo", title="api")
    _dead_record("old", "/repo", ended_at=now - 3 * DAY, end_reason="other")
    _no_read(monkeypatch)
    for name in ("find_transcript", "transcript_title"):
        monkeypatch.setattr(
            claude, name, lambda *a, name=name: pytest.fail(f"{name} called")
        )

    assert restore.from_registry(since=now - DAY) == []


def test_a_crash_whose_transcript_is_older_than_since_is_dropped_unread(
    isolated_home, monkeypatch
):
    now = time.time()
    path = write_transcript(
        isolated_home / ".claude", "old", "/repo", title="api", mtime=now - 2 * DAY
    )
    _dead_record("old", "/repo", started_at=now - 3 * DAY)
    _no_read(monkeypatch, path)

    assert restore.from_registry(since=now - DAY) == []


def test_a_crash_long_after_the_start_is_dated_by_its_transcript(
    isolated_home, monkeypatch
):
    now = time.time()
    written = now - 600
    write_transcript(
        isolated_home / ".claude", "s1", "/repo", title="api", mtime=written
    )
    _dead_record("s1", "/repo", started_at=now - 3 * DAY)
    _no_read(monkeypatch)

    (candidate,) = restore.from_registry(since=now - DAY)

    assert candidate.interrupted_at == pytest.approx(written)
    assert candidate.title == "api"


def test_a_crash_without_transcript_is_dated_by_its_start(isolated_home):
    started = time.time() - 600
    _dead_record("s1", "/repo", started_at=started)

    (candidate,) = restore.from_registry(since=time.time() - DAY)

    assert candidate.interrupted_at == started
    assert candidate.title is None


def test_a_custom_title_wins_over_an_ai_title_set_after_it(isolated_home):
    path = write_transcript(isolated_home / ".claude", "s1", "/repo", title="mine")
    with path.open("a") as transcript:
        transcript.write(json.dumps({"type": "ai-title", "aiTitle": "theirs"}) + "\n")
    _dead_record("s1", "/repo")

    (candidate,) = restore.from_registry(since=0)

    assert candidate.title == "mine"


def test_list_json_of_sessions_in_and_out_of_since(isolated_home, capsys):
    now = time.time()
    claude_dir = isolated_home / ".claude"
    write_transcript(claude_dir, "crashed", "/repo/a", title="api", mtime=now - 300)
    _dead_record("crashed", "/repo/a", started_at=now - 3 * DAY)
    write_transcript(claude_dir, "ended", "/repo/b", title="web", mtime=now - 290)
    _dead_record("ended", "/repo/b", ended_at=now - 280, end_reason="other")
    write_transcript(claude_dir, "stale", "/repo/c", title="old", mtime=now - DAY * 2)
    _dead_record("stale", "/repo/c", started_at=now - 3 * DAY)
    _dead_record("gone", "/repo/d", ended_at=now - 2 * DAY, end_reason="other")

    main(["list", "--no-summary", "--json"])

    listed = json.loads(capsys.readouterr().out)
    assert [(c["session_id"], c["title"]) for c in listed] == [
        ("crashed", "api"),
        ("ended", "web"),
    ]
    assert listed[0]["interrupted_at"] == pytest.approx(now - 300)
    assert listed[1]["interrupted_at"] == pytest.approx(now - 280)


def test_from_transcripts_ignores_non_interactive_sessions(isolated_home):
    claude_dir = isolated_home / ".claude"
    write_transcript(claude_dir, "interactive", "/repo")
    write_transcript(claude_dir, "probe", "/tmp/probe", entrypoint="sdk-cli")

    candidates = restore.from_transcripts(since=0, config_dirs=[None])

    assert [c.session_id for c in candidates] == ["interactive"]


def test_last_batch_keeps_sessions_interrupted_together():
    def candidate(session_id, at):
        return restore.Candidate(
            session_id=session_id, cwd="/", config_dir=None, interrupted_at=at
        )

    batch = restore.last_batch(
        [candidate("early", 1000), candidate("a", 5000), candidate("b", 5030)],
        window=120,
    )

    assert [c.session_id for c in batch] == ["a", "b"]


def test_filter_account_matches_email_substring(isolated_home, tmp_path):
    work_dir = tmp_path / "work"
    write_account(isolated_home / ".claude.json", "me@gmail.com")
    write_account(work_dir / ".claude.json", "me@company.com")
    personal = restore.Candidate("p", "/", None, 0)
    work = restore.Candidate("w", "/", str(work_dir), 0)

    assert restore.filter_account([personal, work], "company.com") == [work]


def test_resume_command_selects_account():
    with_dir = restore.Candidate("abc", "/my repo", "/cfg/work", 0)
    default = restore.Candidate("def", "/repo", None, 0)

    assert restore.resume_command(with_dir) == (
        "cd '/my repo' && export CLAUDE_CONFIG_DIR=/cfg/work && claude --resume abc"
    )
    assert "unset CLAUDE_CONFIG_DIR" in restore.resume_command(default)


ALIVE = {"ghostty_pid": os.getpid(), "ghostty_start": procs.proc_start(os.getpid())}
CRASHED = {"ghostty_pid": DEAD_PID, "ghostty_start": "1"}


def _signalled(home, session_id, ended_ago, ghostty):
    write_transcript(home / ".claude", session_id, "/repo", mtime=time.time())
    return _dead_record(
        session_id,
        "/repo",
        ended_at=time.time() - ended_ago,
        end_reason=registry.SIGNALLED,
        **ghostty,
    )


def test_a_tab_closed_in_a_running_ghostty_is_not_restored(isolated_home):
    _signalled(isolated_home, "closed-tab", 60, ALIVE)
    _signalled(isolated_home, "crashed", 60, CRASHED)

    runs.settle_closed_tabs()

    assert registry.get("closed-tab").end_reason == registry.TAB_CLOSED
    assert [c.session_id for c in restore.from_registry(since=0)] == ["crashed"]
    closed = restore.from_registry(since=0, closed=True)
    assert [c.session_id for c in closed] == ["closed-tab"]


def test_a_fresh_signalled_end_waits_out_a_shutdown(isolated_home):
    _signalled(isolated_home, "just-ended", 1, ALIVE)

    runs.settle_closed_tabs()

    assert registry.get("just-ended").end_reason == registry.SIGNALLED


def test_a_command_tab_closed_in_a_running_ghostty(isolated_home):
    record = runs.create("command", isolated_home, "npm run dev", "dev")
    record.ended_at, record.end_reason = time.time() - 60, runs.INTERRUPTED
    record.ghostty_pid, record.ghostty_start = ALIVE.values()
    record.save()

    runs.settle_closed_tabs()

    assert not runs.get(record.run_id).interrupted
    assert restore.from_runs(since=0) == []
    assert [c.run_id for c in restore.from_runs(since=0, closed=True)] == [
        record.run_id
    ]


def test_terminal_of_finds_the_ghostty_ancestor(monkeypatch):
    tree = {
        30: procs.ProcInfo(parent=20, comm="claude", start="3"),
        20: procs.ProcInfo(parent=10, comm="bash", start="2"),
        10: procs.ProcInfo(parent=1, comm="ghostty", start="1"),
    }
    monkeypatch.setattr(procs, "info", tree.get)
    monkeypatch.setattr(procs, "_parent_pid", lambda pid: tree[pid].parent)

    assert procs.terminal_of(30) == (10, "1")
    assert procs.terminal_of(10) is None


def _write_conversation(path, entries):
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n")


def test_read_activity_keeps_the_last_prompt_and_reply(tmp_path):
    path = tmp_path / "s.jsonl"
    _write_conversation(
        path,
        [
            {"type": "user", "timestamp": "2026-12-02T16:00:00Z",
             "message": {"content": "fix the login"}},
            {"type": "assistant", "timestamp": "2026-12-02T16:01:00Z",
             "message": {"content": [{"type": "text", "text": "Fixed."}]}},
            {"type": "user", "timestamp": "2026-12-02T16:02:00Z",
             "message": {"content": "<command-name>/clear</command-name>"}},
            {"type": "user", "isMeta": True, "timestamp": "2026-12-02T16:03:00Z",
             "message": {"content": "a reminder"}},
            {"type": "assistant", "isSidechain": True,
             "timestamp": "2026-12-02T17:00:00Z",
             "message": {"content": [{"type": "text", "text": "subagent"}]}},
        ],
    )  # fmt: skip

    activity = claude.read_activity(path)

    assert activity.last_prompt == "fix the login"
    assert activity.last_reply == "Fixed."
    assert (
        activity.last_active
        == datetime.fromisoformat("2026-12-02T16:03:00+00:00").timestamp()
    )


def test_summary_of_a_command_tab_is_its_interruption(isolated_home):
    candidate = restore.Candidate("run:abc", "/repo", None, interrupted_at=1000.0)

    assert restore.summary(candidate) == restore.Summary(1000.0)


def test_long_idle_looks_at_the_latest_session():
    now = 10_000.0
    recent = restore.Summary(now - 600)
    old = restore.Summary(now - 7200)

    assert restore.long_idle([old], now)
    assert not restore.long_idle([old, recent], now)
    assert not restore.long_idle([], now)


def _interrupted_conversation(isolated_home, idle_seconds):
    stamp = datetime.fromtimestamp(time.time() - idle_seconds).astimezone()
    path = write_transcript(isolated_home / ".claude", "s1", "/repo")
    _write_conversation(
        path,
        [{"type": "user", "cwd": "/repo", "timestamp": stamp.isoformat(),
          "message": {"content": "ship the release"}}],
    )  # fmt: skip
    _dead_record("s1", "/repo", ended_at=time.time() - 60, end_reason="other")


def test_list_summarizes_sessions_idle_for_long(isolated_home, capsys):
    _interrupted_conversation(isolated_home, idle_seconds=5 * 3600)

    main(["list"])

    assert "asked: ship the release" in capsys.readouterr().out


def test_list_skips_the_summary_after_a_crash(isolated_home, capsys):
    _interrupted_conversation(isolated_home, idle_seconds=120)

    main(["list"])
    assert "asked:" not in capsys.readouterr().out
    main(["list", "--summary"])
    assert "asked: ship the release" in capsys.readouterr().out


def test_list_no_summary_wins(isolated_home, capsys):
    _interrupted_conversation(isolated_home, idle_seconds=5 * 3600)

    main(["list", "--no-summary", "--json"])

    assert "summary" not in json.loads(capsys.readouterr().out)[0]


def test_settle_waits_then_records_the_closed_tabs(isolated_home, fake_clock):
    _signalled(isolated_home, "closed-tab", 60, ALIVE)

    main(["settle"])

    assert fake_clock.slept > registry.SETTLE_DELAY_SECONDS
    assert registry.get("closed-tab").end_reason == registry.TAB_CLOSED


def test_a_signalled_session_end_settles_later(isolated_home, monkeypatch):
    import io

    _dead_record("s1", "/repo")
    settled = []
    monkeypatch.setattr(runs, "settle_later", lambda: settled.append(True))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"session_id": "s1"})))

    main(["hook", "session-end"])

    assert settled == [True]


def _killed_in_tab(session_id, surface, **kwargs):
    return _dead_record(
        session_id,
        "/repo",
        ended_at=time.time(),
        end_reason="other",
        ghostty_surface_id=surface,
        terminal="ghostty",
        **kwargs,
    )


def test_a_tab_resumes_the_conversation_claude_moved_to_the_background(
    isolated_home,
):
    _killed_in_tab("tab", "0x1", parked_into="job")
    _dead_record("job", "/repo", ended_at=time.time(), end_reason="other")

    (candidate,) = restore.follow_parked(restore.from_registry(0))

    assert (candidate.session_id, candidate.resumes) == ("tab", "job")
    assert "--resume job" in restore.resume_claude_command(candidate)


def test_a_tab_whose_conversation_goes_on_elsewhere_is_not_restored(isolated_home):
    _killed_in_tab("tab", "0x1", parked_into="job")
    _killed_in_tab("other", "0x2")

    found = restore.follow_parked(restore.from_registry(0))

    assert [c.session_id for c in found] == ["other"]


def test_a_tab_cc_ghostty_opened_is_restored_once(isolated_home):
    record = runs.create("command", "/repo", "claude --resume s-1", "op")
    record.pid, record.ended_at, record.end_reason = 1, time.time(), runs.INTERRUPTED
    record.ghostty_surface_id = "0x1"
    record.save()
    _killed_in_tab("s-1", "0x1")
    _dead_record(
        "daemon-job",
        "/repo",
        ended_at=time.time(),
        end_reason="other",
        ghostty_surface_id="0x1",
    )

    found = restore.merge(restore.from_runs(0), restore.from_registry(0))

    assert sorted(c.run_id or c.session_id for c in found) == sorted(
        [record.run_id, "daemon-job"]
    )


def test_restore_reopens_the_moved_conversation_in_the_tab_cc_ghostty_opened(
    isolated_home,
):
    from cc_ghostty.commands import restore as restore_command

    record = runs.create("claude", "/repo", "claude", "api", session_id="tab")
    record.pid, record.ended_at, record.end_reason = 1, time.time(), runs.INTERRUPTED
    record.ghostty_surface_id = "0x1"
    record.save()
    _killed_in_tab("tab", "0x1", parked_into="job")
    _dead_record("job", "/repo", ended_at=time.time(), end_reason="other")

    candidates = restore.follow_parked(
        restore.merge(restore.from_runs(0), restore.from_registry(0))
    )

    assert [(c.run_id, c.resumes) for c in candidates] == [(record.run_id, "job")]
    reopened = restore_command._record_for(candidates[0])
    assert reopened.session_id == "job"
    assert "--resume job" in reopened.command


def _candidate(session_id, title=None, cwd="/", **kwargs):
    return restore.Candidate(session_id, cwd, None, 0, title=title, **kwargs)


def test_filter_repo_keeps_the_repository_and_its_worktrees(tmp_path):
    from tests.test_delegate import _make_repo, _make_worktree

    main_repo = _make_repo(tmp_path / "api")
    (main_repo / "src").mkdir()
    worktree = _make_worktree(main_repo, tmp_path / "api-wt", "wt")
    other = _make_repo(tmp_path / "web")
    outside = tmp_path / "loose"
    outside.mkdir()
    found = [
        _candidate("in-repo", cwd=str(main_repo / "src")),
        _candidate("in-worktree", cwd=str(worktree)),
        _candidate("other", cwd=str(other)),
        _candidate("outside", cwd=str(outside)),
    ]

    kept = restore.filter_repo(found, str(worktree))

    assert [c.session_id for c in kept] == ["in-repo", "in-worktree"]
    assert restore.filter_repo(found, str(outside)) == []
    assert restore.filter_repo(found, None) == found


def test_select_by_title_command_title_id_and_prefix():
    api = _candidate("aaaa1111", "api")
    web = _candidate("bbbb2222", "web")
    dev = _candidate("run:cccc3333", "dev", run_id="cccc3333")
    parked = _candidate("dddd4444", "tab", resume_id="eeee5555")
    found = [api, web, dev, parked]

    assert restore.select(found, ["api"]) == [api]
    assert restore.select(found, ["▶ dev"]) == [dev]
    assert restore.select(found, ["▶dev"]) == [dev]
    assert restore.select(found, ["dev"]) == [dev]
    assert restore.select(found, ["bbbb2222"]) == [web]
    assert restore.select(found, ["bbbb"]) == [web]
    assert restore.select(found, ["cccc3333"]) == [dev]
    assert restore.select(found, ["eeee5555"]) == [parked]
    assert restore.select(found, ["web", "api"]) == [api, web]


def test_select_keeps_every_session_of_a_shared_title():
    first, second = _candidate("aaaa1111", "api"), _candidate("bbbb2222", "api")

    assert restore.select([first, second], ["api"]) == [first, second]


def test_select_refuses_a_short_prefix_and_an_unknown_name():
    found = [_candidate("aaaa1111", "api")]

    with pytest.raises(restore.NoMatch):
        restore.select(found, ["aaa"])
    with pytest.raises(restore.NoMatch) as missing:
        restore.select(found, ["api", "nope"])
    assert missing.value.query == "nope"
