"""The sessions waiting for the user: the queue and round the band shows, and the
automatic switches to them once the user is idle (`auto_switch`).

One watcher per machine (`cc-ghostty watch`), started by the sessions in Ghostty and
gone once none runs there. Every second it reads how long the user has been idle and
which terminal has the keyboard (the focused Ghostty window's title, matched to a
session's name), lists every session in Ghostty for the bands (`sessions.json`, see
`roster`) and marks the sessions the user reaches as visited. When the user, in a
Claude session that does not wait for them itself and whose `auto_switch` is on, has
touched nothing for that session's delay, it announces a switch to the next session
of the queue that `auto_switch` lets it take the user to: `pending.json`, which the
mod of the session being left shows as a countdown by its band's button. Input
cancels it; else the watcher focuses that session. One switch per idle period: the
next waits for the user to act and go idle again. A key pressed always ends an idle
spell (the session's mod notes it in `keyboard`), mouse input only when seen again
within a second: a mouse nudged does not; during a countdown any input calls the
switch off.

Each switch extends the round's trail (`trail.json`), which the band of the session
reached lets the user walk back and forth; walking it from a band shown all the
time pauses the switches until the user resumes them (`by-hand`). A switch the user
does nothing after for RETURN_SECONDS is undone: back to the session it left, which
rings again. Once the queue is empty, the watcher brings the user back to where the
round started; once nothing waits and no switch is under way, the trail is cleared.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from cc_ghostty import attention, idle, layout, registry, selfcmd, sessions

if TYPE_CHECKING:
    from cc_ghostty.ghostty import Backend

COUNTDOWN_SECONDS = 5.0
RETURN_SECONDS = 30.0
EVENTS_KEPT = 200
CODE_CHECK_SECONDS = 5.0
TICK_SECONDS = 1.0
SAMPLES_PER_TICK = 4
BURST_SECONDS = 1.0
LIVE_REFRESH_SECONDS = 5.0
# Ghostty's tabs are walked again when the sessions or the focused terminal change
# (a tab opened or closed, the user moving between tabs and panes), else at this
# pace (a tab dragged elsewhere).
LAYOUT_REFRESH_SECONDS = 60.0
EMPTY_TICKS_BEFORE_EXIT = 3
# A desktop that cannot tell the idle time (no Mutter) is asked again this late.
IDLE_RETRY_SECONDS = 60.0
FAILURES_BEFORE_GIVING_UP = 10
LONGEST_BACKOFF_SECONDS = 30.0
ANSWER_REACH_SECONDS = 10.0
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


@dataclass
class Entry:
    session: sessions.Session
    state: str
    since: float

    @property
    def name(self) -> str:
        return self.session.name or self.session.session_id[:8]

    @property
    def started(self) -> float:
        return self.session.started_at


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


def write_trail(trail: Trail | None) -> None:
    path = _trail_path()
    if trail is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(asdict(trail)))
    tmp.replace(path)


def read_trail() -> Trail | None:
    try:
        trail = Trail(**json.loads(_trail_path().read_text()))
    except (OSError, ValueError, TypeError):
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


def _put_back(session_id: str) -> None:
    """A session left before the user dealt with it goes back in the queue."""
    found = attention.recorded(session_id)
    if found is None or found.state == attention.WORKING:
        return
    attention.mark_served(session_id, served=False)


def walk(
    backend: Backend,
    step: int,
    from_session: str | None = None,
    pause: bool = False,
) -> str | None:
    """Go `step` sessions back (-1) or forth (1) round the band's list, from
    `from_session`, the one whose band was used, else from the session with the
    keyboard. The name gone to, or None."""
    live = sessions.live()
    in_ghostty = {s.session_id for s in live if s.in_ghostty}
    ids = [i for i in listed_ids() if i in in_ghostty] or [
        e.session.session_id for e in roster(live, attention.all_recorded(), order())
    ]
    start = from_session or focused_session(backend.focused_title(), live)
    if start not in ids:
        return None
    if len(ids) < 2:
        return None
    index = (ids.index(start) + step) % len(ids)
    return go(backend, ids[index], start, pause)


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
    try:
        return Answering(**json.loads(_answering_path().read_text()))
    except (OSError, ValueError, TypeError):
        return None


def write_answering(answering: Answering | None) -> None:
    path = _answering_path()
    if answering is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(answering)))


def go(
    backend: Backend,
    to_session: str,
    from_session: str,
    pause: bool = False,
    answer: bool = False,
) -> str | None:
    """Bring a session of the band's list to the front, from the one whose band
    picked it, which goes back in the queue; with `answer`, to answer its question,
    coming back once answered. The name gone to, or None."""
    live = sessions.live()
    target = next((s for s in live if s.session_id == to_session), None)
    if target is None or not backend.focus(target):
        return None
    left = next((s for s in live if s.session_id == from_session), None)
    _put_back(from_session)
    name = target.name or to_session[:8]
    left_name = (left.name if left else None) or from_session[:8]
    write_trail(
        Trail([from_session, to_session], [left_name, name], 1, time.time(), False)
    )
    if pause:
        take_over()
    write_answering(
        Answering(to_session, from_session, time.time()) if answer else None
    )
    return name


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


_RANKS = {attention.WAITING: 0, attention.DONE: 1, "": 2, attention.WORKING: 3}

TABS = "tabs"
ORDERS = (TABS, "waiting", "oldest", "newest")


def order() -> str:
    """How the band lists the sessions (the `order` option, the mod's last word)."""
    try:
        found = (state_dir() / "order").read_text().strip()
    except OSError:
        return TABS
    return found if found in ORDERS else TABS


def set_order(value: str) -> None:
    if value not in ORDERS or value == order():
        return
    path = state_dir() / "order"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)


