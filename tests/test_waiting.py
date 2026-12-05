from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cc_ghostty import attention, idle, layout, procs, sessions, waiting
from cc_ghostty.cli import main
from cc_ghostty.commands.waiting import duration_seconds
from cc_ghostty.ghostty import linux

T0 = 1_000_000.0


def _session(name: str, in_ghostty: bool = True) -> sessions.Session:
    return sessions.Session(
        session_id=f"id-{name}",
        pid=1,
        cwd="/repo",
        name=name,
        account=None,
        config_dir=None,
        repo=None,
        ghostty_surface_id="1a" if in_ghostty else None,
        in_ghostty=in_ghostty,
    )


class Desktop:
    """Ghostty and the user as the watcher sees them: the focused terminal's title
    and the seconds since the last input."""

    def __init__(self, focused: str | None) -> None:
        self.focused = focused
        self.idle: float | None = 0.0
        self.focused_sessions: list[str] = []
        self.tabs: list[list[str]] = []

    def focused_title(self) -> str | None:
        return f"✳ {self.focused}" if self.focused else None

    def focus(self, session: sessions.Session) -> bool:
        self.focused_sessions.append(str(session.name))
        self.focused = session.name
        return True

    def layout(self) -> list[list[str]]:
        return [[f"✳ {name}" for name in window] for window in self.tabs]


@pytest.fixture(autouse=True)
def waiting_first() -> None:
    """Most tests here are about the queue: the band in waiting order."""
    waiting.set_order("waiting")


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch) -> list[sessions.Session]:
    found = [_session("api"), _session("web"), _session("docs")]
    monkeypatch.setattr(sessions, "live", lambda: found)
    return found


@pytest.fixture
def desktop(monkeypatch: pytest.MonkeyPatch, live: list[sessions.Session]) -> Desktop:
    found = Desktop(focused="api")
    monkeypatch.setattr(idle, "seconds", lambda: found.idle)
    return found


DELAY = 8.0


def _record(name: str, state: str, at: float, **options: object) -> None:
    options.setdefault("delay", DELAY)
    attention.record(f"id-{name}", state, **options)  # type: ignore[arg-type]
    found = attention.recorded(f"id-{name}")
    assert found is not None
    found.at = at
    attention._save(f"id-{name}", found)


def _watcher(desktop: Desktop) -> waiting.Watcher:
    return waiting.Watcher(desktop)  # type: ignore[arg-type]


def _run(
    watcher: waiting.Watcher, desktop: Desktop, ticks: list[tuple[float, float]]
) -> None:
    """Ticks at T0 + offset, the user idle for the given seconds."""
    for offset, idle_for in ticks:
        desktop.idle = idle_for
        watcher.tick(T0 + offset)


def test_the_queue_takes_questions_first_then_the_longest_waiting(
    live: list[sessions.Session],
) -> None:
    live.append(_session("ops"))
    live.append(_session("elsewhere", in_ghostty=False))
    _record("api", attention.DONE, at=1)
    _record("web", attention.DONE, at=2)
    _record("docs", attention.WAITING, at=3)
    _record("ops", attention.WORKING, at=0)
    _record("elsewhere", attention.WAITING, at=0)

    found = waiting.queue(live, attention.all_recorded(), leaving_out="id-web")

    assert [e.name for e in found] == ["docs", "api"]


def test_the_watcher_switches_only_where_auto_switch_lets_it(
    desktop: Desktop,
) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=1, auto_switch="questions")
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 5), (3, 8)])

    assert waiting.read_pending() is None
    listed = json.loads(waiting._roster_path().read_text())
    assert [(e["name"], e["queued"]) for e in listed] == [
        ("web", True),
        ("docs", False),
        ("api", False),
    ]


def test_a_visited_session_leaves_the_queue(live: list[sessions.Session]) -> None:
    _record("web", attention.DONE, at=1)
    attention.mark_served("id-web")

    assert waiting.queue(live, attention.all_recorded()) == []


def test_idle_announces_then_switches_to_the_next_session(desktop: Desktop) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.WAITING, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 5), (1, 6)])
    assert waiting.read_pending() is None

    _run(watcher, desktop, [(3, 8)])
    pending = waiting.read_pending()
    assert pending is not None
    assert (pending.from_session, pending.to_name, pending.kind) == (
        "id-api",
        "web",
        "waiting",
    )
    assert pending.deadline == T0 + 3 + waiting.COUNTDOWN_SECONDS

    _run(watcher, desktop, [(4, 9), (7, 12)])
    assert desktop.focused_sessions == []

    _run(watcher, desktop, [(8, 13)])
    assert desktop.focused_sessions == ["web"]
    assert waiting.read_pending() is None
    assert attention.recorded("id-web").served  # type: ignore[union-attr]
    assert watcher.home == "id-api"


