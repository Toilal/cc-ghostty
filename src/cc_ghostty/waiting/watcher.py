"""The watcher (`cc-ghostty watch`): one per machine, under a lock, looking at the
desktop every second while sessions run in Ghostty, and restarting itself on new
code.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from cc_ghostty import attention, idle, layout, selfcmd, sessions
from cc_ghostty.waiting import files, moves, roster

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
# After a question is answered, the user is taken on once no input was seen for
# this long: keys still being typed must not land in the next session.
ANSWER_QUIET_SECONDS = 1.0
# Still at the keyboard this long after answering, the user stays.
ANSWER_STAY_SECONDS = 10.0


def _lock_path() -> Path:
    return files.state_dir() / "watch.lock"


@dataclass
class Seen:
    """One look at the desktop: the sessions and their states, the user's input,
    the terminal with the keyboard (`current`, the session it shows), the queue
    (`waiting`), the round's trail without the sessions gone (`gone_from_trail`
    when some were, for `publish` to write), and whether the switches are paused
    or walked by hand (`paused`)."""

    now: float
    live: list[sessions.Session]
    states: dict[str, attention.Attention]
    idle_known: bool
    idle_for: float
    last_input: float | None
    title: str | None
    current: str | None
    waiting: list[roster.Entry]
    trail: files.Trail | None
    paused: bool
    gone_from_trail: bool = False
    by_id: dict[str, sessions.Session] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.by_id = {s.session_id: s for s in self.live}

    def input_after(self, moment: float) -> bool:
        return self.last_input is not None and self.last_input > moment


@dataclass(frozen=True)
class Decision:
    """At most one of: a switch to announce, why to call the one announced off, the
    switch to carry out now. None of them: nothing to do."""

    announce: files.Pending | None = None
    call_off: str | None = None
    switch: files.Pending | None = None


class Watcher:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.home: str | None = None
        self.pending: files.Pending | None = None
        self.answered: tuple[str, float] | None = None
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

    def _back_from_answer(self, seen: Seen) -> None:
        answering = files.read_answering()
        if answering is None:
            self.answered = None
            return
        current, states, by_id, now = seen.current, seen.states, seen.by_id, seen.now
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
            self.answered = None
            return
        asked = by_id[answering.target]
        if self.answered is None or self.answered[0] != answering.target:
            if state is None or state.state != attention.WORKING:
                # Dismissed (Esc, "Chat about this"): the chain stops here, the user
                # stays to talk it over.
                files.write_answering(None)
                files.log_event(f"{asked.name}'s question dismissed: no way back")
                return
            self.answered = (answering.target, now)
        answered_at = self.answered[1]
        if now - answered_at > ANSWER_STAY_SECONDS:
            files.write_answering(None)
            files.log_event(f"still typing after answering {asked.name}: no way back")
            return
        if not _quiet(seen, answered_at):
            return
        files.write_answering(None)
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

    def observe(self, now: float) -> Seen:
        """Every read of one look at the desktop: the sessions and their states, the
        user's input, the terminal with the keyboard, the round's trail and the
        pause."""
        began = time.monotonic()
        live = self.live(now)
        states = attention.all_recorded()
        alive = {s.session_id for s in live}
        answering = files.read_answering() is not None
        # The user's input matters only to automatic switches and to the move that
        # follows an answer: without any, the desktop is not asked for it.
        self.needs_idle = (
            self.pending is not None
            or answering
            or any(
                state.auto_switch != attention.SETTING_OFF
                for sid, state in states.items()
                if sid in alive
            )
        )
        if not self.needs_idle:
            self.activity = idle.Activity()
        # The idle time counts back from the moment it is read: taken as read at
        # `now`, after reads that took a while, one input would be placed too early,
        # and seen again, later, by the next sample.
        sampled_at = now + (time.monotonic() - began)
        self.idle_known = self.needs_idle and self.sample(sampled_at)
        title = self.backend.focused_title()
        current = roster.focused_session(title, live)
        on_disk = files.read_trail()
        trail = files.without_gone(on_disk, live) if on_disk is not None else None
        return Seen(
            now=now,
            live=live,
            states=states,
            idle_known=self.idle_known,
            idle_for=self.activity.idle_for(sampled_at),
            last_input=self.activity.last_input,
            title=title,
            current=current,
            waiting=roster.queue(live, states, leaving_out=current),
            trail=trail,
            gone_from_trail=trail is not on_disk,
            paused=files.paused_until() is not None or files.by_hand(),
        )

    def _heed_input(self, seen: Seen) -> None:
        """The switch announced called off by input, or when input cannot be told;
        a new idle spell, which allows a new switch."""
        if self.needs_idle and not seen.idle_known:
            self._set_pending(None, "idle time unknown")
        if self.pending and self.activity.input_after(self.pending.announced_at):
            self._set_pending(None, "keyboard or mouse input")
            self.switched_while_idle = True
        if self.activity.idle_since != self.idle_spell:
            if self.idle_spell is not None:
                self.switched_while_idle = False
            self.idle_spell = self.activity.idle_since

    def publish(self, seen: Seen) -> list[roster.Entry]:
        """What a look found, written for the others: the trail without the
        sessions gone, the tabs, the session reached marked as visited, and the
        band's list (`sessions.json`), which it returns."""
        if seen.gone_from_trail:
            files.write_trail(seen.trail)
        self.follow_tabs(seen.now, seen.title, seen.live)
        if seen.current and seen.current in seen.states:
            attention.mark_served(seen.current, seen.states[seen.current])
        listed_now = roster.roster(seen.live, seen.states, roster.order(), self.places)
        queued = {e.session.session_id for e in seen.waiting}
        listed = [
            (e.session.session_id, e.name, e.state, e.session.session_id in queued)
            for e in listed_now
        ]
        if listed != self.listed:
            self.listed = listed
            roster.write_roster(listed_now, queued)
        return listed_now

    def tick(self, now: float) -> bool:
        """One look at the desktop; False once there is nothing left to watch."""
        # Ahead of the look: a switch called off changes whether it asks the idle
        # time.
        if reason := files.take_cancel():
            self._set_pending(None, reason)
            self.switched_while_idle = True
        seen = self.observe(now)
        self._heed_input(seen)
        if self.home and (self.home not in seen.by_id or seen.current == self.home):
            self.home = None
        listed = self.publish(seen)
        self._back_from_answer(seen)
        settled = not seen.waiting and self.home is None and self.pending is None
        if settled and seen.trail is not None:
            files.write_trail(None)
            files.log_event("nothing waits any more: the round is over")
        if not listed and settled:
            self.empty_ticks += 1
            return self.empty_ticks < EMPTY_TICKS_BEFORE_EXIT
        self.empty_ticks = 0
        decision = decide(seen, self.pending, self.home, self.switched_while_idle)
        if decision.call_off is not None:
            self._set_pending(None, decision.call_off)
        elif decision.announce is not None:
            self._set_pending(decision.announce)
        elif decision.switch is not None:
            self._switch(decision.switch, seen)
        return True

    def _switch(self, pending: files.Pending, seen: Seen) -> None:
        self._set_pending(None)
        self.switched_while_idle = True
        if not self.backend.focus(seen.by_id[pending.to_session]):
            files.log_event(f"could not focus {pending.to_name}")
            return
        files.log_event(f"switched to {pending.to_name}")
        if pending.kind in (files.HOME, files.RETURN):
            self._went_back(pending, seen.now)
            return
        left = seen.by_id.get(pending.from_session)
        left_name = (left.name if left else None) or pending.from_session[:8]
        files.extend_trail(
            pending.from_session,
            left_name,
            pending.to_session,
            pending.to_name,
            seen.now,
        )
        attention.mark_served(pending.to_session, seen.states.get(pending.to_session))
        if self.home is None:
            self.home = pending.from_session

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
            moves.put_back(pending.from_session)
            left = next(
                (s for s in self._live if s.session_id == pending.from_session), None
            )
            if left is not None:
                attention.ring(left.pid)