def roster(
    live: list[sessions.Session],
    states: dict[str, attention.Attention],
    by: str = "waiting",
    places: dict[str, int] | None = None,
) -> list[Entry]:
    """Every session in Ghostty, as the band lists them. `waiting`: the questions
    first, then the finished turns, each the longest waiting first, then the
    sessions in no known state, then those at work. `tabs`: at their place among
    Ghostty's tabs (`places`, see `Tabs`), the panes of a tab by start, the sessions
    of no known place last. `oldest`, `newest`: by start."""
    found = []
    for session in live:
        if not session.in_ghostty:
            continue
        state = states.get(session.session_id)
        found.append(
            Entry(session, state.state if state else "", state.at if state else 0.0)
        )
    if by == TABS:
        at = places or {}
        last = len(at) + len(found)
        return sorted(
            found,
            key=lambda e: (at.get(e.session.session_id, last), e.started, e.name),
        )
    if by in ("oldest", "newest"):
        return sorted(found, key=lambda e: (e.started, e.name), reverse=by == "newest")
    return sorted(found, key=lambda e: (_RANKS.get(e.state, 2), e.since, e.name))


@dataclass
class Tabs:
    """Where each session sits among Ghostty's tabs, window by window. A tab's title
    is its focused pane's, so a session in a pane the user is not on shows in no
    title: its tab is learned when the user moves between the panes of a tab, one
    session leaving the titles as another one comes in, and kept (`tabs.json`)."""

    mates: dict[str, str]
    shown: list[str]

    @classmethod
    def load(cls) -> Tabs:
        try:
            data = json.loads((state_dir() / "tabs.json").read_text())
            return cls(dict(data["mates"]), list(data["shown"]))
        except (OSError, ValueError, KeyError, TypeError):
            return cls({}, [])

    def save(self) -> None:
        path = state_dir() / "tabs.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self)))

    def _join(self, a: str, b: str) -> None:
        group, other = self.mates.get(a, a), self.mates.get(b, b)
        for session, g in list(self.mates.items()):
            if g == other:
                self.mates[session] = group
        self.mates[a] = self.mates[b] = group

    def update(
        self, titles: list[list[str]], live: list[sessions.Session]
    ) -> dict[str, int]:
        """Each session's place, from the windows' tab titles in order."""
        shown = [sid for window in layout.match(titles, live) for sid in window]
        alive = {s.session_id for s in live}
        gone = [s for s in self.shown if s not in shown and s in alive]
        came = [s for s in shown if s not in self.shown]
        before = (self.mates.copy(), self.shown)
        if self.shown and len(gone) == 1 and len(came) == 1:
            self._join(gone[0], came[0])
        self.mates = {s: g for s, g in self.mates.items() if s in alive}
        self.shown = shown
        if (self.mates, self.shown) != before:
            self.save()
        position = {sid: i for i, sid in enumerate(shown)}
        places = dict(position)
        for session, group in self.mates.items():
            if session in places:
                continue
            seen = [
                position[m]
                for m, g in self.mates.items()
                if g == group and m in position
            ]
            if seen:
                places[session] = seen[0]
        return places


