from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest

from cc_ghostty import layout, registry, runs
from cc_ghostty.cli import main
from tests.conftest import write_transcript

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