def _quiet(seen: Seen, since: float) -> bool:
    """No input for ANSWER_QUIET_SECONDS. Where the desktop cannot tell the user's
    input, the keys the sessions' mods note stand for it, counted from `since` at
    the earliest."""
    known = [seen.last_input, files.last_keystroke()]
    if not seen.idle_known:
        known.append(since)
    last = max((t for t in known if t is not None), default=since)
    return seen.now - last >= ANSWER_QUIET_SECONDS


def decide(
    seen: Seen,
    pending: files.Pending | None,
    home: str | None,
    switched_while_idle: bool,
) -> Decision:
    """What to do after a look: announce a switch (to the next session of the queue
    `auto_switch` lets the user be taken to, back to the session the last switch
    left, or home once the queue is empty), call the one announced off, or carry it
    out once its countdown ends. One switch per idle spell (`switched_while_idle`),
    none away from a question, none while paused."""
    settled = not seen.waiting and home is None and pending is None
    if not seen.idle_known or settled:
        return Decision()
    if seen.paused:
        return Decision(call_off="paused")
    if pending is not None:
        return _follow(seen, pending)
    if returning := _return_due(seen):
        return Decision(announce=returning)
    current = seen.current
    if switched_while_idle or current is None:
        return Decision()
    here = seen.states.get(current)
    if (
        here is None
        or here.auto_switch == attention.SETTING_OFF
        or here.state == attention.WAITING
        or seen.idle_for < here.delay
    ):
        return Decision()
    switchable = [
        e
        for e in seen.waiting
        if attention.applies(e.state, seen.states[e.session.session_id].auto_switch)
    ]
    now = seen.now
    if switchable:
        target = switchable[0]
        return Decision(
            announce=files.Pending(
                current,
                target.session.session_id,
                target.name,
                target.state,
                now,
                now + COUNTDOWN_SECONDS,
            )
        )
    if home and home != current:
        found = seen.by_id[home]
        name = found.name or found.session_id[:8]
        return Decision(
            announce=files.Pending(
                current, home, name, files.HOME, now, now + COUNTDOWN_SECONDS
            )
        )
    return Decision()