def test_input_calls_the_switch_off(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8)])
    assert waiting.read_pending() is not None
    _run(watcher, desktop, [(1, 0.4), (3, 2), (4, 3)])

    assert waiting.read_pending() is None
    assert desktop.focused_sessions == []


def test_a_nudged_mouse_does_not_end_the_idle_spell(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 5), (1, 0.2), (2, 1.2), (3, 2.2)])

    pending = waiting.read_pending()
    assert pending is not None
    assert pending.announced_at == T0 + 3


def test_a_single_key_ends_the_idle_spell(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 5)])

    keyboard = waiting.state_dir() / "keyboard"
    keyboard.parent.mkdir(parents=True, exist_ok=True)
    keyboard.write_text(str(T0 + 0.8))
    _run(watcher, desktop, [(1, 0.2), (3, 2.2)])

    assert waiting.read_pending() is None
    _run(watcher, desktop, [(8.8, 8)])
    assert waiting.read_pending() is not None


def test_input_seen_twice_within_a_second_ends_the_idle_spell(
    desktop: Desktop,
) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 5), (1, 0.2), (1.25, 0.05), (3, 1.8)])

    assert waiting.read_pending() is None
    _run(watcher, desktop, [(9.25, 8)])
    assert waiting.read_pending() is not None


def test_a_lone_input_during_the_countdown_stays(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8)])
    assert waiting.read_pending() is not None

    _run(watcher, desktop, [(2, 0.3), (5, 3.3), (20, 18.3)])

    assert waiting.read_pending() is None
    assert desktop.focused_sessions == []


def test_stay_calls_the_switch_off_for_this_idle_period(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8)])

    assert main(["waiting", "cancel"]) == 0
    _run(watcher, desktop, [(1, 9), (5, 13), (30, 38)])

    assert waiting.read_pending() is None
    assert desktop.focused_sessions == []


def test_one_switch_per_idle_period(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (5, 13), (6, 14), (10, 18), (30, 38)])
    assert desktop.focused_sessions == ["web"]

    _run(watcher, desktop, [(31, 0.5), (31.25, 0.05), (40, 8.8), (45, 13.8)])
    assert desktop.focused_sessions == ["web", "docs"]


def test_back_where_the_round_started_once_the_queue_is_empty(
    desktop: Desktop,
) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8), (5, 13)])
    assert desktop.focused_sessions == ["web"]

    _run(watcher, desktop, [(10, 0.5), (10.25, 0.05), (19, 8.8)])
    pending = waiting.read_pending()
    assert pending is not None
    assert (pending.to_name, pending.kind) == ("api", waiting.HOME)
    _run(watcher, desktop, [(24, 13.8)])

    assert desktop.focused_sessions == ["web", "api"]
    assert watcher.home is None


@pytest.mark.parametrize(
    ("focused", "here", "options"),
    [
        ("api", attention.WAITING, {}),
        ("api", attention.DONE, {"auto_switch": "off"}),
        (None, attention.DONE, {}),
        ("a shell", attention.DONE, {}),
    ],
    ids=[
        "the session waits itself",
        "auto_switch off here",
        "ghostty not focused",
        "not a claude session",
    ],
)
def test_never_switches_away(
    desktop: Desktop, focused: str | None, here: str, options: dict[str, object]
) -> None:
    desktop.focused = focused
    _record("api", here, at=0, **options)
    _record("web", attention.WAITING, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (3, 11), (10, 18)])

    assert waiting.read_pending() is None
    assert desktop.focused_sessions == []


def test_the_delay_is_the_session_option(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0, delay=20.0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (5, 13)])
    assert waiting.read_pending() is None
    _run(watcher, desktop, [(12, 20)])
    assert waiting.read_pending() is not None


def test_paused_it_announces_nothing(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    assert main(["waiting", "pause", "30m"]) == 0
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (3, 11)])
    assert waiting.read_pending() is None

    assert main(["waiting", "resume"]) == 0
    _run(watcher, desktop, [(4, 12)])
    assert waiting.read_pending() is not None


def test_the_focused_session_counts_as_visited(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)

    _watcher(desktop).tick(T0)

    assert attention.recorded("id-api").served  # type: ignore[union-attr]


def test_it_stops_once_no_session_runs_in_ghostty(
    desktop: Desktop, live: list[sessions.Session]
) -> None:
    live.clear()
    watcher = _watcher(desktop)

    results = [watcher.tick(T0 + i) for i in range(waiting.EMPTY_TICKS_BEFORE_EXIT)]

    assert results == [True] * (waiting.EMPTY_TICKS_BEFORE_EXIT - 1) + [False]


