from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime

from cc_ghostty import claude, redact, registry, sessions

OK, WARN, FAIL = "ok", "warn", "FAIL"
MACOS_MIN_VERSION = (1, 3)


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


def _linux() -> list[Check]:
    from cc_ghostty.ghostty.linux import (
        DBUS_NAME,
        pane_config,
        pane_config_included,
        pane_config_left_set,
    )

    checks = []
    for tool in ("ghostty", "gdbus"):
        path = shutil.which(tool)
        checks.append(Check(OK if path else FAIL, tool, path or "not found"))
    if shutil.which("gdbus"):
        reply = _run(
            [
                "gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                "--object-path", "/org/freedesktop/DBus",
                "--method", "org.freedesktop.DBus.NameHasOwner", DBUS_NAME,
            ]
        )  # fmt: skip
        running = reply == "(true,)"
        detail = DBUS_NAME if running else f"{DBUS_NAME} not owned"
        checks.append(Check(OK if running else FAIL, "Ghostty on D-Bus", detail))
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


def _version(text: str | None) -> tuple[int, ...]:
    match = re.match(r"(\d+)\.(\d+)", text or "")
    return tuple(int(p) for p in match.groups()) if match else ()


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
    inside = os.environ.get("TERM_PROGRAM") == "ghostty" or bool(
        os.environ.get("GHOSTTY_SURFACE_ID")
    )
    return Check(OK if inside else WARN, "inside Ghostty", "yes" if inside else "no")


def _claude() -> list[Check]:
    here = claude.executable()
    shell = os.environ.get("SHELL") or "bash"
    login = _run([shell, "-lc", "command -v claude"])
    detail = here
    if login and login != here:
        detail += f" (a login shell finds {login}; new tabs use {here})"
    return [Check(OK if shutil.which("claude") else FAIL, "claude", detail)]


def _accounts() -> list[Check]:
    live = sessions.live()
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


def _registry() -> list[Check]:
    records = registry.all_records()
    if not records:
        return [Check(WARN, "hook records", "none yet: is the plugin installed?")]
    latest = max(r.started_at for r in records)
    when = datetime.fromtimestamp(latest).strftime("%Y-%m-%d %H:%M")
    detail = f"{len(records)} under {registry.sessions_dir()}, last start {when}"
    return [Check(OK, "hook records", detail)]


def run(args: argparse.Namespace) -> int:
    platform = _macos() if sys.platform == "darwin" else _linux()
    checks = [
        *platform,
        _inside_ghostty(),
        *_claude(),
        *_accounts(),
        *_registry(),
    ]
    width = max(len(c.label) for c in checks)
    for c in checks:
        line = f"[{c.status:<4}] {c.label:<{width}}  {c.detail}"
        print(line if args.full else redact.text(line))
    return 1 if any(c.status == FAIL for c in checks) else 0
