"""Ghostty on Linux (GTK): `ghostty +new-tab` / `+new-window` and D-Bus.

What works on Ghostty 1.4 GTK, and the traps around it:
- `ghostty +new-tab -e CMD` / `+new-window -e CMD` run CMD. The equivalent D-Bus
  actions (`new-tab`, `new-window-command`) silently ignore the command.
- `+new-tab` targets the focused window, and a new window does not reliably get focus.
- A tab only spawns its process once it has been shown.
- The D-Bus `split-*` actions of a window take no command: they open `command` of the
  config, which `reload-config` re-reads.

So filling a new window takes a bootstrap script run as the window's first tab: it
focuses its own surface once, then opens each sibling tab and lets it keep focus long
enough to start. And a pane running a command takes a config file Ghostty includes
(`config-file = ?<state dir>/ghostty-pane.conf`, added once by `cc-ghostty setup`):
for the split's instant it sets `command` to a one-shot script.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from cc_ghostty import dbus, layout, procs, registry, runs, sessions
from cc_ghostty.ghostty import Beside, SplitDirection, Target, Unsupported
from cc_ghostty.sessions import Session

DBUS_NAME = "com.mitchellh.ghostty"
DBUS_PATH = "/com/mitchellh/ghostty"
TAB_START_DELAY = 0.7
PANE_START_TIMEOUT = 10.0
ATSPI_SCRIPT = Path(__file__).with_name("atspi.py")
# What the included config holds between splits: splits reload the config, and
# Ghostty would otherwise toast each reload.
PANE_CONFIG_IDLE = "app-notifications = no-config-reload\n"
SYSTEM_PYTHON = "/usr/bin/python3"


def pane_config() -> Path:
    return registry.state_dir() / "ghostty-pane.conf"


def include_line() -> str:
    return f"config-file = ?{pane_config()}"


def ghostty_config_files() -> list[Path]:
    """Ghostty's own config files, the first existing one first (1.3+ reads
    `config.ghostty` before `config`)."""
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return [base / "ghostty" / "config.ghostty", base / "ghostty" / "config"]


def pane_config_included() -> bool:
    for path in ghostty_config_files():
        try:
            if include_line() in path.read_text().splitlines():
                return True
        except OSError:
            continue
    return False


def include_pane_config() -> Path:
    """Add the include line to Ghostty's config (once); returns the file changed."""
    existing = [p for p in ghostty_config_files() if p.exists()]
    path = existing[0] if existing else ghostty_config_files()[-1]
    path.parent.mkdir(parents=True, exist_ok=True)
    pane_config().parent.mkdir(parents=True, exist_ok=True)
    pane_config().write_text(PANE_CONFIG_IDLE)
    if not pane_config_included():
        text = path.read_text() if path.exists() else ""
        separator = "" if not text or text.endswith("\n") else "\n"
        comment = (
            "# cc-ghostty: lets it open panes running a command (cc-ghostty split)"
        )
        path.write_text(f"{text}{separator}{comment}\n{include_line()}\n")
    return path


