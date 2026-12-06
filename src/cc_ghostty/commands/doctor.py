from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from cc_ghostty import (
    __version__,
    attention,
    claude,
    ghostty,
    idle,
    layout,
    redact,
    registry,
    runs,
    sessions,
)
from cc_ghostty.waiting import files, watcher

OK, WARN, FAIL = "ok", "warn", "FAIL"
MACOS_MIN_VERSION = (1, 3)
LINUX_MIN_VERSION = (1, 4)
# The engine API the mod needs (band, naming, hand-over); README's requirements too.
MIN_CLAUDE_CODE = (2, 1, 332)


@dataclass
class Check:
    status: str
    label: str
    detail: str = ""


def _run(argv: list[str]) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _version(text: str | None, parts: int = 2) -> tuple[int, ...]:
    found = re.search(r"\.".join([r"(\d+)"] * parts), text or "")
    return tuple(int(p) for p in found.groups()) if found else ()


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(map(str, version))


def _ghostty_linux(path: str | None) -> Check:
    if path is None:
        return Check(FAIL, "ghostty", "not found")
    version = _version(_run(["ghostty", "+version"]))
    if not version:
        return Check(WARN, "ghostty", f"{path}, version unreadable")
    if version < LINUX_MIN_VERSION:
        needed = _dotted(LINUX_MIN_VERSION)
        return Check(
            FAIL, "ghostty", f"{path}, version {_dotted(version)} (needs {needed}+)"
        )
    return Check(OK, "ghostty", f"{path}, version {_dotted(version)}")


def _accessibility(ghostty_on_dbus: bool) -> Check:
    label = "accessibility bus"
    if not ghostty_on_dbus:
        return Check(WARN, label, "not checked: Ghostty is not on D-Bus")
    from cc_ghostty.ghostty.linux import accessible_windows

    windows = accessible_windows(with_tabs=False)
    if not windows:
        return Check(
            WARN,
            label,
            "Ghostty's windows unreadable: no tab order, no automatic switch",
        )
    return Check(OK, label, f"{len(windows)} Ghostty window(s)")


def _linux() -> list[Check]:
    from cc_ghostty.ghostty.linux import (
        DBUS_NAME,
        pane_config,
        pane_config_included,
        pane_config_left_set,
    )

    checks = [_ghostty_linux(shutil.which("ghostty"))]
    gdbus = shutil.which("gdbus")
    checks.append(Check(OK if gdbus else FAIL, "gdbus", gdbus or "not found"))
    on_dbus = False
    if gdbus:
        reply = _run(
            [
                "gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                "--object-path", "/org/freedesktop/DBus",
                "--method", "org.freedesktop.DBus.NameHasOwner", DBUS_NAME,
            ]
        )  # fmt: skip
        on_dbus = reply == "(true,)"
        detail = DBUS_NAME if on_dbus else f"{DBUS_NAME} not owned"
        checks.append(Check(OK if on_dbus else FAIL, "Ghostty on D-Bus", detail))
    checks.append(_accessibility(on_dbus))
    included = pane_config_included()
    checks.append(
        Check(
            OK if included else WARN,
            "panes (split)",
            "Ghostty includes cc-ghostty's pane config"
            if included
            else "run `cc-ghostty setup` once to let split open panes",
        )
    )
    if pane_config_left_set():
        checks.append(
            Check(
                WARN,
                "pane config",
                f"{pane_config()} holds a split's `command` (an interrupted split, "
                "or one under way): run `cc-ghostty setup`",
            )
        )
    return checks


def _macos() -> list[Check]:
    from cc_ghostty.ghostty.macos import APP_PATHS

    checks = []
    app = next((p for p in APP_PATHS if p.exists()), None)
    if app is None:
        return [Check(FAIL, "Ghostty.app", "not found in /Applications")]
    version = _run(
        ["defaults", "read", str(app / "Contents/Info"), "CFBundleShortVersionString"]
    )
    recent = _version(version) >= MACOS_MIN_VERSION
    checks.append(
        Check(
            OK if recent else FAIL,
            "Ghostty.app",
            f"{app}, version {version or '?'}"
            + ("" if recent else " (AppleScript needs 1.3+)"),
        )
    )
    if _run(["pgrep", "-x", "ghostty"]) is None:
        checks.append(Check(WARN, "AppleScript", "Ghostty is not running: not checked"))
        return checks
    # May show macOS's Automation prompt once: that grant is what cc-ghostty needs.
    reply = _run(["osascript", "-e", 'tell application "Ghostty" to get version'])
    checks.append(
        Check(
            OK if reply else FAIL,
            "AppleScript",
            "Ghostty answers"
            if reply
            else "no answer: allow Automation for your terminal in System Settings "
            "> Privacy & Security, and keep `macos-applescript` enabled",
        )
    )
    return checks


