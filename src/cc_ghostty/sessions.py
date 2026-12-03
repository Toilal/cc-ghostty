"""Running Claude sessions on this machine, across config dirs, with their tab."""

from __future__ import annotations

from dataclasses import dataclass

from cc_ghostty import claude, procs, registry, repos


@dataclass
class Session:
    session_id: str
    pid: int
    cwd: str
    name: str | None
    account: str | None
    config_dir: str | None
    repo: str | None
    ghostty_surface_id: str | None
    in_ghostty: bool = False


def known_config_dirs() -> list[str | None]:
    dirs: list[str | None] = [None, *claude.extra_config_dirs()]
    dirs += [r.config_dir for r in registry.all_records() if r.config_dir]
    return list(dict.fromkeys(dirs))


def live() -> list[Session]:
    """Interactive sessions held by a running Claude process."""
    found: dict[str, Session] = {}
    for entry in claude.live_sessions(known_config_dirs()):
        if entry.kind not in (None, "interactive") or entry.session_id in found:
            continue
        root = repos.repo_root(entry.cwd) if entry.cwd else None
        surface = procs.environ_var(entry.pid, "GHOSTTY_SURFACE_ID")
        found[entry.session_id] = Session(
            session_id=entry.session_id,
            pid=entry.pid,
            cwd=entry.cwd,
            name=entry.name,
            account=claude.account_email(entry.config_dir),
            config_dir=entry.config_dir,
            repo=str(root) if root else None,
            ghostty_surface_id=surface,
            in_ghostty=bool(surface)
            or procs.environ_var(entry.pid, "TERM_PROGRAM") == "ghostty",
        )
    return sorted(found.values(), key=lambda s: (s.repo or s.cwd, s.name or ""))


MIN_ID_PREFIX = 4


def find(query: str, candidates: list[Session] | None = None) -> list[Session]:
    """Sessions named `query`, else whose id is or starts with it."""
    pool = live() if candidates is None else candidates
    named = [s for s in pool if s.name == query]
    if named:
        return named
    exact = [s for s in pool if s.session_id == query]
    if exact or len(query) < MIN_ID_PREFIX:
        return exact
    return [s for s in pool if s.session_id.startswith(query)]
