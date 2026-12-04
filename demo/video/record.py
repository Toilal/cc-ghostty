"""Records a take of the demo, played by script in a GNOME Shell of its own.

The shell runs headless on a private session bus, with a virtual monitor: the take
never touches the desktop. Mutter's RemoteDesktop API types into it, its ScreenCast
API streams Ghostty's window to PipeWire, which GStreamer encodes; ffmpeg then crops
the take to the window (the stream is the monitor's size).

Claude runs on the account of a claude-switch profile of its own (`--profile`), with
a HOME of its own (`/tmp/cc-ghostty-demo`): its sessions, cc-ghostty's records and the
workspace (`~/cc-ghostty`) stay apart from the user's, whose sessions would show on the
band and take the names the demo's should get.

Run with the system Python (it needs PyGObject): `python3 record.py out/take.mp4`.
"""

from __future__ import annotations

import argparse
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
REPO = DEMO.parent
# Out of the user's home: Claude shows the paths it works in, which then tell nothing
# of the user.
HOME = Path("/tmp/cc-ghostty-demo")
# The profile, seen from the demo's HOME: Claude shows cc-ghostty's path, under it.
CONFIG_LINK = HOME / ".claude"
WORKSPACE = HOME / "cc-ghostty"
PROJECTS = ("api", "web", "design")
PROFILES = Path.home() / ".claude-switch" / "accounts"
PANE_CONFIG = HOME / ".local" / "state" / "cc-ghostty" / "ghostty-pane.conf"
# How Claude Code knows cc-ghostty linked into a profile's skills, its options' key.
PLUGIN_ID = "ghostty@skills-dir"

PROMPT = "Open each project in its own tab, with its dev server in a pane on the right."

# GNOME Shell lists its windows (the id the ScreenCast of one window takes) to its
# portals only, known by their bus name: on the private bus, the recorder takes one
# (the GTK portal itself cannot start there, with no X display).
INTROSPECT_ALLOWED_NAME = "org.freedesktop.impl.portal.desktop.gtk"

# Set in the demo HOME's dconf: windows centered, no animation to film.
GNOME_SETTINGS = (
    ("org.gnome.mutter", "center-new-windows", "true"),
    ("org.gnome.desktop.interface", "enable-animations", "false"),
)
CC_GHOSTTY = [sys.executable, str(REPO / "bin" / "cc-ghostty")]

PRIVATE_BUS_ENV = "CC_GHOSTTY_DEMO_BUS"
WAYLAND_DISPLAY = "cc-ghostty-demo"

KEY_RETURN = 0xFF0D
KEY_ESCAPE = 0xFF1B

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
        XDG_CURRENT_DESKTOP="GNOME",
        WAYLAND_DISPLAY=WAYLAND_DISPLAY,
        GDK_BACKEND="wayland",
    )
    return env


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


def ensure_profile(name: str) -> Path:
    """The claude-switch profile the demo runs on, added or signed in again first if
    need be: in this terminal when there is one, else the command to run is shown."""
    acc = claude_acc()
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


