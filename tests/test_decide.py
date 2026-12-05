"""The watcher's decision after a look, from what it saw alone."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from cc_ghostty import attention, sessions
from cc_ghostty.waiting import files, roster, watcher
from cc_ghostty.waiting.watcher import Decision, Seen, decide

T0 = 1_000_000.0
DELAY = 8.0


@pytest.fixture(autouse=True)
def no_file_written(tmp_path: Path) -> Iterator[None]:
    yield
    assert not (tmp_path / "state").exists()


def _session(name: str) -> sessions.Session:
    return sessions.Session(
        session_id=f"id-{name}",
        pid=1,
        cwd="/work/api",
        name=name,
        account=None,
        config_dir=None,
        repo=None,
        ghostty_surface_id="1a",
        in_ghostty=True,
    )


def _seen(
    states: dict[str, str],
    current: str | None = "api",
    *,
    now: float = T0,
    idle_for: float = DELAY,
    last_input: float | None = None,
    trail: files.Trail | None = None,
    paused: bool = False,
    idle_known: bool = True,
    auto_switch: str = attention.SETTING_ALL,
) -> Seen:
    live = [_session(name) for name in ("api", "web", "docs")]
    recorded = {
        f"id-{name}": attention.Attention(
            state, at=T0 - 60 + i, auto_switch=auto_switch, delay=DELAY
        )
        for i, (name, state) in enumerate(states.items())
    }
    current_id = f"id-{current}" if current else None
    return Seen(
        now=now,
        live=live,
        states=recorded,
        idle_known=idle_known,
        idle_for=idle_for,
        last_input=last_input,
        title=f"✳ {current}" if current else None,
        current=current_id,
        waiting=roster.queue(live, recorded, leaving_out=current_id),
        trail=trail,
        paused=paused,
    )


def _announced(to: str, kind: str, now: float = T0, from_: str = "api") -> Decision:
    return Decision(
        announce=files.Pending(
            f"id-{from_}", f"id-{to}", to, kind, now, now + watcher.COUNTDOWN_SECONDS
        )
    )


def test_a_switch_is_announced_once_the_user_is_idle_for_the_delay() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}

    assert decide(_seen(states, idle_for=DELAY - 1), None, None, False) == Decision()
    assert decide(_seen(states, idle_for=DELAY), None, None, False) == _announced(
        "web", attention.DONE
    )


def test_questions_are_taken_first() -> None:
    states = {
        "api": attention.WORKING,
        "web": attention.DONE,
        "docs": attention.WAITING,
    }

    assert decide(_seen(states), None, None, False) == _announced(
        "docs", attention.WAITING
    )


def test_one_switch_per_idle_spell() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}

    assert decide(_seen(states), None, None, True) == Decision()


def test_no_switch_away_from_a_question() -> None:
    states = {"api": attention.WAITING, "web": attention.DONE}

    assert decide(_seen(states, idle_for=600), None, None, False) == Decision()


def test_no_switch_from_a_session_whose_auto_switch_is_off() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}
    seen = _seen(states, auto_switch=attention.SETTING_OFF)

    assert decide(seen, None, None, False) == Decision()


def test_only_where_auto_switch_lets_the_user_be_taken() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}
    seen = _seen(states, auto_switch=attention.SETTING_QUESTIONS)

    assert decide(seen, None, None, False) == Decision()


def test_paused_calls_the_switch_off() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}
    pending = _announced("web", attention.DONE).announce

    assert decide(_seen(states, paused=True), None, None, False) == Decision(
        call_off="paused"
    )
    assert decide(_seen(states, paused=True), pending, None, False) == Decision(
        call_off="paused"
    )


def test_nothing_without_the_idle_time() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}

    assert decide(_seen(states, idle_known=False), None, None, False) == Decision()


def test_nothing_once_nothing_waits() -> None:
    states = {"api": attention.WORKING, "web": attention.WORKING}

    assert decide(_seen(states, idle_for=600), None, None, False) == Decision()


def test_the_switch_announced_is_carried_out_at_its_deadline() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}
    pending = _announced("web", attention.DONE).announce
    assert pending is not None

    before = _seen(states, now=pending.deadline - 1)
    at = _seen(states, now=pending.deadline)

    assert decide(before, pending, None, False) == Decision()
    assert decide(at, pending, None, False) == Decision(switch=pending)


def test_the_switch_announced_is_called_off_once_the_user_moved() -> None:
    states = {"api": attention.WORKING, "web": attention.DONE}
    pending = _announced("web", attention.DONE).announce

    assert decide(_seen(states, current="docs"), pending, None, False) == Decision(
        call_off="focus now on '✳ docs'"
    )


def test_the_switch_announced_is_called_off_once_its_target_no_longer_waits() -> None:
    states = {"api": attention.WORKING, "web": attention.WORKING}
    pending = _announced("web", attention.DONE).announce

    assert decide(_seen(states), pending, "id-docs", False) == Decision(
        call_off="target no longer waits"
    )


def test_back_home_once_the_queue_is_empty() -> None:
    states = {"api": attention.WORKING, "web": attention.WORKING}

    assert decide(_seen(states), None, "id-web", False) == _announced("web", files.HOME)


def test_a_switch_left_alone_is_undone() -> None:
    moved_at = T0
    trail = files.Trail(["id-web", "id-api"], ["web", "api"], 1, moved_at, True)
    states = {"api": attention.DONE, "web": attention.WORKING}
    due = moved_at + watcher.RETURN_SECONDS - watcher.COUNTDOWN_SECONDS

    early = _seen(states, now=due - 1, trail=trail, idle_for=0)
    on_time = _seen(states, now=due, trail=trail, idle_for=0)
    touched = _seen(states, now=due, trail=trail, idle_for=0, last_input=T0 + 1)

    assert decide(early, None, "id-web", True) == Decision()
    assert decide(on_time, None, "id-web", True) == _announced(
        "web", files.RETURN, now=due
    )
    assert decide(touched, None, "id-web", True) == Decision()


def test_a_switch_walked_by_hand_is_not_undone() -> None:
    trail = files.Trail(["id-web", "id-api"], ["web", "api"], 1, T0, False)
    states = {"api": attention.DONE, "web": attention.WORKING}
    seen = _seen(states, now=T0 + watcher.RETURN_SECONDS, trail=trail, idle_for=0)

    assert decide(seen, None, "id-web", True) == Decision()