def _roster_path() -> Path:
    return state_dir() / "sessions.json"


def write_roster(entries: list[Entry] | None, queued: set[str] | None = None) -> None:
    """The band's list as the watcher last saw it: each session's id, name and
    state, and whether it is in the queue (a switch may take the user to it)."""
    path = _roster_path()
    if entries is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(
        json.dumps(
            [
                {
                    "session": e.session.session_id,
                    "name": e.name,
                    "state": e.state,
                    "since": e.since,
                    "queued": e.session.session_id in (queued or set()),
                }
                for e in entries
            ]
        )
    )
    tmp.replace(path)


def note_state(session_id: str, state: str) -> None:
    """A session's new state in the band's list at once, ahead of the watcher's
    next look (which may reorder the list)."""
    path = _roster_path()
    try:
        listed = json.loads(path.read_text())
    except (OSError, ValueError):
        return
    if not isinstance(listed, list):
        return
    changed = False
    for entry in listed:
        if isinstance(entry, dict) and entry.get("session") == session_id:
            changed = entry.get("state") != state
            entry["state"] = state
    if changed:
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(listed))
        tmp.replace(path)


def listed_ids() -> list[str]:
    """The band's list as last written, its ids in order."""
    try:
        listed = json.loads(_roster_path().read_text())
        return [str(e["session"]) for e in listed]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def ask_reload() -> None:
    """Every session's mod reloads the plugins once it sees this, newer than its own
    start (it polls `waiting/` with the band)."""
    path = state_dir() / "reload"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(time.time()))


def _keyboard_path() -> Path:
    return state_dir() / "keyboard"


def last_keystroke() -> float | None:
    """When a key was last pressed in a Claude session, as its mod notes it."""
    try:
        return float(_keyboard_path().read_text())
    except (OSError, ValueError):
        return None


def _lock_path() -> Path:
    return state_dir() / "watch.lock"


def write_pending(pending: Pending | None) -> None:
    path = _pending_path()
    if pending is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(pending)))
    tmp.replace(path)


def read_pending() -> Pending | None:
    try:
        return Pending(**json.loads(_pending_path().read_text()))
    except (OSError, ValueError, TypeError):
        return None


def cancel(reason: str = "") -> None:
    """Called off by the user (a key typed in the session left, a draft there)."""
    path = _cancel_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(reason)


def _take_cancel() -> str | None:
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
    path = error_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = traceback.format_exception(type(error), error, error.__traceback__)
    path.write_text(f"{datetime.now():%Y-%m-%d %H:%M:%S}\n{''.join(lines)}")


def log_event(text: str) -> None:
    """What the watcher decided and why, for `cc-ghostty waiting log`."""
    path = _events_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as log:
        log.write(f"{datetime.now():%H:%M:%S} {text}\n")


def events(count: int) -> list[str]:
    try:
        return _events_path().read_text().splitlines()[-count:]
    except OSError:
        return []


def _trim_events() -> None:
    kept = events(EVENTS_KEPT)
    if kept:
        _events_path().write_text("\n".join(kept) + "\n")


def pause(seconds: float) -> None:
    path = _paused_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(time.time() + seconds))


def resume() -> None:
    _paused_path().unlink(missing_ok=True)
    _by_hand_path().unlink(missing_ok=True)


def _by_hand_path() -> Path:
    return state_dir() / "by-hand"