def prepare() -> None:
    """A HOME made anew (workspace, cc-ghostty's records, Ghostty's and GNOME's
    settings), and the profile set to start in the workspace with no question and
    cc-ghostty's options at their defaults: onboarding done, the workspace trusted,
    cc-ghostty loaded from this repository."""
    shutil.rmtree(HOME, ignore_errors=True)
    HOME.mkdir(parents=True)
    CONFIG_LINK.symlink_to(profile)
    ghostty_config = HOME / ".config" / "ghostty" / "config"
    ghostty_config.parent.mkdir(parents=True, exist_ok=True)
    ghostty_config.write_text(
        f"window-save-state = never\nconfig-file = ?{PANE_CONFIG}\n"
    )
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
    plugin = profile / "skills" / "cc-ghostty"
    if not plugin.exists():
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.symlink_to(REPO)
    elif plugin.resolve() != REPO:
        sys.exit(f"record.py: {plugin} is not this repository")
    settings_file = profile / "settings.json"
    if settings_file.exists():
        settings = json.loads(settings_file.read_text())
        settings.get("pluginConfigs", {}).pop(PLUGIN_ID, None)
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

    def record(self, window: int, output: Path, framerate: int) -> None:
        """Streams `window` into `output`, until `stop`."""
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
            "RecordWindow",
            GLib.Variant(
                "(a{sv})",
                (
                    {
                        "window-id": GLib.Variant("t", window),
                        "cursor-mode": GLib.Variant("u", 0),
                    },
                ),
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
                "vp8enc",
                "deadline=1",
                "cpu-used=8",
                "threads=8",
                "target-bitrate=16000000",
                "!",
                "webmmux",
                "!",
                "filesink",
                f"location={output}",
            ],
        )

    def stop(self) -> None:
        if self.recorder is not None:
            self.recorder.send_signal(signal.SIGINT)
            self.recorder.wait(30)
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


def state_of(session_id: object) -> object:
    found = next((s for s in sessions() if s["session_id"] == session_id), None)
    return found["state"] if found else None


def play(desktop: Desktop, output: Path, framerate: int) -> None:
    """The take of the video: from the main session, one prompt opens a tab per
    project, each with its dev server in a pane on the right; the focus then comes
    back to the main tab, on Claude's summary."""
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
    subprocess.run(
        [
            "ghostty",
            "+new-window",
            "-e",
            "env",
            f"--chdir={WORKSPACE}",
            claude_binary(),
        ],
        env=demo_env(),
        check=True,
    )
    window = wait_until(lambda: desktop.window_of("ghostty"), 30, "Ghostty's window")
    session = wait_until(lambda: session_in(WORKSPACE, started), 60, "Claude")
    wait_until(lambda: named(session), 30, "its name")
    desktop.record(window, output, framerate)
    time.sleep(2)
    desktop.type(PROMPT)
    time.sleep(1)
    desktop.key(KEY_RETURN)
    wait_until(lambda: state_of(session["session_id"]) == "working", 30, "work")
    wait_until(lambda: state_of(session["session_id"]) == "done", 600, "the summary")
    time.sleep(3)


def crop_to_window(raw: Path, output: Path) -> None:
    """`raw` cropped to what is not black in its last seconds (the window, whose
    shadow the stream leaves black), into `output`."""
    detected = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-sseof",
            "-3",
            "-i",
            str(raw),
            "-vf",
            "cropdetect=round=2:reset=0",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stderr
    crop = detected.rsplit("crop=", 1)[1].split()[0]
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


def named(session: dict[str, object]) -> bool:
    found = next(
        (s for s in sessions() if s["session_id"] == session["session_id"]), None
    )
    return bool(found and found.get("name") == WORKSPACE.name)


def main() -> int:
    global profile
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, help="the take (.mp4)")
    parser.add_argument("--size", default="1600x900", help="the monitor, WxH")
    parser.add_argument("--framerate", type=int, default=30)
    parser.add_argument(
        "--profile",
        default=profile.name,
        help="the claude-switch profile Claude runs on (default: %(default)s)",
    )
    args = parser.parse_args()
    if not os.environ.get(PRIVATE_BUS_ENV):
        if shutil.which("dbus-run-session") is None:
            sys.exit("record.py: needs dbus-run-session")
        os.execvp(
            "dbus-run-session",
            [
                "dbus-run-session",
                "--",
                "env",
                f"{PRIVATE_BUS_ENV}=1",
                sys.executable,
                *sys.argv,
            ],
        )
    width, height = (int(n) for n in args.size.split("x"))
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    profile = ensure_profile(args.profile)
    prepare()
    desktop = Desktop((width, height), output.with_suffix(".shell.log"))
    raw = output.with_suffix(".raw.webm")
    try:
        play(desktop, raw, args.framerate)
    finally:
        desktop.stop()
    crop_to_window(raw, output)
    raw.unlink()
    print(f"Recorded {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
