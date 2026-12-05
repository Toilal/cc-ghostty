"""Records a take of the demo, played by script in a GNOME Shell of its own.

The take: one prompt opens a tab per project, each with its dev server in a pane on
the right; a task on api, asked from the main session, is handed over to api's tab;
Ctrl+→ walks to web and design, each given a task, then back; Ctrl+↓ follows the
sessions at work; design's question is answered with Ctrl+↑; the sessions finish one
after the other.

The shell runs headless on a private session bus, with a virtual monitor, a HOME and
a runtime directory of its own: the take never touches the desktop, nor the user's
settings, and every process it started is gone once it ends. Mutter's RemoteDesktop
API types into it, its ScreenCast API streams the monitor to PipeWire, which
GStreamer encodes; ffmpeg then crops the take to Ghostty's window, the only one on
it.

Claude runs on the account of a claude-switch profile of its own (`--profile`), with
a HOME of its own (`/dev/shm/cc-ghostty-demo`): its sessions, cc-ghostty's records
and the workspace (`~/cc-ghostty`) stay apart from the user's, whose sessions would
show on the band and take the names the demo's should get. Nothing but the demo
shows: no notification, no update, no tip, none of Claude Code's built-in extras.

Run with the system Python (it needs PyGObject): `python3 record.py out/take.mp4`.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

DEMO = Path(__file__).resolve().parent.parent


def plugin_checkout() -> Path:
    """The cc-ghostty checkout the demo runs: `CC_GHOSTTY_PLUGIN`, else the main
    worktree of this repository, where `develop` is checked out."""
    if path := os.environ.get("CC_GHOSTTY_PLUGIN"):
        return Path(path).resolve()
    common = subprocess.run(
        ["git", "-C", str(DEMO), "rev-parse", "--path-format=absolute",
         "--git-common-dir"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    return Path(common).parent


REPO = plugin_checkout()
if not (REPO / ".claude-plugin" / "plugin.json").exists():
    sys.exit(f"record.py: no cc-ghostty plugin in {REPO}: set CC_GHOSTTY_PLUGIN")
# Out of the user's home: Claude shows the paths it works in, which then tell nothing
# of the user. Out of the temporary directories too, whose repositories cc-ghostty
# takes for scratchpads and never hands over.
HOME = Path("/dev/shm/cc-ghostty-demo")
# The profile, seen from the demo's HOME: Claude shows cc-ghostty's path, under it.
CONFIG_LINK = HOME / ".claude"
WORKSPACE = HOME / "cc-ghostty"
PROJECTS = ("api", "web", "design")
TABS = (WORKSPACE.name, *PROJECTS)
PROFILES = Path.home() / ".claude-switch" / "accounts"
PANE_CONFIG = HOME / ".local" / "state" / "cc-ghostty" / "ghostty-pane.conf"
# The user's sockets (Wayland, PipeWire, the accessibility bus) live in theirs: a
# service of the demo's bus opening its own there would take the place of the
# desktop's.
RUNTIME = HOME / ".run"
USER_RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
# How Claude Code knows cc-ghostty linked into a profile's skills, its options' key.
PLUGIN_ID = "ghostty@skills-dir"

MAIN = WORKSPACE.name
OPEN_PROMPT = (
    "Open each project in its own tab, with its dev server in a pane on the right."
)
HANDOVER_PROMPT = (
    "In api, add GET /orders, paginated with limit and offset, with tests."
)
# The question comes from a session given its task here (one that got it handed over
# asks the session that handed it over instead, through report_back), the last one:
# it comes 20-30 s after its task, once the sessions at work have been followed.
ASKING = "design"
TASKS = {
    "web": "Make the checkout responsive: the cart goes under the menu on a phone.",
    "design": "Add a matcha accent color token, a btn-accent variant using it and "
    "a preview of every button variant, then ask me which matcha shade I prefer.",
}

# GNOME Shell lists its windows (the id the ScreenCast of one window takes) to its
# portals only, known by their bus name: on the private bus, the recorder takes one
# (the GTK portal itself cannot start there, with no X display).
INTROSPECT_ALLOWED_NAME = "org.freedesktop.impl.portal.desktop.gtk"

# Set in the demo HOME's dconf: windows centered, no animation to film, no
# notification over the window.
GNOME_SETTINGS = (
    ("org.gnome.mutter", "center-new-windows", "true"),
    ("org.gnome.desktop.interface", "enable-animations", "false"),
    ("org.gnome.desktop.notifications", "show-banners", "false"),
)
# Claude Code's built-in plugins that would show what the demo is not about (the
# example in an empty prompt, extras, a reply before working, a progress bar).
BUILTIN_PLUGINS_OFF = (
    "cc-plugin-example-prompts",
    "cc-plugin-promos",
    "cc-plugin-responsive-mode",
    "cc-plugin-terminal-progress",
    "cc-plugin-easel",
    "cc-plugin-plugin-authoring",
    "cc-plugin-keep-awake",
)
# Wide enough for a session and its dev server side by side, the band on the
# session's lines.
GHOSTTY_CONFIG = """\
window-save-state = never
window-width = 100
window-height = 30
cursor-style-blink = false
confirm-close-surface = false
resize-overlay = never
"""
# GNOME Shell's top bar, left out of the crop.
TOP_BAR = 40
CC_GHOSTTY = [sys.executable, str(REPO / "bin" / "cc-ghostty")]

PRIVATE_BUS_ENV = "CC_GHOSTTY_DEMO_BUS"
WAYLAND_DISPLAY = "cc-ghostty-demo"

KEY_RETURN = 0xFF0D
KEY_ESCAPE = 0xFF1B
KEY_CONTROL = 0xFFE3
ARROWS = {"left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54}

# The desktop's session leaks into the shell otherwise: Ubuntu's mode, its dock and
# desktop icons, and the user's settings (dconf), which a take must not change.
SHELL_ENV_DROP = (
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "GNOME_SHELL_SESSION_MODE",
    "DESKTOP_SESSION",
    "XDG_SESSION_DESKTOP",
    "SESSION_MANAGER",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
    "XDG_CACHE_HOME",
)


profile = PROFILES / "cc-ghostty-demo"


def demo_env() -> dict[str, str]:
    """The desktop's session left out, and the Claude session running this script:
    the demo's would start as its child otherwise. claude-switch's wrapper left out
    too: it would pick the account from the directory."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in SHELL_ENV_DROP and not k.startswith(("CLAUDE", "CC_GHOSTTY_"))
    }
    path = env.get("PATH", "").split(os.pathsep)
    env.update(
        HOME=str(HOME),
        PATH=os.pathsep.join(d for d in path if ".claude-switch" not in d),
        CLAUDE_CONFIG_DIR=str(CONFIG_LINK),
        DISABLE_AUTOUPDATER="1",
        CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY="1",
        XDG_CURRENT_DESKTOP="GNOME",
        WAYLAND_DISPLAY=WAYLAND_DISPLAY,
        GDK_BACKEND="wayland",
        XDG_RUNTIME_DIR=str(RUNTIME),
        PIPEWIRE_RUNTIME_DIR=USER_RUNTIME,
    )
    return env