def take_over() -> None:
    """The user walks the round themselves: no switch until they resume."""
    path = _by_hand_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def by_hand() -> bool:
    return _by_hand_path().exists()


def paused_until() -> float | None:
    try:
        until = float(_paused_path().read_text())
    except (OSError, ValueError):
        return None
    return until if until > time.time() else None


def queue(
    live: list[sessions.Session],
    states: dict[str, attention.Attention],
    leaving_out: str | None = None,
) -> list[Entry]:
    """The sessions in Ghostty waiting for the user, not yet visited: questions
    first, then finished turns, each the longest waiting first."""
    found = []
    for session in live:
        state = states.get(session.session_id)
        if (
            session.session_id == leaving_out
            or not session.in_ghostty
            or state is None
            or state.served
            or state.state == attention.WORKING
        ):
            continue
        found.append(Entry(session, state.state, state.at))
    return sorted(found, key=lambda e: (e.state != attention.WAITING, e.since))


def focused_session(title: str | None, live: list[sessions.Session]) -> str | None:
    """The Claude session whose terminal has the keyboard, by the name its title
    shows; None for a title no single session's name matches (a shell, a dev server,
    a session without a name)."""
    if not title:
        return None
    key = layout.title_key(title)
    named = [s.session_id for s in live if s.name and s.name == key]
    return named[0] if len(named) == 1 else None


class Activity:
    """The user's input, from samples of the desktop's idle time (keyboard and mouse
    alike) and the keystrokes Claude sessions note. A key always ends an idle spell;
    other input only when seen again within BURST_SECONDS (a move, a scroll), so a
    mouse nudged or a desk bumped does not."""

    def __init__(self) -> None:
        self.last_input: float | None = None
        self.idle_since: float | None = None
        self.last_keystroke: float | None = None
        self._recent: list[float] = []

    def observe(
        self, now: float, idle_for: float, keystroke: float | None = None
    ) -> None:
        last = now - idle_for
        if self.last_input is None or self.idle_since is None:
            self.last_input = self.idle_since = last
            self.last_keystroke = keystroke
            return
        if keystroke is not None and keystroke != self.last_keystroke:
            self.last_keystroke = keystroke
            self.idle_since = max(self.idle_since, keystroke)
            self.last_input = max(self.last_input, keystroke)
        if last <= self.last_input + 0.05:
            return
        self.last_input = last
        self._recent = [t for t in self._recent if last - t <= BURST_SECONDS] + [last]
        if len(self._recent) >= 2:
            self.idle_since = last

    def idle_for(self, now: float) -> float:
        return now - (self.idle_since if self.idle_since is not None else now)

    def input_after(self, moment: float) -> bool:
        """Any input, a lone event too, since `moment`."""
        return self.last_input is not None and self.last_input > moment