def test_it_keeps_listing_the_sessions_while_nothing_waits(desktop: Desktop) -> None:
    watcher = _watcher(desktop)

    results = [watcher.tick(T0 + i) for i in range(waiting.EMPTY_TICKS_BEFORE_EXIT)]

    assert all(results)


def test_it_never_switches_where_idle_time_cannot_be_told(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.WAITING, at=1)
    monkeypatch.setattr(idle, "seconds", lambda: None)
    watcher = _watcher(desktop)

    assert watcher.tick(T0)
    assert watcher.tick(T0 + 20)

    assert waiting.read_pending() is None
    assert waiting._roster_path().exists()


def test_one_watcher_at_a_time(desktop: Desktop) -> None:
    with waiting._watch_lock() as mine:
        assert mine
        assert waiting.is_watching()
        waiting.watch(desktop)  # type: ignore[arg-type]
    assert not waiting.is_watching()


def test_status_lists_the_queue(
    capsys: pytest.CaptureFixture[str], live: list[sessions.Session]
) -> None:
    _record("web", attention.WAITING, at=T0)

    assert main(["waiting"]) == 0

    out = capsys.readouterr().out
    assert "Not watching" in out
    assert "web: waits for your answer" in out


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("30", 1800), ("90s", 90), ("30m", 1800), ("2h", 7200), ("1d", 86400)],
)
def test_pause_durations(text: str, seconds: int) -> None:
    assert duration_seconds(text) == seconds


def test_a_bad_pause_duration_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["waiting", "pause", "soon"]) == 2
    assert waiting.paused_until() is None


def test_idle_time_from_mutter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", True)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "(uint64 12058,)\n"),
    )

    assert idle.seconds() == pytest.approx(12.058)


def test_idle_time_from_iokit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", False)
    out = '    | |   "HIDIdleTime" = 4500000000\n'
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, out),
    )

    assert idle.seconds() == pytest.approx(4.5)


def test_no_idle_time_without_mutter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(procs, "LINUX", True)

    def refuse(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(subprocess, "run", refuse)

    assert idle.seconds() is None


def test_linux_focused_title_is_the_active_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = [
        {"title": "✳ web", "active": False, "tabs": []},
        {"title": "◑ api", "active": True, "tabs": []},
    ]
    monkeypatch.setattr(linux, "accessible_windows", lambda with_tabs=True: windows)

    assert linux.LinuxBackend().focused_title() == "◑ api"

    windows[1]["active"] = False
    assert linux.LinuxBackend().focused_title() is None


def test_the_band_reads_where_the_watcher_writes(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    assert main(["waiting", "where"]) == 0

    assert capsys.readouterr().out.strip() == str(waiting.state_dir())


def test_each_switch_extends_the_trail(desktop: Desktop) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (5, 13), (6, 0.5), (6.25, 0.05), (15, 8.8)])
    _run(watcher, desktop, [(20, 13.8)])

    trail = waiting.read_trail()
    assert trail is not None
    assert trail.names == ["api", "web", "docs"]
    assert (trail.index, trail.auto) == (2, True)


def test_walking_puts_the_session_left_back_in_the_queue(desktop: Desktop) -> None:
    _record("api", attention.WAITING, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)
    attention.mark_served("id-api")

    assert waiting.walk(desktop, 1) == "web"  # type: ignore[arg-type]

    assert desktop.focused_sessions == ["web"]
    assert not attention.recorded("id-api").served  # type: ignore[union-attr]
    trail = waiting.read_trail()
    assert trail is not None
    assert (trail.names, trail.auto) == (["api", "web"], False)
    assert waiting.walk(desktop, -1) == "api"  # type: ignore[arg-type]
    assert waiting.walk(desktop, -1) == "docs"  # type: ignore[arg-type]


def test_the_command_walks_the_list(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    desktop: Desktop,
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.WAITING, at=0)
    _record("web", attention.DONE, at=1)
    desktop.focused = "web"

    assert main(["waiting", "back"]) == 0
    assert main(["waiting", "back"]) == 0

    assert capsys.readouterr().out.split() == [
        "Now",
        "on",
        "api.",
        "Now",
        "on",
        "docs.",
    ]


