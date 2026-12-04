"""Records a take of the demo, played by script in a GNOME Shell of its own.

The shell runs headless on a private session bus, with a virtual monitor: the take
never touches the desktop, and every take has the same size. Mutter's RemoteDesktop
API types into it, its ScreenCast API streams the monitor to PipeWire, which
GStreamer encodes to a file.

Claude runs on the account of a claude-switch profile of its own (`--profile`), with
a HOME of its own (`out/home`): its sessions, cc-ghostty's records and the workspace
(`~/cc-ghostty`) stay apart from the user's, whose sessions would show on the band and
take the names the demo's should get.

Run with the system Python (it needs PyGObject): `python3 record.py out/take.webm`.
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
HOME = DEMO / "video" / "out" / "home"
WORKSPACE = HOME / "cc-ghostty"
PROJECTS = ("api", "web", "design")
PROFILES = Path.home() / ".claude-switch" / "accounts"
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
        CLAUDE_CONFIG_DIR=str(profile),
        XDG_CURRENT_DESKTOP="GNOME",
        GSETTINGS_BACKEND="memory",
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
    """The workspace built anew, and the profile set to start in it with no question:
    onboarding done, the workspace trusted, cc-ghostty loaded from this repository."""
    HOME.mkdir(parents=True, exist_ok=True)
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
    """The headless shell, the keyboard into it and the recording of its monitor."""

    RD = "org.gnome.Mutter.RemoteDesktop"
    SC = "org.gnome.Mutter.ScreenCast"

    def __init__(self, size: tuple[int, int], log: Path) -> None:
        self.bus = Bus()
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
        session_id = self.bus.call(
            self.RD,
            self.rd_session,
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", (f"{self.RD}.Session", "SessionId")),
            "(v)",
        )[0]
        (self.sc_session,) = self.bus.call(
            self.SC,
            "/org/gnome/Mutter/ScreenCast",
            self.SC,
            "CreateSession",
            GLib.Variant(
                "(a{sv})",
                ({"remote-desktop-session-id": GLib.Variant("s", session_id)},),
            ),
            "(o)",
        )
        self.recorder: subprocess.Popen[bytes] | None = None

    def monitor(self) -> str:
        state = self.bus.call(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
        )
        return str(state[1][0][0][0])

    def start(self, output: Path, framerate: int) -> None:
        """Starts the input session and the stream of the monitor into `output`."""
        (stream,) = self.bus.call(
            self.SC,
            self.sc_session,
            f"{self.SC}.Session",
            "RecordMonitor",
            GLib.Variant(
                "(sa{sv})", (self.monitor(), {"cursor-mode": GLib.Variant("u", 0)})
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
        self.bus.call(self.RD, self.rd_session, f"{self.RD}.Session", "Start", None)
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

    def type(self, text: str, per_second: float = 18) -> None:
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


def play(desktop: Desktop) -> None:
    """The prototype's scenario: one prompt in one Claude session."""
    desktop.key(KEY_ESCAPE)
    started = time.time()
    project = WORKSPACE
    claude = claude_binary()
    subprocess.Popen(
        [
            "ghostty",
            "--config-default-files=false",
            "--maximize=true",
            "--window-save-state=never",
            f"--working-directory={project}",
            "-e",
            claude,
        ],
        env=demo_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    session = wait_until(lambda: session_in(project, started), 60, "Claude")
    time.sleep(3)
    desktop.type("In one sentence, what does this project do?\n")
    wait_until(lambda: state_of(session["session_id"]) == "working", 30, "work")
    wait_until(lambda: state_of(session["session_id"]) == "done", 120, "the answer")
    time.sleep(3)


def main() -> int:
    global profile
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path, help="the recording (.webm)")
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
    try:
        desktop.start(output, args.framerate)
        play(desktop)
    finally:
        desktop.stop()
    print(f"Recorded {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