class Watcher:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.home: str | None = None
        self.pending: Pending | None = None
        self.activity = Activity()
        self.idle_spell: float | None = None
        self.switched_while_idle = False
        self.empty_ticks = 0
        self.listed: list[tuple[str, str, str, bool]] | None = None
        self._live: list[sessions.Session] = []
        self._live_at = 0.0
        self.tabs = Tabs.load()
        self.places: dict[str, int] = {}
        self._walked: tuple[float, frozenset[str], str] | None = None
        self.needs_idle = True
        self.idle_known = True
        self._idle_retry_at: float | None = None

    def live(self, now: float) -> list[sessions.Session]:
        if now - self._live_at >= LIVE_REFRESH_SECONDS:
            self._live, self._live_at = sessions.live(), now
        return self._live

    def follow_tabs(
        self, now: float, title: str | None, live: list[sessions.Session]
    ) -> None:
        """Each session's place among Ghostty's tabs, for the `tabs` order, and the
        layout snapshot `restore` follows: walking every tab costs the
        accessibility tree a lot, so only when it may have changed."""
        ids = frozenset(s.session_id for s in live)
        focused = layout.title_key(title or "")
        if self._walked is not None:
            at, walked_ids, walked_focus = self._walked
            if (
                ids == walked_ids
                and focused == walked_focus
                and now - at < LAYOUT_REFRESH_SECONDS
            ):
                return
        titles = self.backend.layout()
        self._walked = (now, ids, focused)
        self.places = self.tabs.update(titles, live)
        try:
            layout.record(titles, live)
        except OSError as error:
            log_event(f"no layout snapshot: {error}")

    def _set_pending(self, pending: Pending | None, why: str = "") -> None:
        if pending == self.pending:
            return
        if pending is not None:
            log_event(f"announce {pending.kind} switch to {pending.to_name}")
        elif why:
            log_event(f"call off the switch to {self.pending.to_name}: {why}")  # type: ignore[union-attr]
        self.pending = pending
        write_pending(pending)

    def _back_from_answer(
        self,
        current: str | None,
        states: dict[str, attention.Attention],
        by_id: dict[str, sessions.Session],
        now: float,
    ) -> None:
        answering = read_answering()
        if answering is None:
            return
        if answering.target not in by_id or answering.origin not in by_id:
            write_answering(None)
            return
        if current == answering.target and not answering.reached:
            answering.reached = True
            write_answering(answering)
        if not answering.reached:
            if now - answering.at > ANSWER_REACH_SECONDS:
                write_answering(None)
            return
        if current not in (None, answering.target):
            write_answering(None)
            log_event("left the question for another session: no way back")
            return
        state = states.get(answering.target)
        if state is not None and state.state == attention.WAITING:
            return
        write_answering(None)
        asked = by_id[answering.target]
        if state is None or state.state != attention.WORKING:
            # Dismissed (Esc, "Chat about this"): the chain stops here, the user
            # stays to talk it over.
            log_event(f"{asked.name}'s question dismissed: no way back")
            return
        others = [
            (s.at, sid)
            for sid, s in states.items()
            if s.state == attention.WAITING
            and sid in by_id
            and by_id[sid].in_ghostty
            and sid not in (answering.target, answering.origin)
        ]
        if others:
            following = by_id[min(others)[1]]
            if self.backend.focus(following):
                write_answering(Answering(following.session_id, answering.origin, now))
                log_event(f"answered {asked.name}: on to {following.name}'s question")
            return
        origin = by_id[answering.origin]
        if self.backend.focus(origin):
            log_event(f"answered {asked.name}: back to {origin.name}")

    def sample(self, now: float) -> bool:
        """Note the user's input since the last sample; False when the desktop
        cannot tell it, which it is then not asked again for IDLE_RETRY_SECONDS."""
        if self._idle_retry_at is not None and now < self._idle_retry_at:
            return False
        raw = idle.seconds()
        if raw is None:
            if self._idle_retry_at is None:
                log_event("idle time unknown: no automatic switch")
            self._idle_retry_at = now + IDLE_RETRY_SECONDS
            return False
        self._idle_retry_at = None
        self.activity.observe(now, raw, last_keystroke())
        return True

    def tick(self, now: float) -> bool:
        """One look at the desktop; False once there is nothing left to watch."""
        if reason := _take_cancel():
            self._set_pending(None, reason)
            self.switched_while_idle = True
        live = self.live(now)
        by_id = {s.session_id: s for s in live}
        states = attention.all_recorded()
        # The user's input matters only to automatic switches: without any, the
        # desktop is not asked for it.
        self.needs_idle = self.pending is not None or any(
            state.auto_switch != attention.SETTING_OFF
            for sid, state in states.items()
            if sid in by_id
        )
        if not self.needs_idle:
            self.activity = Activity()
        idle_known = self.needs_idle and self.sample(now)
        self.idle_known = idle_known
        if self.needs_idle and not idle_known:
            self._set_pending(None, "idle time unknown")
        if self.pending and self.activity.input_after(self.pending.announced_at):
            self._set_pending(None, "keyboard or mouse input")
            self.switched_while_idle = True
        if self.activity.idle_since != self.idle_spell:
            if self.idle_spell is not None:
                self.switched_while_idle = False
            self.idle_spell = self.activity.idle_since
        idle_for = self.activity.idle_for(now)

        self._drop_gone_from_trail(live)
        title = self.backend.focused_title()
        current = focused_session(title, live)
        self.follow_tabs(now, title, live)
        if current and current in states:
            attention.mark_served(current)
            states[current].served = True
        if self.home and (self.home not in by_id or current == self.home):
            self.home = None
        self._back_from_answer(current, states, by_id, now)
        waiting = queue(live, states, leaving_out=current)
        queued = {e.session.session_id for e in waiting}
        listed_now = roster(live, states, order(), self.places)
        listed = [
            (e.session.session_id, e.name, e.state, e.session.session_id in queued)
            for e in listed_now
        ]
        if listed != self.listed:
            self.listed = listed
            write_roster(listed_now, queued)

        settled = not waiting and self.home is None and self.pending is None
        if settled and read_trail() is not None:
            write_trail(None)
            log_event("nothing waits any more: the round is over")
        if not listed_now and settled:
            self.empty_ticks += 1
            return self.empty_ticks < EMPTY_TICKS_BEFORE_EXIT
        self.empty_ticks = 0
        if not idle_known or settled:
            return True
        if paused_until() is not None or by_hand():
            self._set_pending(None, "paused")
            return True
        if self.pending is not None:
            self._follow_pending(now, current, waiting, by_id)
            return True
        if returning := self._return_due(now, current):
            self._set_pending(returning)
            return True
        if self.switched_while_idle or current is None:
            return True
        here = states.get(current)
        if (
            here is None
            or here.auto_switch == attention.SETTING_OFF
            or here.state == attention.WAITING
            or idle_for < here.delay
        ):
            return True
        switchable = [
            e
            for e in waiting
            if attention.applies(e.state, states[e.session.session_id].auto_switch)
        ]
        if switchable:
            target = switchable[0]
            self._set_pending(
                Pending(
                    current,
                    target.session.session_id,
                    target.name,
                    target.state,
                    now,
                    now + COUNTDOWN_SECONDS,
                )
            )
        elif self.home and self.home != current:
            home = by_id[self.home]
            name = home.name or home.session_id[:8]
            self._set_pending(
                Pending(current, self.home, name, HOME, now, now + COUNTDOWN_SECONDS)
            )
        return True

    def _follow_pending(
        self,
        now: float,
        current: str | None,
        waiting: list[Entry],
        by_id: dict[str, sessions.Session],
    ) -> None:
        pending = self.pending
        assert pending is not None
        target = by_id.get(pending.to_session)
        still_waits = pending.kind in (HOME, RETURN) or any(
            e.session.session_id == pending.to_session for e in waiting
        )
        if current != pending.from_session or target is None or not still_waits:
            why = (
                f"focus now on {self.backend.focused_title()!r}"
                if current != pending.from_session
                else "target gone"
                if target is None
                else "target no longer waits"
            )
            self._set_pending(None, why)
            return
        if now < pending.deadline:
            return
        self._set_pending(None)
        self.switched_while_idle = True
        if not self.backend.focus(target):
            log_event(f"could not focus {pending.to_name}")
            return
        log_event(f"switched to {pending.to_name}")
        if pending.kind in (HOME, RETURN):
            self._went_back(pending, now)
            return
        left = by_id.get(pending.from_session)
        left_name = (left.name if left else None) or pending.from_session[:8]
        extend_trail(
            pending.from_session, left_name, pending.to_session, pending.to_name, now
        )
        attention.mark_served(pending.to_session)
        if self.home is None:
            self.home = pending.from_session

    def _drop_gone_from_trail(self, live: list[sessions.Session]) -> None:
        trail = read_trail()
        if trail is not None and (kept := without_gone(trail, live)) is not trail:
            write_trail(kept)

    def _went_back(self, pending: Pending, now: float) -> None:
        """Back where the round started, or the last switch undone: the session
        left goes back in the queue, ringing again when nobody visited it."""
        if pending.kind == HOME:
            self.home = None
        trail = read_trail()
        if trail is not None and pending.to_session in trail.sessions:
            index = trail.sessions.index(pending.to_session)
            write_trail(Trail(trail.sessions, trail.names, index, now, False))
        if pending.kind == RETURN:
            _put_back(pending.from_session)
            left = next(
                (s for s in self._live if s.session_id == pending.from_session), None
            )
            if left is not None:
                attention.ring(left.pid)

    def _return_due(self, now: float, current: str | None) -> Pending | None:
        """The last switch, with nothing done since: undone, announced in time for
        its countdown to end RETURN_SECONDS after it."""
        trail = read_trail()
        if (
            trail is None
            or not trail.auto
            or trail.index == 0
            or current != trail.current
            or self.activity.input_after(trail.moved_at)
            or now < trail.moved_at + RETURN_SECONDS - COUNTDOWN_SECONDS
        ):
            return None
        back_to = trail.sessions[trail.index - 1]
        return Pending(
            current,
            back_to,
            trail.names[trail.index - 1],
            RETURN,
            now,
            now + COUNTDOWN_SECONDS,
        )