def test_a_switch_left_alone_is_undone(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    rung: list[int] = []
    monkeypatch.setattr(attention, "ring", lambda pid: rung.append(pid) or True)
    _record("api", attention.WORKING, at=0)
    _record("web", attention.WAITING, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8), (5, 13)])
    assert desktop.focused_sessions == ["web"]

    _run(watcher, desktop, [(20, 28), (29, 37)])
    assert waiting.read_pending() is None
    _run(watcher, desktop, [(30, 38)])
    pending = waiting.read_pending()
    assert pending is not None
    assert (pending.kind, pending.to_name) == (waiting.RETURN, "api")
    assert pending.deadline == T0 + 5 + waiting.RETURN_SECONDS

    _run(watcher, desktop, [(35, 43)])

    assert desktop.focused_sessions == ["web", "api"]
    assert not attention.recorded("id-web").served  # type: ignore[union-attr]
    assert rung == [1]
    trail = waiting.read_trail()
    assert trail is not None
    assert (trail.index, trail.auto) == (0, False)


def test_doing_something_after_a_switch_keeps_it(desktop: Desktop) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.WAITING, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8), (5, 13)])

    _run(watcher, desktop, [(10, 0.5), (40, 30.5), (60, 50.5)])

    assert desktop.focused_sessions == ["web"]


def test_the_log_tells_why_a_switch_was_called_off(
    capsys: pytest.CaptureFixture[str], desktop: Desktop
) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8)])

    assert main(["waiting", "cancel", "Stay pressed"]) == 0
    _run(watcher, desktop, [(1, 9)])
    assert main(["waiting", "log"]) == 0

    out = capsys.readouterr().out
    assert "announce done switch to web" in out
    assert "call off the switch to web: Stay pressed" in out


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("stops waiting", "target no longer waits"),
        ("leaves", "target gone"),
        ("focus moves", "focus now on '✳ docs'"),
    ],
)
def test_a_countdown_ends_once_its_switch_makes_no_sense(
    capsys: pytest.CaptureFixture[str],
    desktop: Desktop,
    live: list[sessions.Session],
    change: str,
    why: str,
) -> None:
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    watcher = _watcher(desktop)
    _run(watcher, desktop, [(0, 8)])
    assert waiting.read_pending() is not None

    if change == "stops waiting":
        _record("web", attention.WORKING, at=2)
    elif change == "leaves":
        live[:] = [s for s in live if s.name != "web"]
    else:
        desktop.focused = "docs"
    _run(watcher, desktop, [(1, 9)])

    assert waiting.read_pending() is None
    assert desktop.focused_sessions == []
    assert main(["waiting", "log"]) == 0
    assert f"call off the switch to web: {why}" in capsys.readouterr().out


def test_the_log_masks_home_paths_and_terminal_titles(
    capsys: pytest.CaptureFixture[str], isolated_home: Path
) -> None:
    title = f"{isolated_home.name}@laptop: {isolated_home}/api"
    waiting.log_event(f"call off the switch to web: focused {title}")
    waiting.log_event(f"cannot read {isolated_home}/.config/ghostty/config")

    assert main(["waiting", "log"]) == 0
    masked = capsys.readouterr().out
    assert main(["waiting", "log", "--full"]) == 0
    full = capsys.readouterr().out

    assert str(isolated_home) not in masked
    assert "focused …@…: ~/api" in masked
    assert "cannot read ~/.config/ghostty/config" in masked
    assert title in full
    assert f"{isolated_home}/.config/ghostty/config" in full


def test_the_band_walks_from_the_session_it_shows_in(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    waiting.write_trail(
        waiting.Trail(["id-api", "id-web"], ["api", "web"], 1, T0, True)
    )

    assert main(["waiting", "forward", "id-api"]) == 0

    assert desktop.focused_sessions == ["web"]
    assert not attention.recorded("id-api").served  # type: ignore[union-attr]


def test_the_list_goes_questions_first_then_finished_turns_then_the_rest(
    live: list[sessions.Session],
) -> None:
    live.append(_session("ops"))
    live.append(_session("idle"))
    live.append(_session("elsewhere", in_ghostty=False))
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=2)
    _record("docs", attention.WAITING, at=3)
    _record("ops", attention.DONE, at=1)
    _record("elsewhere", attention.WAITING, at=0)

    listed = waiting.roster(live, attention.all_recorded())

    assert [e.name for e in listed] == ["docs", "ops", "web", "idle", "api"]


def test_the_watcher_lists_every_session_in_ghostty_for_the_bands(
    desktop: Desktop,
) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.WAITING, at=2)
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 0.5)])

    listed = json.loads(waiting._roster_path().read_text())
    assert [(e["name"], e["state"]) for e in listed] == [
        ("docs", "waiting"),
        ("web", "done"),
        ("api", "working"),
    ]


