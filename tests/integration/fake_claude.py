#!/usr/bin/env python3
"""Stands in for `claude` in integration tests.

Records how it was started, registers in `<config dir>/sessions/` the way Claude Code
does, then paints its terminal: title `✳ <name>` and a background color the test
picked, so screenshots can tell where it runs.

Its settings come from `fake.json` beside the path it was started by, not from the
environment: Ghostty on macOS does not pass the tests' environment to its terminals.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import uuid
from pathlib import Path


def option(name: str) -> str | None:
    args = sys.argv[1:]
    return args[args.index(name) + 1] if name in args[:-1] else None


def proc_start() -> str | None:
    try:
        stat = Path(f"/proc/{os.getpid()}/stat").read_text()
    except OSError:
        return None
    return stat.rsplit(")", 1)[1].split()[19]


def main() -> None:
    settings = json.loads((Path(sys.argv[0]).parent / "fake.json").read_text())
    out = Path(settings["out"])
    session_id = option("--resume") or str(uuid.uuid4())
    name = option("--name") or f"resumed-{session_id[:8]}"
    colors = json.loads((out / "colors.json").read_text())
    color = colors.get(name, colors.get("*", "#808080"))

    config_dir = Path(settings["home"]) / ".claude"
    sessions = config_dir / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f"{os.getpid()}.json").write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "sessionId": session_id,
                "cwd": os.getcwd(),
                "procStart": proc_start(),
                "kind": "interactive",
                "name": name,
            }
        )
    )
    started = out / "started"
    started.mkdir(exist_ok=True)
    (started / f"{name}.json").write_text(
        json.dumps(
            {
                "argv": sys.argv[1:],
                "cwd": os.getcwd(),
                "pid": os.getpid(),
                "session_id": session_id,
                "name": name,
                "color": color,
                "ghostty_surface_id": os.environ.get("GHOSTTY_SURFACE_ID"),
                "term_program": os.environ.get("TERM_PROGRAM"),
            }
        )
    )
    sys.stdout.write(f"\033]2;✳ {name}\a\033]11;{color}\a\033[2J\033[H{name}\n")
    sys.stdout.flush()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        signal.pause()


if __name__ == "__main__":
    main()
