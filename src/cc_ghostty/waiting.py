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
from collections.abc import Iterator
from contextlib import contextmanager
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
EMPTY_TICKS_BEFORE_EXIT = 3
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
    """Go `step` sessions back (-1) or forth (1) along the band's list, from
    `from_session`, the one whose band was used, else from the session with the
    keyboard. The name gone to, or None."""
    live = sessions.live()
    listed = roster(live, attention.all_recorded())
    ids = [e.session.session_id for e in listed]
    start = from_session or focused_session(backend.focused_title(), live)
    if start not in ids:
        return None
    index = ids.index(start) + step
    if not 0 <= index < len(ids):
        return None
    return go(backend, ids[index], start, pause)


def go(
    backend: Backend, to_session: str, from_session: str, pause: bool = False
) -> str | None:
    """Bring a session of the band's list to the front, from the one whose band
    picked it, which goes back in the queue. The name gone to, or None."""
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


def roster(
    live: list[sessions.Session], states: dict[str, attention.Attention]
) -> list[Entry]:
    """Every session in Ghostty, as the band lists them: the questions first, then
    the finished turns, each the longest waiting first, then the sessions in no known
    state, then those at work."""
    found = []
    for session in live:
        if not session.in_ghostty:
            continue
        state = states.get(session.session_id)
        found.append(
            Entry(session, state.state if state else "", state.at if state else 0.0)
        )
    return sorted(found, key=lambda e: (_RANKS.get(e.state, 2), e.since, e.name))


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
                    "queued": e.session.session_id in (queued or set()),
                }
                for e in entries
            ]
        )
    )
    tmp.replace(path)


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

    def live(self, now: float) -> list[sessions.Session]:
        if now - self._live_at >= LIVE_REFRESH_SECONDS:
            self._live, self._live_at = sessions.live(), now
        return self._live

    def _set_pending(self, pending: Pending | None, why: str = "") -> None:
        if pending == self.pending:
            return
        if pending is not None:
            log_event(f"announce {pending.kind} switch to {pending.to_name}")
        elif why:
            log_event(f"call off the switch to {self.pending.to_name}: {why}")  # type: ignore[union-attr]
        self.pending = pending
        write_pending(pending)

    def sample(self, now: float) -> bool:
        """Note the user's input since the last sample; False when the desktop
        cannot tell it."""
        raw = idle.seconds()
        if raw is None:
            return False
        self.activity.observe(now, raw, last_keystroke())
        return True

    def tick(self, now: float) -> bool:
        """One look at the desktop; False once there is nothing left to watch."""
        if reason := _take_cancel():
            self._set_pending(None, reason)
            self.switched_while_idle = True
        idle_known = self.sample(now)
        if not idle_known:
            self._set_pending(None, "idle time unknown")
        if self.pending and self.activity.input_after(self.pending.announced_at):
            self._set_pending(None, "keyboard or mouse input")
            self.switched_while_idle = True
        if self.activity.idle_since != self.idle_spell:
            if self.idle_spell is not None:
                self.switched_while_idle = False
            self.idle_spell = self.activity.idle_since
        idle_for = self.activity.idle_for(now)

        live = self.live(now)
        by_id = {s.session_id: s for s in live}
        self._drop_gone_from_trail(live)
        states = attention.all_recorded()
        current = focused_session(self.backend.focused_title(), live)
        if current and current in states:
            attention.mark_served(current)
            states[current].served = True
        if self.home and (self.home not in by_id or current == self.home):
            self.home = None
        waiting = queue(live, states, leaving_out=current)
        queued = {e.session.session_id for e in waiting}
        listed_now = roster(live, states)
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
    return max(f.stat().st_mtime for f in Path(__file__).parent.rglob("*.py"))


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
        pause = TICK_SECONDS / SAMPLES_PER_TICK
        checked = time.time()
        try:
            while watcher.tick(time.time()):
                for _ in range(SAMPLES_PER_TICK - 1):
                    time.sleep(pause)
                    if not watcher.sample(time.time()):
                        break
                time.sleep(pause)
                if time.time() - checked >= CODE_CHECK_SECONDS:
                    checked = time.time()
                    if renewed := _code_stamp() != stamp:
                        break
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