def test_forward_goes_to_the_next_session_of_the_list(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)

    assert main(["waiting", "forward", "id-web"]) == 0

    assert desktop.focused_sessions == ["docs"]


def test_a_session_gone_leaves_the_trail(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("web", attention.DONE, at=1)
    waiting.write_trail(
        waiting.Trail(
            ["id-api", "id-closed", "id-docs"], ["api", "rebulk", "docs"], 0, T0, True
        )
    )

    assert main(["waiting", "forward", "id-api"]) == 0

    assert desktop.focused_sessions == ["docs"]
    trail = waiting.read_trail()
    assert trail is not None
    assert (trail.names, trail.index) == (["api", "docs"], 1)


def test_the_watcher_drops_the_sessions_gone_from_the_trail(desktop: Desktop) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=1)
    waiting.write_trail(
        waiting.Trail(["id-closed", "id-api"], ["rebulk", "api"], 1, T0, True)
    )

    _run(_watcher(desktop), desktop, [(0, 0.5)])

    assert waiting.read_trail() is None


def test_walking_the_round_pauses_the_switches_until_resumed(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.DONE, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)
    waiting.write_trail(
        waiting.Trail(["id-api", "id-web"], ["api", "web"], 1, T0, False)
    )
    assert main(["waiting", "back", "id-web", "--pause"]) == 0
    desktop.focused = "api"
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 8), (5, 13)])
    assert waiting.read_pending() is None

    assert main(["waiting", "resume"]) == 0
    _run(watcher, desktop, [(6, 0.5), (6.25, 0.05), (15, 8.8)])
    assert waiting.read_pending() is not None


