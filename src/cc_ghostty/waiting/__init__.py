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
import os
import subprocess
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING

from cc_ghostty import attention, idle, layout, selfcmd, sessions
from cc_ghostty.waiting import files, roster

if TYPE_CHECKING:
    from cc_ghostty.ghostty import Backend

COUNTDOWN_SECONDS = 5.0
RETURN_SECONDS = 30.0
CODE_CHECK_SECONDS = 5.0
TICK_SECONDS = 1.0
SAMPLES_PER_TICK = 4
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
    ids = [i for i in roster.listed_ids() if i in in_ghostty] or [
        e.session.session_id
        for e in roster.roster(live, attention.all_recorded(), roster.order())
    ]
    start = from_session or roster.focused_session(backend.focused_title(), live)
    if start not in ids:
        return None
    if len(ids) < 2:
        return None
    index = (ids.index(start) + step) % len(ids)
    return go(backend, ids[index], start, pause)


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
    files.write_trail(
        files.Trail(
            [from_session, to_session], [left_name, name], 1, time.time(), False
        )
    )
    if pause:
        files.take_over()
    files.write_answering(
        files.Answering(to_session, from_session, time.time()) if answer else None
    )
    return name


def _lock_path() -> Path:
    return files.state_dir() / "watch.lock"