@contextmanager
def _watch_lock() -> Iterator[bool]:
    path = _lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def is_watching() -> bool:
    with _watch_lock() as free:
        return not free


def _code_stamp() -> float:
    """When cc-ghostty's code last changed on disk."""
    stamps = []
    for path in Path(__file__).parent.rglob("*.py"):
        # An update replacing files as this runs.
        with suppress(OSError):
            stamps.append(path.stat().st_mtime)
    return max(stamps, default=0.0)


class _Failures:
    """The watcher's failed ticks in a row: each logged once while it repeats, its
    traceback kept, and the pause before the next tick."""

    def __init__(self) -> None:
        self.count = 0
        self.last: str | None = None

    def note(self, error: Exception) -> float:
        """Records a failure; the seconds to wait before the next tick."""
        self.count += 1
        frame = traceback.extract_tb(error.__traceback__)[-1]
        where = f"{Path(frame.filename).name}:{frame.lineno}"
        line = f"tick failed: {type(error).__name__}: {error} ({where})"
        with suppress(OSError):
            if line != self.last:
                log_event(line)
            write_error_log(error)
        self.last = line
        return float(min(2 ** (self.count - 1), LONGEST_BACKOFF_SECONDS))

    def clear(self) -> None:
        self.count, self.last = 0, None

    @property
    def too_many(self) -> bool:
        return self.count >= FAILURES_BEFORE_GIVING_UP


