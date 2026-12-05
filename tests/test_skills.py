"""The skills' frontmatter stays within what Claude Code lists of them."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))
DESCRIPTION_LIMIT = 250


def _frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text()
    assert text.startswith("---\n"), path
    head = text[4:].split("\n---\n", 1)[0]
    return dict(line.split(": ", 1) for line in head.splitlines())


def test_five_skills() -> None:
    assert [p.parent.name for p in SKILLS] == [
        "doctor",
        "restore",
        "sessions",
        "split",
        "tab",
    ]


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_a_skill_is_named_after_its_folder(path: Path) -> None:
    assert _frontmatter(path)["name"] == path.parent.name


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_a_description_is_short_and_plain(path: Path) -> None:
    description = json.loads(_frontmatter(path)["description"])

    assert len(description) < DESCRIPTION_LIMIT
    assert "<" not in description
    assert ">" not in description


def test_each_skill_in_the_cli_reference_exists() -> None:
    cli = (ROOT / "docs" / "cli.md").read_text()
    table = cli.split("## In Claude Code", 1)[1].split("\n## ", 1)[0]
    listed = re.findall(r"^\| `([a-z-]+)` \|", table, flags=re.M)

    assert sorted(listed) == [p.parent.name for p in SKILLS]
