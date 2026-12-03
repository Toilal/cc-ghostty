"""Find interrupted Claude Code sessions and build the commands that resume them."""

from __future__ import annotations

import shlex
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from cc_ghostty import claude, registry, runs

BATCH_WINDOW_SECONDS = 120
IDLE_FOR_SUMMARY_SECONDS = 3600


@dataclass
class Candidate:
    session_id: str
    cwd: str
    config_dir: str | None
    interrupted_at: float
    title: str | None = None
    run_id: str | None = None

    @property
    def account(self) -> str | None:
        return claude.account_email(self.config_dir)


def _known_config_dirs(records: Iterable[registry.SessionRecord]) -> list[str | None]:
    dirs: list[str | None] = [None, *claude.extra_config_dirs()]
    dirs += [r.config_dir for r in records if r.config_dir]
    return list(dict.fromkeys(dirs))


def _registry_pick(record: registry.SessionRecord, closed: bool) -> bool:
    if closed:
        return record.end_reason in registry.CLOSED_END_REASONS
    return not record.deliberately_ended


def from_registry(since: float, closed: bool = False) -> list[Candidate]:
    """Sessions the hooks recorded as interrupted, or as closed with `closed`."""
    records = registry.all_records()
    live = claude.live_session_ids(_known_config_dirs(records))
    candidates = []
    for record in records:
        if (
            record.running
            or record.session_id in live
            or not _registry_pick(record, closed)
        ):
            continue
        transcript = Path(record.transcript_path) if record.transcript_path else None
        if transcript is None or not transcript.exists():
            transcript = claude.find_transcript(record.config_dir, record.session_id)
        info = claude.read_transcript(transcript) if transcript else None
        interrupted_at = record.ended_at or (info.mtime if info else record.started_at)
        if interrupted_at < since:
            continue
        candidates.append(
            Candidate(
                session_id=record.session_id,
                cwd=record.cwd,
                config_dir=record.config_dir,
                interrupted_at=interrupted_at,
                title=info.title if info else None,
            )
        )
    return candidates


def from_transcripts(
    since: float, config_dirs: Iterable[str | None]
) -> list[Candidate]:
    """Hook-less fallback: transcripts written recently whose session no longer runs."""
    config_dirs = list(dict.fromkeys(config_dirs))
    live = claude.live_session_ids(config_dirs)
    ended = {r.session_id for r in registry.all_records() if r.deliberately_ended}
    candidates = []
    for config_dir in config_dirs:
        for path in claude.recent_transcripts(config_dir, since):
            if path.stem in live or path.stem in ended:
                continue
            info = claude.read_transcript(path)
            if not info.interactive or not info.cwd:
                continue
            candidates.append(
                Candidate(
                    session_id=info.session_id,
                    cwd=info.cwd,
                    config_dir=config_dir,
                    interrupted_at=info.mtime,
                    title=info.title,
                )
            )
    return candidates


def scan_config_dirs(extra: Iterable[str]) -> list[str | None]:
    return [*_known_config_dirs(registry.all_records()), *extra]


def last_batch(
    candidates: list[Candidate], window: float = BATCH_WINDOW_SECONDS
) -> list[Candidate]:
    """Sessions interrupted together with the most recent one (e.g. one crash), or
    closed together (e.g. one window)."""
    if not candidates:
        return []
    latest = max(c.interrupted_at for c in candidates)
    return [c for c in candidates if latest - c.interrupted_at <= window]


def filter_account(candidates: list[Candidate], pattern: str | None) -> list[Candidate]:
    if not pattern:
        return candidates
    needle = pattern.lower()
    return [c for c in candidates if needle in (c.account or "").lower()]


def _run_pick(record: runs.RunRecord, closed: bool) -> bool:
    if closed:
        return record.end_reason in registry.CLOSED_END_REASONS
    return record.interrupted


def from_runs(since: float, closed: bool = False) -> list[Candidate]:
    """Tabs cc-ghostty opened that a signal ended, or that were closed with `closed`:
    Claude sessions and commands."""
    return [
        Candidate(
            session_id=record.key,
            cwd=record.cwd,
            config_dir=record.config_dir,
            interrupted_at=record.interrupted_at(),
            title=record.name,
            run_id=record.run_id,
        )
        for record in runs.all_records()
        if not record.running
        and _run_pick(record, closed)
        and record.interrupted_at() >= since
    ]


def merge(*groups: Iterable[Candidate]) -> list[Candidate]:
    """One candidate per session, the tab cc-ghostty opened for it first."""
    merged: dict[str, Candidate] = {}
    for group in groups:
        for candidate in group:
            if candidate.run_id or candidate.session_id not in merged:
                merged[candidate.session_id] = candidate
    return list(merged.values())


def resume_claude_command(candidate: Candidate) -> str:
    """The shell command resuming the session, run in its directory."""
    resume = shlex.join([claude.executable(), "--resume", candidate.session_id])
    return f"{claude.account_env(candidate.config_dir)} && {resume}"


def resume_command(candidate: Candidate) -> str:
    """The resume command as a one-liner to paste into a terminal."""
    return f"cd {shlex.quote(candidate.cwd)} && {resume_claude_command(candidate)}"


@dataclass
class Summary:
    last_active: float
    last_prompt: str | None = None
    last_reply: str | None = None


def summary(candidate: Candidate) -> Summary:
    """Where the session stopped; a command tab, which has no transcript, last
    worked when it was interrupted."""
    transcript = claude.find_transcript(candidate.config_dir, candidate.session_id)
    if transcript is None:
        return Summary(candidate.interrupted_at)
    activity = claude.read_activity(transcript)
    return Summary(
        activity.last_active or candidate.interrupted_at,
        activity.last_prompt,
        activity.last_reply,
    )


def long_idle(summaries: Iterable[Summary], now: float | None = None) -> bool:
    """Whether even the latest of these sessions stopped working long ago: back
    the next day, rather than after a crash."""
    latest = max((s.last_active for s in summaries), default=None)
    now = time.time() if now is None else now
    return latest is not None and now - latest >= IDLE_FOR_SUMMARY_SECONDS


def default_since(hours: float) -> float:
    return time.time() - hours * 3600
