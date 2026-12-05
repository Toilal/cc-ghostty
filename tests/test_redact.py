from __future__ import annotations

from pathlib import Path

import pytest

from cc_ghostty import redact


@pytest.mark.parametrize(
    ("address", "masked"),
    [
        ("jane.doe@example.com", "j…@e….com"),
        ("j@mail.example.org", "j…@m….org"),
        ("root@localhost", "r…@l…"),
    ],
)
def test_an_email_keeps_first_characters_and_last_label(address, masked):
    assert redact.email(address) == masked


def test_the_home_directory_becomes_a_tilde(isolated_home):
    line = f"config {isolated_home}/.claude-work  ok"
    assert redact.text(line) == "config ~/.claude-work  ok"


def test_a_path_only_starting_like_the_home_is_kept(isolated_home):
    line = f"{isolated_home}stead/file"
    assert redact.text(line) == line


def test_the_resolved_home_becomes_a_tilde_too(tmp_path, monkeypatch):
    real = tmp_path / "real-home"
    real.mkdir()
    link = tmp_path / "link-home"
    link.symlink_to(real)
    monkeypatch.setenv("HOME", str(link))
    line = f"{link}/a and {real}/b"
    assert redact.text(line) == "~/a and ~/b"


def test_every_email_of_a_line_is_masked():
    line = "jane.doe@example.com, 1 session; john@work.example.org, 2 sessions"
    assert redact.text(line) == "j…@e….com, 1 session; j…@w….org, 2 sessions"


def test_a_login_at_host_title_is_masked(isolated_home):
    login = Path(isolated_home).name
    line = f"switch called off: focused {login}@laptop: {isolated_home}/api"
    assert redact.text(line) == "switch called off: focused …@…: ~/api"


def test_a_line_without_personal_data_is_unchanged():
    line = "[ok  ] Ghostty on D-Bus  com.mitchellh.ghostty"
    assert redact.text(line) == line