def _inside_ghostty() -> Check:
    inside = attention.in_ghostty()
    return Check(OK if inside else WARN, "inside Ghostty", "yes" if inside else "no")


def _claude_code(executable: str) -> Check:
    label = "Claude Code"
    version = _version(_run([executable, "--version"]), 3)
    if not version:
        return Check(WARN, label, "version unreadable")
    if version < MIN_CLAUDE_CODE:
        return Check(
            FAIL,
            label,
            f"{_dotted(version)}: the mod needs {_dotted(MIN_CLAUDE_CODE)}+: no band, "
            "no naming, no hand-over",
        )
    return Check(OK, label, _dotted(version))


def _claude() -> list[Check]:
    if not shutil.which("claude"):
        return [Check(FAIL, "claude", "not found")]
    here = claude.executable()
    shell = os.environ.get("SHELL") or "bash"
    login = _run([shell, "-lc", "command -v claude"])
    detail = here
    if login and login != here:
        detail += f" (a login shell finds {login}; new tabs use {here})"
    return [Check(OK, "claude", detail), _claude_code(here)]


def _accounts(live: list[sessions.Session]) -> list[Check]:
    checks = []
    for config_dir in sessions.known_config_dirs():
        directory = claude.resolve_config_dir(config_dir)
        if not directory.is_dir():
            continue
        email = claude.account_email(config_dir)
        count = sum(1 for s in live if s.config_dir == config_dir)
        checks.append(
            Check(
                OK if email else WARN,
                f"config {directory}",
                f"{email or 'no account'}, {count} running session(s)",
            )
        )
    return checks


def _registry(records: list[registry.SessionRecord]) -> list[Check]:
    if not records:
        return [Check(WARN, "hook records", "none yet: is the plugin installed?")]
    latest = max(r.started_at for r in records)
    when = datetime.fromtimestamp(latest).strftime("%Y-%m-%d %H:%M")
    detail = f"{len(records)} under {registry.sessions_dir()}, last start {when}"
    return [Check(OK, "hook records", detail)]


def _options(records: list[registry.SessionRecord]) -> dict[str, str]:
    """The plugin options the latest session started with."""
    latest = max(records, key=lambda r: r.started_at, default=None)
    return latest.plugin_options if latest else {}


def _auto_switch_on(options: dict[str, str]) -> bool:
    return options.get("auto_switch", attention.SETTING_OFF) != attention.SETTING_OFF


def _idle_time(options: dict[str, str]) -> Check:
    seconds = idle.seconds()
    if seconds is not None:
        return Check(OK, "idle time", f"idle for {seconds:.0f} s")
    if _auto_switch_on(options):
        return Check(
            WARN, "idle time", "unknown: `auto_switch` never fires on this desktop"
        )
    return Check(OK, "idle time", "unknown: only `auto_switch` needs it")


def _running_watcher() -> Check:
    running = files.read_running()
    if running is not None and running.version == __version__:
        return Check(OK, "watcher", f"running, version {running.version}")
    if running is None:
        which, older = "a version that does not tell its own (0.8.0 or before)", True
    else:
        which = f"version {running.version}"
        older = watcher.version_key(running.version) < watcher.version_key(__version__)
    then = (
        "replaced once a session of this version changes state"
        if older
        else "the later one stays"
    )
    return Check(
        WARN, "watcher", f"running, {which}; this cc-ghostty is {__version__}: {then}"
    )


def _watcher(
    in_ghostty: list[sessions.Session], options: dict[str, str], watching: bool
) -> Check:
    if watching:
        return _running_watcher()
    if not in_ghostty:
        return Check(OK, "watcher", "not running: no session in Ghostty")
    # The mod starts it only for the band shown all the time or the automatic switches.
    if options.get("band") == "switches" and not _auto_switch_on(options):
        return Check(OK, "watcher", "not needed: `band` switches, `auto_switch` off")
    return Check(
        WARN,
        "watcher",
        f"not running though {len(in_ghostty)} session(s) run in Ghostty: see "
        "`cc-ghostty waiting log`",
    )