def test_new_code_on_disk_restarts_the_watcher(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    stamps = iter([1.0, 1.0, 2.0])
    monkeypatch.setattr(waiting, "_code_stamp", lambda: next(stamps))
    monkeypatch.setattr(waiting.Watcher, "tick", lambda self, now: True)
    monkeypatch.setattr(waiting.Watcher, "sample", lambda self, now: True)
    started: list[list[str]] = []
    monkeypatch.setattr(waiting.os, "execv", lambda path, argv: started.append(argv))

    waiting.watch(desktop)  # type: ignore[arg-type]

    assert len(started) == 1
    assert "'watch'" in started[0][-1]
    assert "watcher restarted on new code" in waiting.events(1)[0]


def test_walking_without_pause_keeps_the_switches(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    waiting.write_trail(
        waiting.Trail(["id-api", "id-web"], ["api", "web"], 1, T0, False)
    )

    assert main(["waiting", "back", "id-web"]) == 0

    assert not waiting.by_hand()


def test_the_round_is_over_once_nothing_waits(desktop: Desktop) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=1)
    waiting.write_trail(
        waiting.Trail(["id-api", "id-web"], ["api", "web"], 1, T0, False)
    )
    desktop.focused = "web"
    watcher = _watcher(desktop)

    _run(watcher, desktop, [(0, 0.5)])

    assert waiting.read_trail() is None


def test_the_round_goes_on_while_a_session_waits(desktop: Desktop) -> None:
    _record("api", attention.WORKING, at=0)
    _record("web", attention.DONE, at=1)
    _record("docs", attention.DONE, at=2)
    waiting.write_trail(
        waiting.Trail(["id-api", "id-web"], ["api", "web"], 1, T0, False)
    )
    desktop.focused = "web"

    _run(_watcher(desktop), desktop, [(0, 0.5)])

    assert waiting.read_trail() is not None


def test_walking_reaches_the_sessions_at_work_too(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.WAITING, at=0)
    _record("web", attention.WORKING, at=1)
    _record("docs", attention.DONE, at=2)

    assert main(["waiting", "forward", "id-docs"]) == 0

    assert desktop.focused_sessions == ["web"]


def test_to_brings_the_session_picked_to_the_front(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    from cc_ghostty import ghostty

    monkeypatch.setattr(ghostty, "backend", lambda: desktop)
    _record("api", attention.DONE, at=0)
    attention.mark_served("id-api")

    assert main(["waiting", "to", "id-docs", "--from", "id-api"]) == 0

    assert desktop.focused_sessions == ["docs"]
    assert not attention.recorded("id-api").served  # type: ignore[union-attr]
    assert main(["waiting", "to", "id-docs"]) == 2


def test_reload_is_asked_of_every_session() -> None:
    assert main(["waiting", "reload"]) == 0

    assert float((waiting.state_dir() / "reload").read_text()) > 0


def _listed() -> list[str]:
    return [e["name"] for e in json.loads(waiting._roster_path().read_text())]


def test_the_band_follows_the_tabs_window_by_window(desktop: Desktop) -> None:
    waiting.set_order("tabs")
    desktop.tabs = [["docs"], ["web", "api"]]
    _record("api", attention.WAITING, at=0)

    waiting.Watcher(desktop).tick(T0)

    assert _listed() == ["docs", "web", "api"]


def test_the_panes_of_a_tab_follow_it_once_the_user_moved_between_them(
    desktop: Desktop, live: list[sessions.Session]
) -> None:
    waiting.set_order("tabs")
    for session, started in zip(live, (1.0, 2.0, 3.0)):
        session.started_at = started
    watcher = waiting.Watcher(desktop)
    desktop.tabs = [["web", "api"]]
    watcher.tick(T0)
    assert _listed() == ["web", "api", "docs"]

    desktop.tabs = [["docs", "api"]]
    desktop.focused = "docs"
    watcher.tick(T0 + waiting.LIVE_REFRESH_SECONDS)

    assert _listed() == ["web", "docs", "api"]


def test_the_band_lists_by_start_either_way(
    desktop: Desktop, live: list[sessions.Session]
) -> None:
    for session, started in zip(live, (2.0, 1.0, 3.0)):
        session.started_at = started

    waiting.set_order("oldest")
    waiting.Watcher(desktop).tick(T0)
    assert _listed() == ["web", "api", "docs"]

    waiting.set_order("newest")
    waiting.Watcher(desktop).tick(T0)
    assert _listed() == ["docs", "api", "web"]


def test_walking_follows_the_band_as_listed(desktop: Desktop) -> None:
    waiting.set_order("newest")
    for session, started in zip(sessions.live(), (1.0, 2.0, 3.0)):
        session.started_at = started
    waiting.Watcher(desktop).tick(T0)

    assert waiting.walk(desktop, -1, "id-api") == "web"
    assert waiting.walk(desktop, 1, "id-api") == "docs"


def test_a_session_changing_state_shows_in_the_list_at_once(desktop: Desktop) -> None:
    waiting.Watcher(desktop).tick(T0)

    assert main(["signal", "done", "--session", "id-web", "--order", "tabs"]) == 0

    states = {
        e["name"]: e["state"] for e in json.loads(waiting._roster_path().read_text())
    }
    assert states["web"] == "done"
    assert waiting.order() == "tabs"


def test_a_question_answered_takes_the_user_back(desktop: Desktop) -> None:
    _record("web", attention.WAITING, at=0)
    watcher = waiting.Watcher(desktop)
    assert waiting.go(desktop, "id-web", "id-api", answer=True) == "web"
    watcher.tick(T0)
    assert desktop.focused_sessions == ["web"]

    _record("web", attention.WORKING, at=1)
    watcher.tick(T0 + 1)

    assert desktop.focused_sessions == ["web", "api"]
    assert waiting.read_answering() is None


def test_no_way_back_once_the_user_went_elsewhere(desktop: Desktop) -> None:
    _record("web", attention.WAITING, at=0)
    watcher = waiting.Watcher(desktop)
    waiting.go(desktop, "id-web", "id-api", answer=True)
    watcher.tick(T0)
    desktop.focused = "docs"
    watcher.tick(T0 + 1)

    _record("web", attention.WORKING, at=1)
    watcher.tick(T0 + 2)

    assert desktop.focused_sessions == ["web"]


def test_walking_to_a_session_brings_nobody_back(desktop: Desktop) -> None:
    _record("web", attention.WAITING, at=0)
    watcher = waiting.Watcher(desktop)
    waiting.go(desktop, "id-web", "id-api")
    watcher.tick(T0)

    _record("web", attention.WORKING, at=1)
    watcher.tick(T0 + 1)

    assert desktop.focused_sessions == ["web"]


def test_a_question_dismissed_keeps_the_user_there(desktop: Desktop) -> None:
    _record("web", attention.WAITING, at=0)
    watcher = waiting.Watcher(desktop)
    waiting.go(desktop, "id-web", "id-api", answer=True)
    watcher.tick(T0)

    _record("web", attention.DONE, at=1)
    watcher.tick(T0 + 1)
    _record("web", attention.WORKING, at=2)
    watcher.tick(T0 + 2)

    assert desktop.focused_sessions == ["web"]


def test_answered_questions_chain_the_oldest_first_then_back(desktop: Desktop) -> None:
    _record("docs", attention.WAITING, at=2)
    _record("web", attention.WAITING, at=1)
    watcher = waiting.Watcher(desktop)
    waiting.go(desktop, "id-web", "id-api", answer=True)
    watcher.tick(T0)

    _record("web", attention.WORKING, at=3)
    watcher.tick(T0 + 1)
    assert desktop.focused_sessions == ["web", "docs"]

    watcher.tick(T0 + 2)
    _record("docs", attention.WORKING, at=4)
    watcher.tick(T0 + 3)

    assert desktop.focused_sessions == ["web", "docs", "api"]


def test_a_question_dismissed_in_the_chain_ends_it_there(desktop: Desktop) -> None:
    _record("docs", attention.WAITING, at=2)
    _record("web", attention.WAITING, at=1)
    watcher = waiting.Watcher(desktop)
    waiting.go(desktop, "id-web", "id-api", answer=True)
    watcher.tick(T0)
    _record("web", attention.WORKING, at=3)
    watcher.tick(T0 + 1)
    watcher.tick(T0 + 2)

    _record("docs", attention.DONE, at=4)
    watcher.tick(T0 + 3)

    assert desktop.focused_sessions == ["web", "docs"]
    assert waiting.read_answering() is None


def test_going_back_by_hand_ends_the_chain(desktop: Desktop) -> None:
    _record("web", attention.WAITING, at=0)
    waiting.go(desktop, "id-web", "id-api", answer=True)

    waiting.go(desktop, "id-api", "id-web")

    assert waiting.read_answering() is None


def test_without_automatic_switches_the_desktop_is_not_asked_for_input(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    asked: list[float] = []
    monkeypatch.setattr(idle, "seconds", lambda: asked.append(1) or 0.0)
    _record("api", attention.WAITING, at=0, auto_switch=attention.SETTING_OFF)
    _record("web", attention.DONE, at=0, auto_switch=attention.SETTING_OFF)
    watcher = _watcher(desktop)

    watcher.tick(T0)

    assert asked == []
    assert not watcher.needs_idle

    _record("docs", attention.DONE, at=0)
    watcher.tick(T0 + 1)

    assert asked
    assert watcher.needs_idle


def test_the_tabs_are_walked_again_only_when_they_may_have_changed(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop, live: list[sessions.Session]
) -> None:
    waiting.set_order("tabs")
    desktop.tabs = [["api", "web", "docs"]]
    walks: list[float] = []
    walk = desktop.layout
    monkeypatch.setattr(desktop, "layout", lambda: walks.append(1) or walk())
    watcher = _watcher(desktop)

    watcher.tick(T0)
    watcher.tick(T0 + 1)
    assert len(walks) == 1

    desktop.focused = "web"
    watcher.tick(T0 + 2)
    assert len(walks) == 2

    live.append(_session("ops"))
    watcher.tick(T0 + 2 + waiting.LIVE_REFRESH_SECONDS)
    assert len(walks) == 3

    watcher.tick(T0 + 3 + waiting.LIVE_REFRESH_SECONDS + waiting.LAYOUT_REFRESH_SECONDS)
    assert len(walks) == 4


def test_the_watcher_snapshots_the_tabs_it_walks_whatever_the_order(
    desktop: Desktop, live: list[sessions.Session]
) -> None:
    waiting.set_order("waiting")
    desktop.tabs = [["api", "web"], ["docs"]]
    by_name = {s.name: s.session_id for s in live}

    _watcher(desktop).tick(T0)

    saved = layout.snapshots()
    assert saved[0].windows == [
        [by_name["api"], by_name["web"]],
        [by_name["docs"]],
    ]


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch, fake_clock: Any) -> list[float]:
    slept: list[float] = []
    sleep = fake_clock.sleep

    def recorded(seconds: float) -> None:
        slept.append(seconds)
        sleep(seconds)

    monkeypatch.setattr(fake_clock, "sleep", recorded)
    return slept


def _ticks(
    monkeypatch: pytest.MonkeyPatch, *outcomes: bool | BaseException
) -> list[float]:
    """`Watcher.tick` playing `outcomes` in turn: a result, or an error raised."""
    played = iter(outcomes)
    calls: list[float] = []

    def tick(self: waiting.Watcher, now: float) -> bool:
        calls.append(now)
        outcome = next(played)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(waiting.Watcher, "tick", tick)
    monkeypatch.setattr(waiting.Watcher, "sample", lambda self, now: True)
    return calls


def test_a_failing_tick_does_not_end_the_watcher(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    calls = _ticks(monkeypatch, RuntimeError("boom"), True, False)

    waiting.watch(desktop)  # type: ignore[arg-type]

    assert len(calls) == 3
    failed = [e for e in waiting.events(10) if "tick failed" in e]
    assert len(failed) == 1
    assert re.search(
        r"tick failed: RuntimeError: boom \(test_waiting\.py:\d+\)$", failed[0]
    )
    assert "RuntimeError: boom" in waiting.error_log_path().read_text()
    assert waiting.events(1)[0].endswith("watcher stopped")


def test_the_watcher_gives_up_after_ten_failures_in_a_row(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop, sleeps: list[float]
) -> None:
    calls = _ticks(monkeypatch, *[OSError("disk full")] * 10)
    waiting.write_roster([])

    waiting.watch(desktop)  # type: ignore[arg-type]

    assert len(calls) == waiting.FAILURES_BEFORE_GIVING_UP
    assert sleeps == [1, 2, 4, 8, 16, 30, 30, 30, 30]
    logged = waiting.events(10)
    assert sum("tick failed: OSError: disk full" in e for e in logged) == 1
    assert [e.split(" ", 1)[1] for e in logged[-2:]] == [
        "watcher gave up",
        "watcher stopped",
    ]
    assert not waiting._roster_path().exists()


def test_a_tick_that_succeeds_resets_the_failures(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop, sleeps: list[float]
) -> None:
    error = RuntimeError("flaky")
    _ticks(monkeypatch, error, error, True, error, False)

    waiting.watch(desktop)  # type: ignore[arg-type]

    backoffs = [s for s in sleeps if s != waiting.TICK_SECONDS / 4]
    assert backoffs == [1, 2, 1]
    assert sum("tick failed" in e for e in waiting.events(20)) == 2


def test_a_failing_tick_calls_the_announced_switch_off(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    def announce_then_fail(self: waiting.Watcher, now: float) -> bool:
        if self.pending is None:
            self._set_pending(
                waiting.Pending("id-api", "id-web", "web", attention.DONE, now, now)
            )
            raise RuntimeError("boom")
        return False

    monkeypatch.setattr(waiting.Watcher, "tick", announce_then_fail)

    waiting.watch(desktop)  # type: ignore[arg-type]

    assert any(
        e.endswith("call off the switch to web: tick failed")
        for e in waiting.events(10)
    )
    assert waiting.read_pending() is None


def test_keyboard_interrupt_still_ends_the_watcher(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    calls = _ticks(monkeypatch, KeyboardInterrupt(), True)

    with pytest.raises(KeyboardInterrupt):
        waiting.watch(desktop)  # type: ignore[arg-type]

    assert len(calls) == 1
    assert waiting.events(1)[0].endswith("watcher stopped")


def test_what_escapes_the_watcher_goes_to_its_error_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(backend: object) -> None:
        raise ValueError("unexpected reply")

    monkeypatch.setattr(waiting, "watch", broken)

    assert main(["watch"]) == 1
    assert "ValueError: unexpected reply" in waiting.error_log_path().read_text()


def test_idle_time_unknown_is_asked_again_a_minute_later(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop
) -> None:
    _record("web", attention.WAITING, at=1)
    asked: list[float] = []
    monkeypatch.setattr(idle, "seconds", lambda: asked.append(1) and None)
    watcher = _watcher(desktop)

    for second in range(60):
        watcher.tick(T0 + second)
    assert len(asked) == 1
    assert not watcher.idle_known

    watcher.tick(T0 + waiting.IDLE_RETRY_SECONDS)
    assert len(asked) == 2
    unknown = [e for e in waiting.events(20) if "idle time unknown:" in e]
    assert len(unknown) == 1

    monkeypatch.setattr(idle, "seconds", lambda: 0.0)
    watcher.tick(T0 + 2 * waiting.IDLE_RETRY_SECONDS)
    assert watcher.idle_known
    monkeypatch.setattr(idle, "seconds", lambda: None)
    watcher.tick(T0 + 2 * waiting.IDLE_RETRY_SECONDS + 1)
    unknown = [e for e in waiting.events(20) if "idle time unknown:" in e]
    assert len(unknown) == 2


def test_the_watcher_ticks_once_a_second_while_idle_time_is_unknown(
    monkeypatch: pytest.MonkeyPatch, desktop: Desktop, sleeps: list[float]
) -> None:
    _record("web", attention.WAITING, at=1)
    asked: list[float] = []
    monkeypatch.setattr(idle, "seconds", lambda: asked.append(1) and None)
    monkeypatch.setattr(waiting, "_code_stamp", lambda: 1.0)
    real_tick = waiting.Watcher.tick
    turns = iter(range(20))

    def tick(self: waiting.Watcher, now: float) -> bool:
        return next(turns) < 19 and real_tick(self, now)

    monkeypatch.setattr(waiting.Watcher, "tick", tick)

    waiting.watch(desktop)  # type: ignore[arg-type]

    assert sleeps == [waiting.TICK_SECONDS] * 19
    assert len(asked) == 1