def bus_env() -> dict[str, str]:
    """The private bus's. Every service it starts on demand (dconf, the
    accessibility bus, gvfs, portals…) inherits it: with the user's, they would
    write the user's settings, take the desktop's sockets, and outlive the take,
    `stop_strays` knowing them by the demo's HOME only."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in SHELL_ENV_DROP and k != "DBUS_SESSION_BUS_ADDRESS"
    }
    env.update(
        HOME=str(HOME),
        XDG_RUNTIME_DIR=str(RUNTIME),
        WAYLAND_DISPLAY=WAYLAND_DISPLAY,
        PIPEWIRE_RUNTIME_DIR=USER_RUNTIME,
    )
    return env


def on_private_bus() -> None:
    """This script run again inside `dbus-run-session`, the bus started with
    `bus_env`, the script itself with its own environment back."""
    bus = bus_env()
    back = [f"{k}={v}" for k, v in os.environ.items() if bus.get(k) != v]
    added = [f"--unset={k}" for k in bus if k not in os.environ]
    make_runtime()
    os.execvpe(
        "dbus-run-session",
        [
            "dbus-run-session",
            "--",
            "env",
            *added,
            *(b for b in back if not b.startswith("DBUS_SESSION_BUS_ADDRESS=")),
            f"{PRIVATE_BUS_ENV}=1",
            sys.executable,
            *sys.argv,
        ],
        bus,
    )


def make_runtime() -> None:
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)


def claude_binary() -> str:
    found = shutil.which("claude", path=demo_env()["PATH"])
    if found is None:
        sys.exit("record.py: no claude on PATH")
    return found


def claude_acc() -> str:
    found = shutil.which("claude-acc") or str(
        Path.home() / ".claude-switch" / "bin" / "claude-acc"
    )
    if not Path(found).exists():
        sys.exit("record.py: needs claude-switch (claude-acc), for the demo's account")
    return found


def profile_status(acc: str, name: str) -> str | None:
    """`ok` when the profile is signed in as the identity it was pinned to."""
    # It exits 1 when any account is unhealthy, the others still listed.
    done = subprocess.run([acc, "doctor", "--json"], capture_output=True, text=True)
    accounts = json.loads(done.stdout).get("accounts", [])
    entry = next((a for a in accounts if a.get("name") == name), None)
    return str(entry.get("status")) if entry else None


def refresh_token(config_dir: Path) -> None:
    """The profile's access token renewed: claude-acc reads an expired one as the API
    out of reach, Claude Code renews it from its refresh token on its next request."""
    outside_claude = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    subprocess.run(
        [claude_binary(), "-p", "Reply with the word ok."],
        env={**outside_claude, "CLAUDE_CONFIG_DIR": str(config_dir)},
        cwd="/",
        capture_output=True,
        timeout=120,
    )


def ensure_profile(name: str) -> Path:
    """The claude-switch profile the demo runs on, added or signed in again first if
    need be: in this terminal when there is one, else the command to run is shown."""
    acc = claude_acc()
    status = profile_status(acc, name)
    if status == "offline":
        refresh_token(PROFILES / name)
        status = profile_status(acc, name)
    if status == "ok":
        return PROFILES / name
    command = [acc, "add" if status is None else "login", name]
    shown = " ".join(["claude-acc", *command[1:]])
    if not sys.stdin.isatty():
        sys.exit(f"record.py: profile {name} is {status or 'missing'}: run `{shown}`")
    print(f"Profile {name} is {status or 'missing'}: {shown}")
    outside_claude = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    subprocess.run(command, env=outside_claude, check=True)
    if profile_status(acc, name) != "ok":
        sys.exit(f"record.py: profile {name} is still not signed in")
    return PROFILES / name


def strays() -> list[int]:
    """The processes of a take still running (its shell, Ghostty, Claude, the dev
    servers, the services its bus started): those whose HOME is the demo's, or on
    this take's bus, but this script, the `dbus-run-session` running it and the
    bus itself."""
    marks = [f"HOME={HOME}".encode()]
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if os.environ.get(PRIVATE_BUS_ENV) and address:
        marks.append(f"DBUS_SESSION_BUS_ADDRESS={address}".encode())
    found = []
    for environ in Path("/proc").glob("[0-9]*/environ"):
        pid = int(environ.parent.name)
        if pid in (os.getpid(), os.getppid()) or parent(pid) == os.getppid():
            continue
        try:
            variables = environ.read_bytes().split(b"\0")
        except OSError:
            continue
        if any(mark in variables for mark in marks):
            found.append(pid)
    return found


def parent(pid: int) -> int | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    return int(stat.rsplit(")", 1)[1].split()[1])


def stop_strays() -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in strays():
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, sig)
        if not strays():
            return
        time.sleep(2)


def prepare() -> None:
    """A HOME made anew (workspace, cc-ghostty's records, Ghostty's and GNOME's
    settings), and the profile set to start in the workspace with no question and
    cc-ghostty's options at their defaults: onboarding done, the workspace trusted,
    cc-ghostty loaded from this repository."""
    shutil.rmtree(HOME, ignore_errors=True)
    make_runtime()
    CONFIG_LINK.symlink_to(profile)
    ghostty_config = HOME / ".config" / "ghostty" / "config"
    ghostty_config.parent.mkdir(parents=True, exist_ok=True)
    ghostty_config.write_text(f"{GHOSTTY_CONFIG}config-file = ?{PANE_CONFIG}\n")
    for schema, key, value in GNOME_SETTINGS:
        subprocess.run(
            ["gsettings", "set", schema, key, value], env=demo_env(), check=True
        )
    subprocess.run(
        ["bash", str(DEMO / "setup.sh"), str(WORKSPACE)],
        env=demo_env(),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    for folder in (WORKSPACE, *(WORKSPACE / p for p in PROJECTS)):
        local = folder / ".claude" / "settings.local.json"
        rules = json.loads(local.read_text())
        rules["permissions"]["allow"] += ["Edit", "Write", "Bash"]
        local.write_text(json.dumps(rules, indent=2))
    plugin = profile / "skills" / "cc-ghostty"
    if not plugin.exists():
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.symlink_to(REPO)
    elif plugin.resolve() != REPO:
        sys.exit(f"record.py: {plugin} is not {REPO}")
    settings_file = profile / "settings.json"
    settings = json.loads(settings_file.read_text()) if settings_file.exists() else {}
    settings.get("pluginConfigs", {}).pop(PLUGIN_ID, None)
    settings["spinnerTipsEnabled"] = False
    settings["promptSuggestionEnabled"] = False
    plugins = settings.setdefault("enabledPlugins", {})
    plugins.update({f"{name}@builtin": False for name in BUILTIN_PLUGINS_OFF})
    settings_file.write_text(json.dumps(settings, indent=2))
    state_file = profile / ".claude.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    state["hasCompletedOnboarding"] = True
    state.setdefault("theme", "dark")
    projects = state.setdefault("projects", {})
    for folder in (WORKSPACE, *(WORKSPACE / p for p in PROJECTS)):
        projects.setdefault(str(folder), {})["hasTrustDialogAccepted"] = True
    state_file.write_text(json.dumps(state, indent=2))


class Bus:
    def __init__(self) -> None:
        self.connection = Gio.bus_get_sync(Gio.BusType.SESSION)

    def call(
        self, name: str, path: str, interface: str, method: str, args=None, reply=None
    ):  # type: ignore[no-untyped-def]
        result = self.connection.call_sync(
            name,
            path,
            interface,
            method,
            args,
            GLib.VariantType(reply) if reply else None,
            Gio.DBusCallFlags.NONE,
            -1,
        )
        return result.unpack() if result is not None else None

    def owned(self, name: str) -> bool:
        return bool(
            self.call(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (name,)),
                "(b)",
            )[0]
        )


def wait_until(predicate, timeout: float, what: str, step: float = 0.2):  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while True:
        found = predicate()
        if found:
            return found
        if time.monotonic() > deadline:
            raise TimeoutError(f"timed out waiting for {what}")
        time.sleep(step)


class Desktop:
    """The headless shell, the keyboard into it and the recording of a window."""

    RD = "org.gnome.Mutter.RemoteDesktop"
    SC = "org.gnome.Mutter.ScreenCast"

    def __init__(self, size: tuple[int, int], log: Path) -> None:
        self.bus = Bus()
        self.bus.call(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "RequestName",
            GLib.Variant("(su)", (INTROSPECT_ALLOWED_NAME, 4)),
            "(u)",
        )
        self.shell = subprocess.Popen(
            [
                "gnome-shell",
                "--headless",
                "--mode=user",
                "--virtual-monitor",
                f"{size[0]}x{size[1]}",
                "--wayland-display",
                WAYLAND_DISPLAY,
            ],
            env=demo_env(),
            stdout=log.open("w"),
            stderr=subprocess.STDOUT,
        )
        wait_until(lambda: self.bus.owned(self.SC), 30, "GNOME Shell")
        (self.rd_session,) = self.bus.call(
            self.RD,
            "/org/gnome/Mutter/RemoteDesktop",
            self.RD,
            "CreateSession",
            None,
            "(o)",
        )
        self.bus.call(self.RD, self.rd_session, f"{self.RD}.Session", "Start", None)
        self.sc_session: str | None = None
        self.recorder: subprocess.Popen[bytes] | None = None

    def windows(self) -> dict[int, dict[str, object]]:
        (found,) = self.bus.call(
            "org.gnome.Shell",
            "/org/gnome/Shell/Introspect",
            "org.gnome.Shell.Introspect",
            "GetWindows",
            None,
            "(a{ta{sv}})",
        )
        return dict(found)

    def window_of(self, wm_class: str) -> int | None:
        return next(
            (
                i
                for i, w in self.windows().items()
                if wm_class in str(w.get("wm-class"))
            ),
            None,
        )

    def connector(self) -> str:
        """The virtual monitor's connector."""
        state = self.bus.call(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
        )
        return str(state[1][0][0][0])

    def record(self, output: Path, framerate: int) -> None:
        """Streams the monitor into `output`, until `stop`: a window's stream changes
        format as Ghostty opens tabs, which stops the encoding (not-negotiated)."""
        (self.sc_session,) = self.bus.call(
            self.SC,
            "/org/gnome/Mutter/ScreenCast",
            self.SC,
            "CreateSession",
            GLib.Variant("(a{sv})", ({},)),
            "(o)",
        )
        (stream,) = self.bus.call(
            self.SC,
            self.sc_session,
            f"{self.SC}.Session",
            "RecordMonitor",
            GLib.Variant(
                "(sa{sv})",
                (self.connector(), {"cursor-mode": GLib.Variant("u", 0)}),
            ),
            "(o)",
        )
        nodes: list[int] = []
        self.bus.connection.signal_subscribe(
            self.SC,
            f"{self.SC}.Stream",
            "PipeWireStreamAdded",
            stream,
            None,
            Gio.DBusSignalFlags.NONE,
            lambda *a: nodes.append(a[5].unpack()[0]),
        )
        self.bus.call(self.SC, self.sc_session, f"{self.SC}.Session", "Start", None)
        context = GLib.MainContext.default()

        def added() -> bool:
            while context.pending():
                context.iteration(False)
            return bool(nodes)

        wait_until(added, 10, "the screen cast stream", 0.05)
        self.recorder = subprocess.Popen(
            [
                "gst-launch-1.0",
                "-e",
                "-q",
                "pipewiresrc",
                f"path={nodes[0]}",
                "do-timestamp=true",
                "keepalive-time=100",
                "!",
                "videoconvert",
                "!",
                "videorate",
                "!",
                f"video/x-raw,framerate={framerate}/1",
                "!",
                "queue",
                "!",
                # Frame by frame, fast enough to keep up with the take whatever its
                # length (vp8 falls behind, and a take stopped then loses its end);
                # the crop to the window encodes it again.
                "jpegenc",
                "quality=95",
                "!",
                "matroskamux",
                "!",
                "filesink",
                f"location={output}",
            ],
            env={**os.environ, "GST_DEBUG": "2"},
            stderr=output.with_suffix(".gst.log").open("w"),
        )
        time.sleep(2)
        if self.recorder.poll() is not None:
            sys.exit(
                f"record.py: GStreamer stopped, see {output.with_suffix('.gst.log')}"
            )

    def stop(self) -> None:
        if self.recorder is not None:
            # An end of stream first, for a webm that seeks; a stream that stalls
            # never gets there, and the webm still plays.
            self.recorder.send_signal(signal.SIGINT)
            try:
                self.recorder.wait(60)
            except subprocess.TimeoutExpired:
                self.recorder.kill()
                self.recorder.wait()
        if self.sc_session is not None:
            self.bus.call(self.SC, self.sc_session, f"{self.SC}.Session", "Stop", None)
        self.bus.call(self.RD, self.rd_session, f"{self.RD}.Session", "Stop", None)
        self.shell.terminate()
        self.shell.wait(10)

    def key(self, keysym: int) -> None:
        for pressed in (True, False):
            self.bus.call(
                self.RD,
                self.rd_session,
                f"{self.RD}.Session",
                "NotifyKeyboardKeysym",
                GLib.Variant("(ub)", (keysym, pressed)),
            )

    def chord(self, *keysyms: int) -> None:
        for keysym, pressed in [(k, True) for k in keysyms] + [
            (k, False) for k in reversed(keysyms)
        ]:
            self.bus.call(
                self.RD,
                self.rd_session,
                f"{self.RD}.Session",
                "NotifyKeyboardKeysym",
                GLib.Variant("(ub)", (keysym, pressed)),
            )
            time.sleep(0.03)

    def type(self, text: str, per_second: float = 25) -> None:
        for char in text:
            self.key(KEY_RETURN if char == "\n" else ord(char))
            time.sleep(1 / per_second)


