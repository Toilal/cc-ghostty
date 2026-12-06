from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import cc_ghostty

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"


def test_every_version_stamp_agrees() -> None:
    pyproject = re.search(
        r'(?m)^version = "(.+)"$', (ROOT / "pyproject.toml").read_text()
    )
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    locked = re.search(
        r'name = "cc-ghostty"\nversion = "(.+)"', (ROOT / "uv.lock").read_text()
    )

    assert pyproject
    assert locked
    assert {pyproject[1], plugin["version"], locked[1]} == {cc_ghostty.__version__}


@pytest.mark.spawns
@pytest.mark.parametrize(
    "command",
    [["plugin/scripts/cc-ghostty"], ["-m", "cc_ghostty"]],
    ids=["plugin", "module"],
)
def test_the_entry_points_print_the_version(command: list[str]) -> None:
    done = subprocess.run(
        [sys.executable, *command, "--version"],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(PLUGIN / "src")},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )

    assert done.stdout.strip() == cc_ghostty.__version__