def _follow(seen: Seen, pending: files.Pending) -> Decision:
    """The switch announced, called off once the user, its target or the target's
    wait is gone, carried out at its deadline."""
    if seen.current != pending.from_session:
        return Decision(call_off=f"focus now on {seen.title!r}")
    if pending.to_session not in seen.by_id:
        return Decision(call_off="target gone")
    still_waits = pending.kind in (files.HOME, files.RETURN) or any(
        e.session.session_id == pending.to_session for e in seen.waiting
    )
    if not still_waits:
        return Decision(call_off="target no longer waits")
    if seen.now < pending.deadline:
        return Decision()
    return Decision(switch=pending)


def _return_due(seen: Seen) -> files.Pending | None:
    """The last switch, with nothing done since: undone, announced in time for its
    countdown to end RETURN_SECONDS after it."""
    trail = seen.trail
    if (
        trail is None
        or not trail.auto
        or trail.index == 0
        or seen.current != trail.current
        or seen.input_after(trail.moved_at)
        or seen.now < trail.moved_at + RETURN_SECONDS - COUNTDOWN_SECONDS
    ):
        return None
    return files.Pending(
        trail.current,
        trail.sessions[trail.index - 1],
        trail.names[trail.index - 1],
        files.RETURN,
        seen.now,
        seen.now + COUNTDOWN_SECONDS,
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
        # Left by a watcher killed during a countdown.
        files.write_pending(None)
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