class Watcher:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.home: str | None = None
        self.pending: files.Pending | None = None
        self.activity = idle.Activity()
        self.idle_spell: float | None = None
        self.switched_while_idle = False
        self.empty_ticks = 0
        self.listed: list[tuple[str, str, str, bool]] | None = None
        self._live: list[sessions.Session] = []
        self._live_at = 0.0
        self.tabs = roster.Tabs.load()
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
            files.log_event(f"no layout snapshot: {error}")

    def _set_pending(self, pending: files.Pending | None, why: str = "") -> None:
        if pending == self.pending:
            return
        if pending is not None:
            files.log_event(f"announce {pending.kind} switch to {pending.to_name}")
        elif why:
            files.log_event(f"call off the switch to {self.pending.to_name}: {why}")  # type: ignore[union-attr]
        self.pending = pending
        files.write_pending(pending)

    def _back_from_answer(
        self,
        current: str | None,
        states: dict[str, attention.Attention],
        by_id: dict[str, sessions.Session],
        now: float,
    ) -> None:
        answering = files.read_answering()
        if answering is None:
            return
        if answering.target not in by_id or answering.origin not in by_id:
            files.write_answering(None)
            return
        if current == answering.target and not answering.reached:
            answering.reached = True
            files.write_answering(answering)
        if not answering.reached:
            if now - answering.at > ANSWER_REACH_SECONDS:
                files.write_answering(None)
            return
        if current not in (None, answering.target):
            files.write_answering(None)
            files.log_event("left the question for another session: no way back")
            return
        state = states.get(answering.target)
        if state is not None and state.state == attention.WAITING:
            return
        files.write_answering(None)
        asked = by_id[answering.target]
        if state is None or state.state != attention.WORKING:
            # Dismissed (Esc, "Chat about this"): the chain stops here, the user
            # stays to talk it over.
            files.log_event(f"{asked.name}'s question dismissed: no way back")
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
                files.write_answering(
                    files.Answering(following.session_id, answering.origin, now)
                )
                files.log_event(
                    f"answered {asked.name}: on to {following.name}'s question"
                )
            return
        origin = by_id[answering.origin]
        if self.backend.focus(origin):
            files.log_event(f"answered {asked.name}: back to {origin.name}")

    def sample(self, now: float) -> bool:
        """Note the user's input since the last sample; False when the desktop
        cannot tell it, which it is then not asked again for IDLE_RETRY_SECONDS."""
        if self._idle_retry_at is not None and now < self._idle_retry_at:
            return False
        raw = idle.seconds()
        if raw is None:
            if self._idle_retry_at is None:
                files.log_event("idle time unknown: no automatic switch")
            self._idle_retry_at = now + IDLE_RETRY_SECONDS
            return False
        self._idle_retry_at = None
        self.activity.observe(now, raw, files.last_keystroke())
        return True

    def tick(self, now: float) -> bool:
        """One look at the desktop; False once there is nothing left to watch."""
        if reason := files.take_cancel():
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
            self.activity = idle.Activity()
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
        current = roster.focused_session(title, live)
        self.follow_tabs(now, title, live)
        if current and current in states:
            attention.mark_served(current)
            states[current].served = True
        if self.home and (self.home not in by_id or current == self.home):
            self.home = None
        self._back_from_answer(current, states, by_id, now)
        waiting = roster.queue(live, states, leaving_out=current)
        queued = {e.session.session_id for e in waiting}
        listed_now = roster.roster(live, states, roster.order(), self.places)
        listed = [
            (e.session.session_id, e.name, e.state, e.session.session_id in queued)
            for e in listed_now
        ]
        if listed != self.listed:
            self.listed = listed
            roster.write_roster(listed_now, queued)

        settled = not waiting and self.home is None and self.pending is None
        if settled and files.read_trail() is not None:
            files.write_trail(None)
            files.log_event("nothing waits any more: the round is over")
        if not listed_now and settled:
            self.empty_ticks += 1
            return self.empty_ticks < EMPTY_TICKS_BEFORE_EXIT
        self.empty_ticks = 0
        if not idle_known or settled:
            return True
        if files.paused_until() is not None or files.by_hand():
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
                files.Pending(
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
                files.Pending(
                    current, self.home, name, files.HOME, now, now + COUNTDOWN_SECONDS
                )
            )
        return True

    def _follow_pending(
        self,
        now: float,
        current: str | None,
        waiting: list[roster.Entry],
        by_id: dict[str, sessions.Session],
    ) -> None:
        pending = self.pending
        assert pending is not None
        target = by_id.get(pending.to_session)
        still_waits = pending.kind in (files.HOME, files.RETURN) or any(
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
            files.log_event(f"could not focus {pending.to_name}")
            return
        files.log_event(f"switched to {pending.to_name}")
        if pending.kind in (files.HOME, files.RETURN):
            self._went_back(pending, now)
            return
        left = by_id.get(pending.from_session)
        left_name = (left.name if left else None) or pending.from_session[:8]
        files.extend_trail(
            pending.from_session, left_name, pending.to_session, pending.to_name, now
        )
        attention.mark_served(pending.to_session)
        if self.home is None:
            self.home = pending.from_session

    def _drop_gone_from_trail(self, live: list[sessions.Session]) -> None:
        trail = files.read_trail()
        if trail is not None and (kept := files.without_gone(trail, live)) is not trail:
            files.write_trail(kept)

    def _went_back(self, pending: files.Pending, now: float) -> None:
        """Back where the round started, or the last switch undone: the session
        left goes back in the queue, ringing again when nobody visited it."""
        if pending.kind == files.HOME:
            self.home = None
        trail = files.read_trail()
        if trail is not None and pending.to_session in trail.sessions:
            index = trail.sessions.index(pending.to_session)
            files.write_trail(
                files.Trail(trail.sessions, trail.names, index, now, False)
            )
        if pending.kind == files.RETURN:
            _put_back(pending.from_session)
            left = next(
                (s for s in self._live if s.session_id == pending.from_session), None
            )
            if left is not None:
                attention.ring(left.pid)

    def _return_due(self, now: float, current: str | None) -> files.Pending | None:
        """The last switch, with nothing done since: undone, announced in time for
        its countdown to end RETURN_SECONDS after it."""
        trail = files.read_trail()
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
        return files.Pending(
            current,
            back_to,
            trail.names[trail.index - 1],
            files.RETURN,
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
    for path in selfcmd.PACKAGE.rglob("*.py"):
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
                files.log_event(line)
            files.write_error_log(error)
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
        files.trim_events()
        files.log_event("watcher started")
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
                        files.log_event("watcher gave up")
                        break
                    time.sleep(backoff)
                    continue
                failures.clear()
        finally:
            files.write_pending(None)
            roster.write_roster(None)
            files.log_event(
                "watcher restarted on new code" if renewed else "watcher stopped"
            )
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