def _mod(in_ghostty: list[sessions.Session], watching: bool) -> Check:
    recorded = [s for s in in_ghostty if registry.get(s.session_id) is not None]
    if not recorded:
        return Check(OK, "mod", "no session of the plugin in Ghostty to check")
    states = attention.all_recorded()
    reporting = sum(1 for s in recorded if s.session_id in states)
    # A session that has not changed state since it started has no record yet.
    if reporting == 0 and not watching:
        return Check(
            WARN,
            "mod",
            f"not loaded: Claude Code {_dotted(MIN_CLAUDE_CODE)}+, then "
            "`/reload-plugins`",
        )
    return Check(OK, "mod", f"{reporting} of {len(recorded)} report their state")


def _tabs(live: list[sessions.Session]) -> Check:
    """Whether tab titles lead to sessions: the tab order, the session that has the
    keyboard, the visited mark and the layout `restore` follows all come from it."""
    label = "tabs"
    in_ghostty = [s for s in live if s.in_ghostty]
    if not in_ghostty:
        return Check(OK, label, "no session in Ghostty to match")
    titles = ghostty.backend().layout()
    if not any(titles):
        return Check(WARN, label, "not checked: Ghostty's tabs cannot be read")
    tabs = runs.live("command")
    matched = {sid for window in layout.match(titles, live, tabs) for sid in window}
    missing = [s for s in in_ghostty if s.session_id not in matched]
    detail = (
        f"{len(in_ghostty) - len(missing)} of {len(in_ghostty)} sessions matched a tab"
    )
    if not missing:
        return Check(OK, label, detail)
    named = Counter(s.name for s in live if s.name)
    tab_names = {tab.name for tab in tabs}
    told, clashes = [], False
    for session in missing:
        if not session.name:
            told.append(f"an unnamed session ({session.session_id[:8]})")
        elif named[session.name] > 1:
            clashes = True
            told.append(
                f"'{session.name}' ({named[session.name]} sessions share this name)"
            )
        elif session.name in tab_names:
            clashes = True
            told.append(f"'{session.name}' (a command tab has this name too)")
        else:
            told.append(f"'{session.name}'")
    detail += f"; unmatched: {', '.join(dict.fromkeys(told))}"
    if len(missing) == len(in_ghostty):
        return Check(WARN, label, f"{detail}: no tab order, no automatic switch")
    # Not a problem by itself: on Linux a tab is titled after one of its panes only.
    return Check(WARN if clashes else OK, label, detail)


def _versions(records: list[registry.SessionRecord]) -> Check:
    running = Counter(
        r.plugin_version for r in records if r.plugin_version and r.running
    )
    if not running:
        return Check(
            OK, "versions", f"{__version__}; no running session recorded its plugin's"
        )
    others = sorted((v, n) for v, n in running.items() if v != __version__)
    if not others:
        return Check(OK, "versions", f"{__version__}, as the running sessions' plugin")
    detail = ", ".join(f"{n} session(s) run plugin {v}" for v, n in others)
    return Check(WARN, "versions", f"this cc-ghostty is {__version__}, {detail}")


def checks() -> list[Check]:
    platform = _macos() if sys.platform == "darwin" else _linux()
    live = sessions.live()
    records = registry.all_records()
    options = _options(records)
    in_ghostty = [s for s in live if s.in_ghostty]
    watching = watcher.is_watching()
    return [
        *platform,
        _inside_ghostty(),
        *_claude(),
        *_accounts(live),
        *_registry(records),
        _idle_time(options),
        _watcher(in_ghostty, options, watching),
        _mod(in_ghostty, watching),
        _tabs(live),
        _versions(records),
    ]


def run(args: argparse.Namespace) -> int:
    found = checks()
    width = max(len(c.label) for c in found)
    for c in found:
        line = f"[{c.status:<4}] {c.label:<{width}}  {c.detail}"
        print(line if args.full else redact.text(line))
    return 1 if any(c.status == FAIL for c in found) else 0