def sessions() -> list[dict[str, object]]:
    done = subprocess.run(
        [*CC_GHOSTTY, "ps", "--json"],
        env=demo_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return list(json.loads(done.stdout))


def session_in(cwd: Path, since: float) -> dict[str, object] | None:
    return next(
        (s for s in sessions() if s["cwd"] == str(cwd) and s["started_at"] >= since),
        None,
    )


def states() -> dict[str, str]:
    """The state of each Claude session (working, waiting, done), by name."""
    return {
        str(s["name"]): str(s["state"])
        for s in sessions()
        if s.get("kind") == "claude" and s.get("name")
    }


class Take:
    """The take as it is played: keys typed and what they bring about (the window's
    title, which names the tab shown, and the sessions' states), each timed from the
    start of the recording into `marks`, which the montage (`plan.py`) is made of."""

    def __init__(self, desktop: Desktop, window: int) -> None:
        self.desktop = desktop
        self.window = window
        self.start = time.monotonic()
        self.marks: list[dict[str, object]] = []
        self.title = ""
        self.states: dict[str, str] = {}
        self.polled = 0.0

    def mark(self, what: str, **details: object) -> None:
        at = round(time.monotonic() - self.start, 3)
        self.marks.append({"at": at, "what": what, **details})
        print(f"{at:8.2f} {what} {details or ''}", flush=True)

    def observe(self) -> None:
        title = str(self.desktop.windows().get(self.window, {}).get("title", ""))
        if title != self.title:
            self.title = title
            self.mark("title", title=title)
        if time.monotonic() - self.polled > 0.5:
            self.polled = time.monotonic()
            for name, state in states().items():
                if self.states.get(name) != state:
                    self.states[name] = state
                    self.mark("state", session=name, state=state)

    def until(self, done, timeout: float, what: str, why=None) -> None:  # type: ignore[no-untyped-def]
        """Watches until `done()`, at most `timeout` seconds; `why()` tells, on a
        timeout, what kept it waiting."""
        deadline = time.monotonic() + timeout
        while True:
            self.observe()
            if done():
                return
            if time.monotonic() > deadline:
                raise TimeoutError(
                    f"timed out waiting for {what}" + (f" ({why()})" if why else "")
                )
            time.sleep(0.1)

    def hold(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.observe()
            time.sleep(0.1)

    def shown(self) -> str | None:
        """The session whose tab is shown: the window's title is its name."""
        names = sorted(self.states, key=len, reverse=True)
        return next((n for n in names if n in self.title), None)

    def state(self, name: str) -> str | None:
        return self.states.get(name)

    def send(self, text: str) -> None:
        self.mark("typing", text=text)
        self.desktop.type(text)
        self.hold(0.8)
        self.mark("sent")
        self.desktop.key(KEY_RETURN)

    def press(self, arrow: str) -> None:
        self.mark("key", key=f"Ctrl {arrow}")
        self.desktop.chord(KEY_CONTROL, ARROWS[arrow])

    def asking(self) -> bool:
        return self.state(ASKING) == "waiting"

    def walk_to(self, name: str) -> None:
        """To `name`'s tab with Ctrl+← or →, the way that does not stop on a question:
        the band's keys work in an empty prompt box, not in a question's dialog."""
        while self.shown() != name:
            here = TABS.index(str(self.shown()))
            right = [TABS[(here + i) % len(TABS)] for i in range(1, len(TABS))]
            path = right[: right.index(name)]
            arrow = "left" if self.asking() and ASKING in path else "right"
            before = self.shown()
            self.press(arrow)
            self.until(lambda b=before: self.shown() != b, 10, "the next tab")
            self.hold(1)


def play(desktop: Desktop, output: Path, framerate: int, takes: list[Take]) -> None:
    """The take, scene by scene (`scene` marks), put in `takes` as soon as it starts:
    a take that fails keeps its marks."""
    desktop.key(KEY_ESCAPE)
    started = time.time()
    # As on a desktop: one Ghostty instance, owning its D-Bus name (cc-ghostty opens
    # tabs and brings them to the front through it), which opens the window. Started
    # with `-e`, Ghostty would own no name.
    subprocess.Popen(
        ["ghostty", "--gtk-single-instance=true", "--initial-window=false"],
        env=demo_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_until(lambda: desktop.bus.owned("com.mitchellh.ghostty"), 30, "Ghostty")
    # Named at start: cc-ghostty would name it with a /rename the take would show.
    subprocess.run(
        [
            "ghostty",
            "+new-window",
            "-e",
            "env",
            f"--chdir={WORKSPACE}",
            claude_binary(),
            "--name",
            MAIN,
        ],
        env=demo_env(),
        check=True,
    )
    window = wait_until(lambda: desktop.window_of("ghostty"), 30, "Ghostty's window")
    wait_until(lambda: session_in(WORKSPACE, started), 60, "Claude")
    desktop.record(output, framerate)
    take = Take(desktop, window)
    takes.append(take)
    take.hold(2)

    take.mark("scene", scene="tabs")
    take.send(OPEN_PROMPT)
    take.until(lambda: take.state(MAIN) == "working", 30, "work")
    take.until(
        lambda: take.state(MAIN) == "done" and all(take.state(p) for p in PROJECTS),
        600,
        "the summary",
    )
    take.hold(4)

    take.mark("scene", scene="handover")
    take.send(HANDOVER_PROMPT)
    take.until(lambda: take.state(MAIN) == "waiting", 300, "the hand-over question")
    take.hold(4.5)
    desktop.key(ARROWS["down"])
    take.hold(0.6)
    take.mark("choice", choice="Send to an open tab")
    desktop.key(KEY_RETURN)
    take.until(lambda: take.shown() == "api", 30, "api's tab")
    take.until(lambda: take.state("api") == "working", 60, "api at work")
    take.hold(2.5)

    take.mark("scene", scene="walk")
    for name, task in TASKS.items():
        take.press("right")
        take.until(lambda n=name: take.shown() == n, 10, f"{name}'s tab")
        take.hold(2.5)
        take.send(task)
        take.until(lambda n=name: take.state(n) == "working", 60, f"{name} at work")
        take.hold(2)
    take.press("right")
    take.until(lambda: take.shown() == MAIN, 10, "the main tab")
    take.hold(3.5)

    take.mark("scene", scene="follow")
    for _ in range(2):
        if take.asking():
            break
        take.press("down")
        take.hold(4)
    on_question = take.asking() and take.shown() == ASKING
    if not on_question:
        take.walk_to(MAIN)
        take.hold(2)

    take.mark("scene", scene="answer")
    if not on_question:
        take.until(take.asking, 900, f"{ASKING}'s question")
        take.hold(3)
        take.press("up")
        take.until(lambda: take.shown() == ASKING, 10, f"{ASKING}'s tab")
    take.hold(4.5)
    take.mark("answer")
    desktop.key(KEY_RETURN)
    if on_question:
        take.until(lambda: not take.asking(), 30, "the answer")
        take.hold(1.5)
        take.walk_to(MAIN)
    take.until(lambda: take.shown() == MAIN, 30, "the way back")
    take.hold(4)

    take.mark("scene", scene="done")
    take.until(
        lambda: all(take.state(n) == "done" for n in (MAIN, *PROJECTS)),
        300,
        "every session done",
        lambda: f"states: {take.states}",
    )
    take.hold(6)
    take.mark("end")


def window_box(raw: Path) -> str:
    """Where Ghostty's window is in `raw`'s last frame, as ffmpeg's crop takes it:
    the run of pixels unlike the desktop through the middle row and column, the top
    bar left out."""
    size = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(raw),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    w, h = (int(n) for n in size.split(","))
    pixels = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-sseof",
            "-1",
            "-i",
            str(raw),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout

    def at(x: int, y: int) -> tuple[int, ...]:
        i = (y * w + x) * 3
        return tuple(pixels[i : i + 3])

    desktop = at(4, h - 4)

    def window(x: int, y: int) -> bool:
        return sum(abs(a - b) for a, b in zip(at(x, y), desktop)) > 60

    row = [x for x in range(w) if window(x, h // 2)]
    column = [y for y in range(TOP_BAR, h) if window(w // 2, y)]
    left, right, top, bottom = row[0], row[-1], column[0], column[-1]
    width, height = (right - left + 1) // 2 * 2, (bottom - top + 1) // 2 * 2
    return f"{width}:{height}:{left}:{top}"


def crop_to_window(raw: Path, output: Path) -> None:
    """`raw` cropped to Ghostty's window, into `output`."""
    crop = window_box(raw)
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(raw),
            "-vf",
            f"crop={crop}",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        check=True,
    )


def main() -> int:
    global profile
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, nargs="?", help="the take (.mp4)")
    parser.add_argument(
        "--stop",
        action="store_true",
        help="only stop what a take left running (its HOME is the demo's), and list it",
    )
    parser.add_argument(
        "--size", default="1100x900", help="the monitor, WxH: room for the window"
    )
    parser.add_argument("--framerate", type=int, default=30)
    parser.add_argument(
        "--profile",
        default=profile.name,
        help="the claude-switch profile Claude runs on (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.stop:
        left = strays()
        stop_strays()
        print(f"Stopped {len(left)} process(es); still running: {strays() or 'none'}")
        return 0
    if args.output is None:
        parser.error("the take (.mp4) is required")
    if not os.environ.get(PRIVATE_BUS_ENV):
        if shutil.which("dbus-run-session") is None:
            sys.exit("record.py: needs dbus-run-session")
        on_private_bus()
    width, height = (int(n) for n in args.size.split("x"))
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    profile = ensure_profile(args.profile)
    stop_strays()
    prepare()
    desktop = Desktop((width, height), output.with_suffix(".shell.log"))
    raw = output.with_suffix(".raw.mkv")
    marks = output.with_suffix(".marks.json")
    takes: list[Take] = []
    try:
        play(desktop, raw, args.framerate, takes)
    finally:
        for take in takes:
            take.mark("stop")
            marks.write_text(json.dumps(take.marks, indent=1))
        desktop.stop()
        stop_strays()
    crop_to_window(raw, output)
    print(f"Recorded {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
