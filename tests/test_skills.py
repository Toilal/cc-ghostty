"""The skills' frontmatter stays within what Claude Code lists of them and pre-approves
only the cc-ghostty command lines named here."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from cc_ghostty.cli import build_parser

ROOT = Path(__file__).parent.parent
SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))
DESCRIPTION_LIMIT = 250

by_name = pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)


def _frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text()
    assert text.startswith("---\n"), path
    head = text[4:].split("\n---\n", 1)[0]
    return dict(line.split(": ", 1) for line in head.splitlines())


def _body(path: Path) -> str:
    return path.read_text()[4:].split("\n---\n", 1)[1]


def _skill(name: str) -> Path:
    return ROOT / "skills" / name / "SKILL.md"


def test_five_skills() -> None:
    assert [p.parent.name for p in SKILLS] == [
        "doctor",
        "restore",
        "sessions",
        "split",
        "tab",
    ]


@by_name
def test_a_skill_is_named_after_its_folder(path: Path) -> None:
    assert _frontmatter(path)["name"] == path.parent.name


@by_name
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


CLI = "python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty"
# Per skill, its `allowed-tools` rules without the `Bash(python3 …/cc-ghostty ` around
# them. Claude Code's permission rules: one ending in `:*` matches its command line
# alone or followed by a space and anything; one without `*` matches that exact
# command line and no other.
PRE_APPROVED = {
    "doctor": ["doctor:*"],
    "restore": [
        "list",
        "list --all",
        "list --since 72 --all",
        "list --scan",
        "list --closed",
        "list --closed --all",
        "list --since 168",
    ],
    "sessions": [
        "ps:*",
        "focus:*",
        "next:*",
        "waiting",
        "waiting log",
        "waiting pause:*",
        "waiting resume",
    ],
    "split": [],
    "tab": ["ps:*", "focus:*"],
}
MEET_THE_PROMPT = [
    "open-tab",
    "open-tab /work/api --run make",
    "open-tabs plan.json",
    "split right",
    "restore",
    "restore --all",
    "close api",
    "setup",
    "waiting reload",
    "waiting start",
    "waiting start --order tabs",
    "waiting to s1 --from s2",
    "waiting back",
    "waiting back --pause",
    "waiting forward",
    "waiting cancel",
    "list --scan --config-dir /elsewhere",
    "list --config-dir /elsewhere --scan",
    "list --all --scan --config-dir /elsewhere",
    "list --closed --all --config-dir /elsewhere",
]


def _pre_approved(path: Path) -> list[str]:
    found = []
    for rule in json.loads(_frontmatter(path).get("allowed-tools", "[]")):
        inner = re.fullmatch(r"Bash\((.+)\)", rule)
        assert inner, rule
        assert inner[1].startswith(f"{CLI} "), rule
        found.append(inner[1][len(CLI) + 1 :])
    return found


def _allows(rule: str, arguments: str) -> bool:
    """Whether a rule of `PRE_APPROVED` matches a command line, as Claude Code's
    permission rules do."""
    if rule.endswith(":*"):
        return arguments == rule[:-2] or arguments.startswith(f"{rule[:-2]} ")
    return arguments == rule


def _shown(path: Path) -> list[str]:
    """The `cc-ghostty …` lines a skill shows, in its code blocks (a synopsis going on
    over the next lines joined) and in its text, without their comment."""
    lines: list[str] = []
    for index, part in enumerate(re.split(r"^\s*```.*$", _body(path), flags=re.M)):
        if index % 2 == 0:
            spans = re.findall(r"`(cc-ghostty\s[^`]+)`", part)
            lines += [" ".join(span.split()) for span in spans]
            continue
        for line in map(str.strip, part.splitlines()):
            if line.startswith("cc-ghostty "):
                lines.append(line)
            elif line.startswith("[--") and lines:
                lines[-1] += f" {line}"
    return [re.sub(r"\s+(#|<<).*$", "", line) for line in lines]


def _commands_help_lists() -> set[str]:
    sub = next(
        a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction)
    )
    return {listed.dest for listed in sub._choices_actions}


def _parses(argv: list[str]) -> bool:
    try:
        build_parser().parse_args(argv)
    except SystemExit:
        return False
    return True


def test_every_skill_says_what_it_pre_approves() -> None:
    assert [p.parent.name for p in SKILLS] == sorted(PRE_APPROVED)


@by_name
def test_a_skill_pre_approves_only_the_cc_ghostty_command_lines_named_here(
    path: Path,
) -> None:
    assert _pre_approved(path) == PRE_APPROVED[path.parent.name]


@by_name
def test_a_pre_approved_rule_names_a_command_of_the_cli_and_has_no_other_wildcard(
    path: Path,
) -> None:
    for rule in _pre_approved(path):
        command_line = rule[:-2] if rule.endswith(":*") else rule
        assert "*" not in command_line, rule
        assert command_line.split()[0] in _commands_help_lists(), rule
        assert rule.endswith(":*") or _parses(command_line.split()), rule


@by_name
def test_a_skill_writes_the_cli_as_its_rules_do(path: Path) -> None:
    assert f"The CLI is `{CLI}` (written `cc-ghostty` below)." in _body(path)


@pytest.mark.parametrize("arguments", MEET_THE_PROMPT)
def test_a_command_that_opens_closes_starts_or_moves_something_is_never_pre_approved(
    arguments: str,
) -> None:
    assert _parses(arguments.split())
    allowing = [
        (path.parent.name, rule)
        for path in SKILLS
        for rule in _pre_approved(path)
        if _allows(rule, arguments)
    ]

    assert allowing == []


def test_every_pre_approved_list_is_one_exact_command_line_without_a_config_dir() -> (
    None
):
    listing = [
        rule
        for path in SKILLS
        for rule in _pre_approved(path)
        if rule.split()[0].startswith("list")
    ]

    assert listing
    assert [rule for rule in listing if "*" in rule or "--config-dir" in rule] == []


@by_name
def test_a_skill_shows_each_command_line_it_pre_approves(path: Path) -> None:
    shown = _shown(path)
    missing = [
        rule
        for rule in _pre_approved(path)
        if not any(_allows(rule, line[len("cc-ghostty ") :]) for line in shown)
    ]

    assert missing == []


def test_how_it_works_lists_what_the_skills_pre_approve_exactly() -> None:
    page = " ".join((ROOT / "docs" / "how-it-works.md").read_text().split())
    sentence = re.search(r"While one of the skills is active, [^.]+\.", page)
    rules = {rule for rules in PRE_APPROVED.values() for rule in rules}

    assert sentence is not None
    assert sorted(re.findall(r"`([^`]+)`", sentence[0])) == sorted(
        rule[:-2] if rule.endswith(":*") else rule for rule in rules
    )