def _gdbus_activate(object_path: str, action: str, parameter: str = "[]") -> None:
    subprocess.run(
        [
            "gdbus", "call", "--session", "--dest", DBUS_NAME,
            "--object-path", object_path, "--method", "org.gtk.Actions.Activate",
            action, parameter, "{}",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )  # fmt: skip


_ghostty: tuple[int, str | None] | None = None


def ghostty_pid() -> int | None:
    """The pid of the Ghostty owning its D-Bus name, asked once, then kept while
    that process lives."""
    global _ghostty
    if _ghostty is not None and procs.is_alive(*_ghostty):
        return _ghostty[0]
    pid = _owner_pid()
    _ghostty = (pid, procs.proc_start(pid)) if pid is not None else None
    return pid


def _owner_pid() -> int | None:
    try:
        return dbus.call_uint(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetConnectionUnixProcessID", DBUS_NAME,
        )  # fmt: skip
    except dbus.Error:
        pass
    done = subprocess.run(
        [
            "gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
            "--object-path", "/org/freedesktop/DBus",
            "--method", "org.freedesktop.DBus.GetConnectionUnixProcessID", DBUS_NAME,
        ],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    match = re.search(r"\d+", done.stdout.split()[-1]) if done.stdout else None
    return int(match.group()) if done.returncode == 0 and match else None


def window_paths() -> list[str]:
    """Ghostty's window objects, in creation order."""
    done = subprocess.run(
        [
            "gdbus", "introspect", "--session", "--dest", DBUS_NAME,
            "--object-path", f"{DBUS_PATH}/window",
        ],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    numbers = sorted(int(n) for n in re.findall(r"node (\d+)", done.stdout))
    return [f"{DBUS_PATH}/window/{n}" for n in numbers]


def accessible_windows() -> list[dict[str, object]] | None:
    """Ghostty's windows from the accessibility tree, with their tabs, or None where
    it cannot be read (no PyGObject for the system Python, no AT-SPI bus)."""
    return _probe.windows(with_tabs=True)


class _WindowsProbe:
    """The accessibility tree's windows, asked of one long-running system Python."""

    TIMEOUT = 5.0
    TABS_TIMEOUT = 15.0

    def __init__(self) -> None:
        self._process: subprocess.Popen[str] | None = None
        self._pid: int | None = None

    def _start(self, pid: int) -> subprocess.Popen[str] | None:
        if not Path(SYSTEM_PYTHON).exists():
            return None
        try:
            return subprocess.Popen(
                [SYSTEM_PYTHON, str(ATSPI_SCRIPT), "--serve", str(pid)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
        except OSError:
            return None

    def stop(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.wait()
        self._process = None

    def windows(self, with_tabs: bool = False) -> list[dict[str, object]] | None:
        pid = ghostty_pid()
        if pid is None:
            self.stop()
            return None
        if (
            self._process is None
            or self._process.poll() is not None
            or pid != self._pid
        ):
            self.stop()
            self._process, self._pid = self._start(pid), pid
        process = self._process
        if process is None or process.stdin is None or process.stdout is None:
            return None
        timeout = self.TABS_TIMEOUT if with_tabs else self.TIMEOUT
        try:
            process.stdin.write("tabs\n" if with_tabs else "\n")
            process.stdin.flush()
            ready, _, _ = select.select([process.stdout], [], [], timeout)
            found = json.loads(process.stdout.readline()) if ready else None
        except (OSError, ValueError):
            found = None
        if not isinstance(found, list):
            self.stop()
            return None
        return found


_probe = _WindowsProbe()


def active_window_path() -> str:
    paths = window_paths()
    if len(paths) == 1:
        return paths[0]
    windows = accessible_windows()
    if windows is None or len(windows) != len(paths):
        raise Unsupported(
            "cannot tell which Ghostty window is active: install PyGObject for the "
            "system Python (python3-gi, gir1.2-atspi-2.0)"
        )
    for path, window in zip(paths, windows):
        if window.get("active"):
            return path
    raise Unsupported("no Ghostty window is active")


@contextmanager
def _pane_lock() -> Iterator[None]:
    lock = registry.state_dir() / "ghostty-pane.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


CALLER_FOCUS_DELAY = 0.3


def _caller_surface() -> str | None:
    if surface := os.environ.get("GHOSTTY_SURFACE_ID"):
        return surface
    claude_pid = procs.find_claude_pid()
    return procs.environ_var(claude_pid, "GHOSTTY_SURFACE_ID") if claude_pid else None


def _caller_tab_title(surface: str) -> str | None:
    caller = next((s for s in sessions.live() if s.ghostty_surface_id == surface), None)
    return layout.tab_title(caller) if caller else None


def _known_tab_surface(title: str) -> str | None:
    """The surface of the tab titled `title` when it is one cc-ghostty can tell by
    title (a named Claude session, a command tab): neither D-Bus nor the
    accessibility tree gives a tab's surface."""
    key = layout.title_key(title)
    if title.lstrip().startswith(runs.TITLE_PREFIX.strip()):
        found = {
            r.ghostty_surface_id
            for r in runs.live("command")
            if r.name == key and r.ghostty_surface_id
        }
    else:
        found = {
            s.ghostty_surface_id
            for s in sessions.live()
            if s.name == key and s.ghostty_surface_id
        }
    return found.pop() if len(found) == 1 else None


def _focused_known_surface() -> str | None:
    """The surface of the active window's focused tab (the window takes its title),
    when cc-ghostty can tell it."""
    active = [w for w in accessible_windows() or [] if w.get("active")]
    if len(active) != 1:
        return None
    return _known_tab_surface(str(active[0].get("title") or ""))


def _shell_argv(command: str) -> list[str]:
    return [os.environ.get("SHELL") or "bash", "-lc", command]


def present_surface_command() -> str:
    return (
        f"gdbus call --session --dest {DBUS_NAME} --object-path {DBUS_PATH} "
        "--method org.gtk.Actions.Activate present-surface "
        '"[<uint64 $(printf %u "$GHOSTTY_SURFACE_ID")>]" "{}" >/dev/null'
    )


def bootstrap_script(commands: Sequence[str], done: Path | None = None) -> str:
    """The first tab of a new window: opens its sibling tabs, then runs its own
    command; touches `done` once the siblings are open."""
    first, *others = commands
    lines = [
        "#!/usr/bin/env bash",
        'rm -f -- "$0"',
        present_surface_command(),
        "sleep 0.5",
    ]
    for command in others:
        tab_argv = " ".join(shlex.quote(a) for a in _shell_argv(command))
        lines += [f"ghostty +new-tab -e {tab_argv}", f"sleep {TAB_START_DELAY}"]
    if done is not None:
        lines.append(f": > {shlex.quote(str(done))}")
    lines += [present_surface_command(), f"exec {shlex.join(_shell_argv(first))}", ""]
    return "\n".join(lines)


class LinuxBackend:
    name = "Ghostty (GTK, D-Bus)"

    def available(self) -> bool:
        return shutil.which("ghostty") is not None and shutil.which("gdbus") is not None

    def _new_tab(self, command: str) -> None:
        subprocess.run(["ghostty", "+new-tab", "-e", *_shell_argv(command)], check=True)

    def open_tabs(self, commands: Sequence[str], target: Target) -> None:
        if target == "current-window":
            for command in commands:
                self._new_tab(command)
                time.sleep(TAB_START_DELAY)
            return
        plans = registry.state_dir() / "plans"
        plans.mkdir(parents=True, exist_ok=True)
        stem = plans / f"restore-{time.time_ns()}"
        script, done = stem.with_suffix(".sh"), stem.with_suffix(".done")
        script.write_text(bootstrap_script(commands, done))
        script.chmod(0o700)
        subprocess.run(
            ["ghostty", "+new-window", "-e", "bash", str(script)], check=True
        )
        # `+new-tab` follows the focus: let this window fill up before another opens.
        deadline = time.monotonic() + 5 + TAB_START_DELAY * len(commands)
        while not done.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        done.unlink(missing_ok=True)

    def split(
        self, command: str, direction: SplitDirection, beside: Beside | None = None
    ) -> None:
        if not pane_config_included():
            raise Unsupported(
                "Ghostty on Linux opens panes running a command through a config file "
                "it includes: run `cc-ghostty setup` once, then restart Ghostty"
            )
        with _pane_lock():
            surface = beside.surface_id if beside else _caller_surface()
            previous = _focused_known_surface() if surface else None
            if surface:
                self.present_surface(surface)
                time.sleep(0.3)
            window = active_window_path()
            script = registry.state_dir() / f"pane-{time.time_ns()}.sh"
            script.write_text(f'rm -f -- "$0"\n{command}\n')
            script.chmod(0o700)
            shell = shlex.join([os.environ.get("SHELL") or "bash", "-l", str(script)])
            pane_config().write_text(f"{PANE_CONFIG_IDLE}command = {shell}\n")
            try:
                _gdbus_activate(DBUS_PATH, "reload-config")
                # A split goes to the window's focused tab: bring this session's back,
                # in case the user switched tabs since, right before splitting.
                if surface:
                    self.present_surface(surface)
                _gdbus_activate(window, f"split-{direction}")
                deadline = time.monotonic() + PANE_START_TIMEOUT
                while script.exists() and time.monotonic() < deadline:
                    time.sleep(0.1)
                if previous and previous != surface:
                    self.present_surface(previous)
            finally:
                pane_config().write_text(PANE_CONFIG_IDLE)
                _gdbus_activate(DBUS_PATH, "reload-config")
                script.unlink(missing_ok=True)

    def equalize_splits(self, beside: Beside) -> bool:
        # Ghostty's D-Bus window actions have no `equalize_splits`.
        return False

    def release(self) -> None:
        """Stop the helper process kept to read the accessibility tree."""
        _probe.stop()

    def layout(self) -> list[list[str]]:
        layout = []
        for window in accessible_windows() or []:
            tabs = window.get("tabs")
            titles = [str(t) for t in tabs] if isinstance(tabs, list) else []
            # A window with one tab may show no tab bar: its title is the tab's.
            layout.append(titles or [str(window.get("title") or "")])
        return layout

    def focused_title(self) -> str | None:
        windows = _probe.windows()
        active = [w for w in windows or [] if w.get("active")]
        if len(active) != 1:
            return None
        return str(active[0].get("title") or "") or None

    def caller_window_tabs(self) -> int | None:
        surface = _caller_surface()
        if surface is None:
            return None
        windows = self.layout()
        if len(windows) == 1:
            return len(windows[0])
        title = _caller_tab_title(surface)
        if not title:
            return None
        key = layout.title_key(title)
        holding = [w for w in windows for t in w if layout.title_key(t) == key]
        return len(holding[0]) if len(holding) == 1 else None

    def present_surface(self, surface_id: str) -> None:
        _gdbus_activate(
            DBUS_PATH, "present-surface", f"[<uint64 {int(surface_id, 16)}>]"
        )

    def focus_caller(self) -> bool:
        surface = _caller_surface()
        if surface:
            self.present_surface(surface)
            # Presenting is asynchronous: a `+new-tab` right after it would go to the
            # window focused before.
            time.sleep(CALLER_FOCUS_DELAY)
        return bool(surface)

    def focus(self, session: Session) -> bool:
        if not session.ghostty_surface_id:
            return False
        self.present_surface(session.ghostty_surface_id)
        return True

    def close(self, session: Session) -> bool:
        tab = procs.tab_processes(session.pid)
        if not tab:
            return False
        # The tab's processes go first, so none of them runs on (e.g. into a new
        # shell) once Claude has exited.
        for pid in reversed(tab):
            os.kill(pid, signal.SIGKILL)
        os.kill(session.pid, signal.SIGTERM)
        return True
