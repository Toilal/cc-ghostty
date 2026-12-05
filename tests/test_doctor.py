from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from cc_ghostty.cli import main
from cc_ghostty.commands import doctor
from cc_ghostty.ghostty import linux
from tests.conftest import write_account

EMAIL = "jane.doe@example.com"


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> dict[str, str | None]:
    """What each command doctor runs prints, by its first two words."""
    answers: dict[str, str | None] = {
        "gdbus call": "(true,)",
    }

    def run(argv: list[str]) -> str | None:
        return answers.get(" ".join(argv[:2]))

    monkeypatch.setattr(doctor, "_run", run)
    monkeypatch.setattr(doctor, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(linux, "pane_config_included", lambda: True)
    return answers


def _doctor(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = main(["doctor", *args])
    return code, capsys.readouterr().out


def test_doctor_masks_home_paths_and_emails_unless_full(
    replies: dict[str, str | None],
    capsys: pytest.CaptureFixture[str],
    isolated_home: Path,
) -> None:
    (isolated_home / ".claude").mkdir()
    write_account(isolated_home / ".claude.json", EMAIL)

    _, masked = _doctor(capsys)
    _, full = _doctor(capsys, "--full")

    assert str(isolated_home) not in masked
    assert EMAIL not in masked
    assert "config ~/.claude" in masked
    assert "j…@e….com" in masked
    assert f"config {isolated_home}/.claude" in full
    assert EMAIL in full


def test_a_config_dir_outside_the_home_is_printed_as_is(
    replies: dict[str, str | None],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    elsewhere = tmp_path / "accounts" / "work"
    elsewhere.mkdir(parents=True)
    monkeypatch.setenv("CC_GHOSTTY_CONFIG_DIRS", str(elsewhere))

    _, out = _doctor(capsys)

    assert f"config {elsewhere}" in out
