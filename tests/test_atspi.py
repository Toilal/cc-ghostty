from __future__ import annotations

import io
import json

import pytest

from cc_ghostty.ghostty import atspi


def test_the_helper_walks_the_tabs_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[bool] = []

    def windows(pid: int, with_tabs: bool = True) -> list[dict[str, object]]:
        asked.append(with_tabs)
        return [
            {"title": "✳ api", "active": True, "tabs": ["✳ api"] if with_tabs else []}
        ]

    monkeypatch.setattr(atspi, "windows", windows)
    monkeypatch.setattr(atspi.sys, "stdin", io.StringIO("\ntabs\n\n"))

    atspi.serve(42)

    assert asked == [False, True, False]
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert replies[1][0]["tabs"] == ["✳ api"]
