from __future__ import annotations

import io
import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from cc_ghostty import layout, registry, runs, state
from cc_ghostty.cli import main
from tests.conftest import real_snapshot_soon, write_transcript
from tests.modes import open_to_others, umask

DEAD_PID = 2**22 + 1


def _run_hook(
    monkeypatch: pytest.MonkeyPatch, event: str, payload: dict[str, str]
) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    return main(["hook", event])


def test_hook_never_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))

    assert main(["hook", "session-start"]) == 0


def test_hooks_then_restore_dry_run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    isolated_home: Path,
) -> None:
    repo = isolated_home / "repo"
    repo.mkdir()
    write_transcript(isolated_home / ".claude", "s1", str(repo), title="api")
    monkeypatch.setenv("CLAUDE_PID", str(DEAD_PID))
    snapshots: list[float] = []
    monkeypatch.setattr(
        layout, "snapshot_soon", lambda interval: snapshots.append(interval)
    )
    _run_hook(monkeypatch, "session-start", {"session_id": "s1", "cwd": str(repo)})
    _run_hook(monkeypatch, "session-end", {"session_id": "s1", "reason": "other"})

    assert len(snapshots) == 1

    assert main(["list"]) == 0
    assert "s1" in capsys.readouterr().out

    assert main(["restore", "--dry-run"]) == 0
    assert "claude --resume s1" in capsys.readouterr().out


def test_what_the_hooks_write_is_for_its_owner_only_whatever_the_umask(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    monkeypatch.setenv("CLAUDE_PID", str(DEAD_PID))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(isolated_home / "work"))
    monkeypatch.setattr(layout, "snapshot_soon", real_snapshot_soon)
    # Only the snapshot's process: off Linux, `procs` reads processes through `ps`.
    started: list[list[str]] = []
    snapshot = SimpleNamespace(
        Popen=lambda argv, **kwargs: started.append(argv), DEVNULL=subprocess.DEVNULL
    )
    monkeypatch.setattr(layout, "subprocess", snapshot)
    root = state.state_dir()

    with umask(0o002):
        _run_hook(monkeypatch, "session-start", {"session_id": "s1", "cwd": "/repo"})
        _run_hook(monkeypatch, "stop", {"session_id": "s1", "cwd": "/repo"})
        _run_hook(monkeypatch, "session-end", {"session_id": "s1", "reason": "other"})

    assert len(started) == 1
    assert open_to_others(root) == {}
    written = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
    assert {
        "sessions/s1.json",
        "config-dirs.json",
        "layout.stamp",
        "settle.stamp",
    } <= written


def test_restore_skips_sessions_whose_directory_is_gone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry.SessionRecord(
        session_id="gone",
        cwd="/nonexistent/worktree",
        claude_pid=DEAD_PID,
        ended_at=time.time(),
        end_reason="other",
    ).save()

    assert main(["restore", "--target", "print"]) == 0

    captured = capsys.readouterr()
    assert "skipped gone" in captured.err
    assert "No interrupted session to restore." in captured.out


def _interrupted(home: Path, session_id: str, title: str, ago: float) -> Path:
    repo = home / title
    (repo / ".git").mkdir(parents=True)
    write_transcript(home / ".claude", session_id, str(repo), title=title)
    registry.SessionRecord(
        session_id=session_id,
        cwd=str(repo),
        claude_pid=DEAD_PID,
        ended_at=time.time() - ago,
        end_reason="other",
    ).save()
    return repo


def test_restore_by_name_reaches_past_the_last_batch(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    _interrupted(isolated_home, "s-api", "api", 3600)
    _interrupted(isolated_home, "s-web", "web", 10)

    assert main(["restore", "api", "--target", "print"]) == 0
    printed = capsys.readouterr().out
    assert "--resume s-api" in printed
    assert "s-web" not in printed

    assert main(["list", "api", "--no-summary"]) == 0
    listed = capsys.readouterr().out.splitlines()
    assert len(listed) == 1
    assert "s-api" in listed[0]


def test_list_repo_keeps_that_repository_s_last_batch(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    api = _interrupted(isolated_home, "s-api", "api", 3600)
    _interrupted(isolated_home, "s-web", "web", 10)

    assert main(["list", "--repo", str(api), "--json"]) == 0

    listed = json.loads(capsys.readouterr().out)
    assert [c["session_id"] for c in listed] == ["s-api"]


def test_an_unknown_name_reopens_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    isolated_home: Path,
) -> None:
    _interrupted(isolated_home, "s-api", "api", 10)
    monkeypatch.setattr(
        "cc_ghostty.ghostty.backend", lambda: pytest.fail("Ghostty reached")
    )

    assert main(["restore", "api", "nope"]) == 1

    assert capsys.readouterr().err.strip() == (
        "cc-ghostty: no interrupted session named or with id 'nope' in the last "
        "24 hours (try --since, --closed or --scan)"
    )
    assert runs.all_records() == []


def test_session_names_stand_together() -> None:
    with pytest.raises(SystemExit) as refused:
        main(["restore", "a", "--since", "72", "b"])

    assert refused.value.code == 2


def test_list_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    registry.SessionRecord(
        session_id="s1", cwd="/repo", ended_at=time.time(), end_reason="other"
    ).save()

    assert main(["list", "--json"]) == 0

    assert [c["session_id"] for c in json.loads(capsys.readouterr().out)] == ["s1"]


def test_open_tab_dry_run(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    repo = isolated_home / "other repo"
    repo.mkdir()

    assert main(["open-tab", str(repo), "--prompt", "fix it's bug", "--dry-run"]) == 0

    out = capsys.readouterr().out.strip()
    assert out == f"cd '{repo}' && claude --name 'other repo' -- 'fix it'\"'\"'s bug'"


def test_open_tab_run_dry_run(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    repo = isolated_home / "api"
    repo.mkdir()

    assert main(["open-tab", str(repo), "--run", "npm run dev", "--dry-run"]) == 0

    assert capsys.readouterr().out.strip() == f"cd {repo} && npm run dev"
    assert runs.all_records() == []


def test_open_tab_refuses_run_with_prompt(isolated_home: Path) -> None:
    with pytest.raises(SystemExit):
        main(["open-tab", ".", "--run", "make", "--prompt", "hi"])


def test_open_tab_rejects_missing_directory(isolated_home: Path) -> None:
    assert main(["open-tab", str(isolated_home / "nope"), "--dry-run"]) == 1


def test_closed_and_scan_exclude_each_other(isolated_home: Path) -> None:
    with pytest.raises(SystemExit):
        main(["list", "--closed", "--scan"])
