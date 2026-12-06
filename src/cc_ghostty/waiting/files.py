"""The files the watcher, the CLI and the sessions' mods share under `waiting/`: the
switch announced (`pending.json`), the round's trail (`trail.json`), the question
the user went to answer (`answering.json`), the pause (`paused-until`, `by-hand`),
the requests to call a switch off (`cancel`) and to reload the plugins (`reload`),
the last keystroke the mods note (`keyboard`) and the watcher's log (`events.log`,
`watch-error.log`).
"""

from __future__ import annotations

import time
import traceback
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cc_ghostty import registry, state

if TYPE_CHECKING:
    from cc_ghostty import sessions

EVENTS_KEPT = 200
HOME = "home"
RETURN = "return"


@dataclass
class Pending:
    """A switch announced from one session to another at `announced_at`, done at
    `deadline`."""

    from_session: str
    to_session: str
    to_name: str
    kind: str
    announced_at: float
    deadline: float


@dataclass
class Trail:
    """The sessions a round of switches went through, in order, and where the user
    stands in it: `index`, reached at `moved_at`, by the watcher itself (`auto`) or
    by the user walking the trail."""

    sessions: list[str]
    names: list[str]
    index: int
    moved_at: float
    auto: bool

    @property
    def current(self) -> str:
        return self.sessions[self.index]


def state_dir() -> Path:
    return registry.state_dir() / "waiting"


def _pending_path() -> Path:
    return state_dir() / "pending.json"


def _cancel_path() -> Path:
    return state_dir() / "cancel"


def _paused_path() -> Path:
    return state_dir() / "paused-until"


def _trail_path() -> Path:
    return state_dir() / "trail.json"


def _known(kind: type[Any], data: object) -> dict[str, Any]:
    """The fields of `kind` in a file's content: a later version may write others."""
    if not isinstance(data, dict):
        raise TypeError("not an object")
    return {k: v for k, v in data.items() if k in kind.__dataclass_fields__}


def write_trail(trail: Trail | None) -> None:
    path = _trail_path()
    if trail is None:
        path.unlink(missing_ok=True)
        return
    state.write_json(path, asdict(trail))


def read_trail() -> Trail | None:
    path = _trail_path()
    data = state.read_json(path)
    if data is None:
        return None
    try:
        trail = Trail(**_known(Trail, data))
    except TypeError as error:
        state.rejected(path, str(error))
        return None
    valid = 0 <= trail.index < len(trail.sessions) == len(trail.names)
    return trail if valid else None


def extend_trail(
    from_session: str, from_name: str, to: str, to_name: str, now: float
) -> None:
    """A switch from one session to another: the trail goes on from where the user
    stands in it (what lay ahead is dropped), or starts anew."""
    trail = read_trail()
    if trail is None or trail.current != from_session:
        trail = Trail([from_session], [from_name], 0, now, True)
    sessions = [*trail.sessions[: trail.index + 1], to]
    names = [*trail.names[: trail.index + 1], to_name]
    write_trail(Trail(sessions, names, len(sessions) - 1, now, True))


@dataclass
class Answering:
    """A question the user went to answer (the band's 0), and where the chain of
    questions started: once it is answered (the session goes to work), the watcher
    takes the user to the oldest question left, else back there; a question
    dismissed (the turn ends), or the user gone elsewhere, ends the chain there."""

    target: str
    origin: str
    at: float
    reached: bool = False


def _answering_path() -> Path:
    return state_dir() / "answering.json"


def read_answering() -> Answering | None:
    path = _answering_path()
    data = state.read_json(path)
    if data is None:
        return None
    try:
        return Answering(**_known(Answering, data))
    except TypeError as error:
        state.rejected(path, str(error))
        return None


def write_answering(answering: Answering | None) -> None:
    path = _answering_path()
    if answering is None:
        path.unlink(missing_ok=True)
        return
    state.write_json(path, asdict(answering))


def without_gone(trail: Trail, live: list[sessions.Session]) -> Trail | None:
    """The trail without the sessions that ended (a tab closed, a session reopened
    under a new id), None once fewer than two are left."""
    alive = {s.session_id for s in live}
    kept = [i for i, sid in enumerate(trail.sessions) if sid in alive]
    if len(kept) == len(trail.sessions):
        return trail
    if len(kept) < 2:
        return None
    index = max((n for n, i in enumerate(kept) if i <= trail.index), default=0)
    return Trail(
        [trail.sessions[i] for i in kept],
        [trail.names[i] for i in kept],
        index,
        trail.moved_at,
        trail.auto,
    )


def ask_reload() -> None:
    """Every session's mod reloads the plugins once it sees this, newer than its own
    start (it polls `waiting/` with the band)."""
    state.write_text(state_dir() / "reload", str(time.time()))


def _keyboard_path() -> Path:
    return state_dir() / "keyboard"


def last_keystroke() -> float | None:
    """When a key was last pressed in a Claude session, as its mod notes it."""
    try:
        return float(_keyboard_path().read_text())
    except (OSError, ValueError):
        return None


def write_pending(pending: Pending | None) -> None:
    path = _pending_path()
    if pending is None:
        path.unlink(missing_ok=True)
        return
    state.write_json(path, asdict(pending))


def read_pending() -> Pending | None:
    path = _pending_path()
    data = state.read_json(path)
    if data is None:
        return None
    try:
        return Pending(**_known(Pending, data))
    except TypeError as error:
        state.rejected(path, str(error))
        return None


def cancel(reason: str = "") -> None:
    """Called off by the user (a key typed in the session left, a draft there)."""
    state.write_text(_cancel_path(), reason)


def take_cancel() -> str | None:
    path = _cancel_path()
    try:
        reason = path.read_text().strip()
        path.unlink()
    except FileNotFoundError:
        return None
    return reason or "called off"


def _events_path() -> Path:
    return state_dir() / "events.log"


def error_log_path() -> Path:
    return state_dir() / "watch-error.log"


def write_error_log(error: BaseException) -> None:
    """The full traceback of the watcher's last failure, in place of the one
    before."""
    lines = traceback.format_exception(type(error), error, error.__traceback__)
    state.write_text(
        error_log_path(), f"{datetime.now():%Y-%m-%d %H:%M:%S}\n{''.join(lines)}"
    )


def log_event(text: str) -> None:
    """What the watcher decided and why, for `cc-ghostty waiting log`."""
    with state.open_append(_events_path()) as log:
        log.write(f"{datetime.now():%H:%M:%S} {text}\n")


def events(count: int) -> list[str]:
    try:
        return _events_path().read_text().splitlines()[-count:]
    except OSError:
        return []


def trim_events() -> None:
    kept = events(EVENTS_KEPT)
    if kept:
        state.write_text(_events_path(), "\n".join(kept) + "\n")


def pause(seconds: float) -> None:
    state.write_text(_paused_path(), str(time.time() + seconds))


def resume() -> None:
    _paused_path().unlink(missing_ok=True)
    _by_hand_path().unlink(missing_ok=True)


def _by_hand_path() -> Path:
    return state_dir() / "by-hand"


def take_over() -> None:
    """The user walks the round themselves: no switch until they resume."""
    state.touch(_by_hand_path())


def by_hand() -> bool:
    return _by_hand_path().exists()


def paused_until() -> float | None:
    try:
        until = float(_paused_path().read_text())
    except (OSError, ValueError):
        return None
    return until if until > time.time() else None
