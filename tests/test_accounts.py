from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from cc_tty import accounts
from cc_tty.accounts import new_terminal_config_dir

# The autouse fixture stubs it: these tests check the real one.
real = new_terminal_config_dir.__wrapped__


def _shells(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, str | Exception]
) -> list[dict[str, Any]]:
    """Fake `subprocess.run`: the output of each program, by its name."""
    calls: list[dict[str, Any]] = []

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"argv": argv, **kwargs})
        answer = answers[Path(argv[0]).name]
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(argv, 0, stdout=answer, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_the_shell_a_new_terminal_runs_tells_the_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/cfg/this")
    calls = _shells(
        monkeypatch,
        {"zsh": f"Welcome!\n{accounts.MARKER}\n/cfg/perso\n"},
    )

    assert real(tmp_path) == "/cfg/perso"
    (call,) = calls
    assert call["argv"][:3] == ["/bin/zsh", "-i", "-c"]
    assert call["cwd"] == tmp_path
    assert call["stdin"] == subprocess.DEVNULL
    assert call["start_new_session"] is True
    assert "CLAUDE_CONFIG_DIR" not in call["env"]


def test_direnv_comes_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/direnv")
    monkeypatch.setenv("SHELL", "/bin/bash")
    calls = _shells(
        monkeypatch,
        {"direnv": f"{accounts.MARKER}\n/cfg/work\n", "bash": "unused"},
    )

    assert real(tmp_path) == "/cfg/work"
    assert [Path(c["argv"][0]).name for c in calls] == ["direnv"]
    assert calls[0]["argv"][:3] == ["direnv", "exec", str(tmp_path)]
    assert calls[0]["start_new_session"] is True


@pytest.mark.parametrize(
    "answer",
    [
        f"{accounts.MARKER}\n",
        "bash: no marker, the startup files failed\n",
        subprocess.TimeoutExpired("bash", 10),
        OSError("no such shell"),
    ],
)
def test_no_account_when_the_shell_sets_none_or_cannot_tell(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: str | Exception
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setenv("SHELL", "/bin/bash")
    _shells(monkeypatch, {"bash": answer})

    assert real(tmp_path) is None
