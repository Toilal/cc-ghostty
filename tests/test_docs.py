"""The reference pages cover what the code offers."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from cc_ghostty.cli import build_parser

ROOT = Path(__file__).parent.parent
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text()
CLI = (ROOT / "docs" / "cli.md").read_text()
USER_CONFIG = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())[
    "userConfig"
]


def _commands() -> dict[str, argparse.ArgumentParser]:
    parser = build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return dict(sub.choices)


def _logical_lines(text: str) -> list[str]:
    """Lines, a shell line continued with a backslash joined to the next."""
    return re.sub(r"\\\n", " ", text).splitlines()


def _internal() -> str:
    return CLI.split("## Internal", 1)[1]


def _internal_commands() -> set[str]:
    return set(re.findall(r"`([a-z][a-z-]*)`", _internal()))


def _documents(command: str, word: str) -> bool:
    return any(
        (f"cc-ghostty {command} " in line or f"`{command} " in line)
        and re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", line)
        for line in _logical_lines(CLI)
    )


@pytest.mark.parametrize("name", sorted(USER_CONFIG))
def test_every_plugin_option_is_in_the_configuration_page(name: str) -> None:
    option = USER_CONFIG[name]
    row = next(
        (
            line
            for line in CONFIGURATION.splitlines()
            if line.startswith(f"| `{name}` |")
        ),
        None,
    )
    assert row is not None, f"no row for {name}"
    values_cell = row.split("|")[2]
    default = option["default"]
    default_text = str(default).lower() if isinstance(default, bool) else str(default)
    values = re.findall(r"`([^`]+)`", values_cell)
    assert values[0] == default_text, f"{name}: default first"
    for value in option.get("options", []):
        assert value in values, f"{name}: {value}"


def test_every_environment_variable_is_in_the_configuration_page() -> None:
    found = {
        name
        for path in (ROOT / "src").rglob("*.py")
        for name in re.findall(r"CC_GHOSTTY_[A-Z_]+", path.read_text())
    }

    assert found
    assert sorted(n for n in found if f"`{n}`" not in CONFIGURATION) == []


def test_every_command_is_in_the_cli_reference() -> None:
    missing = [
        name
        for name in _commands()
        if f"cc-ghostty {name}" not in CLI and f"`{name}`" not in CLI
    ]

    assert missing == []


def test_every_option_of_the_commands_meant_for_users_is_in_the_cli_reference() -> None:
    internal = _internal_commands()
    missing = []
    for name, parser in _commands().items():
        if name in internal:
            continue
        for action in parser._actions:
            for option in action.option_strings:
                if option.startswith("--") and option != "--help":
                    if not _documents(name, option):
                        missing.append(f"{name} {option}")
            if not action.option_strings and action.choices:
                missing += [
                    f"{name} {choice}"
                    for choice in action.choices
                    if not _documents(name, str(choice))
                ]

    assert missing == []


REPOSITORY_LINK = re.compile(
    r"https://github\.com/Toilal/cc-ghostty/blob/([^/]+)/([^)\s#\"]+)"
)
RELATIVE_LINK = re.compile(r"\]\((?!https?:|mailto:|#)([^)\s#]+)(?:#([^)\s]+))?\)")


def _anchors(page: Path) -> set[str]:
    """The anchors GitHub gives the page's headings."""
    return {
        re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", page.read_text(), re.MULTILINE)
    }


def test_the_readme_links_the_repository_files_on_main() -> None:
    links = REPOSITORY_LINK.findall((ROOT / "README.md").read_text())

    assert links
    assert [ref for ref, _ in links if ref != "main"] == []
    assert [path for _, path in links if not (ROOT / path).exists()] == []


def test_the_readme_names_the_first_prompt_among_what_is_stored() -> None:
    readme = " ".join((ROOT / "README.md").read_text().split())
    stored = readme.split("**What it stores:**", 1)[1].split("**What it runs:**")[0]

    assert "the first prompt of a Claude tab" in stored


@pytest.mark.parametrize(
    "page", sorted((ROOT / "docs").glob("*.md")), ids=lambda page: page.name
)
def test_every_relative_link_of_the_docs_resolves(page: Path) -> None:
    broken = []
    for target, anchor in RELATIVE_LINK.findall(page.read_text()):
        linked = (page.parent / target).resolve()
        if not linked.exists():
            broken.append(target)
        elif anchor and linked.suffix == ".md" and anchor not in _anchors(linked):
            broken.append(f"{target}#{anchor}")

    assert broken == []