def _turn(watcher: Watcher) -> bool:
    """One tick, then the pause until the next (sampling the user's input
    meanwhile when switches need it); False once there is nothing left to watch."""
    if not watcher.tick(time.time()):
        return False
    if not watcher.needs_idle or not watcher.idle_known:
        time.sleep(TICK_SECONDS)
        return True
    pause = TICK_SECONDS / SAMPLES_PER_TICK
    for _ in range(SAMPLES_PER_TICK - 1):
        time.sleep(pause)
        if not watcher.sample(time.time()):
            break
    time.sleep(pause)
    return True


def watch(backend: Backend) -> None:
    """Run the watcher until the queue is empty; returns at once when another runs.
    New code on disk (an update, a change while developing) restarts it."""
    stamp, renewed = _code_stamp(), False
    with _watch_lock() as mine:
        if not mine:
            return
        _trim_events()
        log_event("watcher started")
        watcher = Watcher(backend)
        failures = _Failures()
        checked = time.time()
        try:
            while True:
                try:
                    if not _turn(watcher):
                        break
                    if time.time() - checked >= CODE_CHECK_SECONDS:
                        checked = time.time()
                        if renewed := _code_stamp() != stamp:
                            break
                except Exception as error:
                    with suppress(Exception):
                        watcher._set_pending(None, "tick failed")
                    backoff = failures.note(error)
                    if failures.too_many:
                        log_event("watcher gave up")
                        break
                    time.sleep(backoff)
                    continue
                failures.clear()
        finally:
            write_pending(None)
            write_roster(None)
            log_event("watcher restarted on new code" if renewed else "watcher stopped")
    if renewed:
        command = selfcmd.argv("watch")
        os.execv(command[0], command)


def ensure_watching() -> None:
    """Start the watcher in the background unless one runs."""
    if is_watching():
        return
    subprocess.Popen(
        selfcmd.argv("watch"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
