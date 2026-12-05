"""A real Ghostty for integration tests, isolated from the user's desktop.

Linux: an Xvfb display, Ghostty in software rendering, and the session D-Bus of the
test run, which must be a private one: run the tests under `dbus-run-session`.
macOS: the Ghostty app of the machine, driven through AppleScript (CI runners only).

Sessions are played by `fake_claude.py`, found first on PATH as `claude`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
LINUX = sys.platform.startswith("linux")
MACOS = sys.platform == "darwin"
ARTIFACTS = Path(
    os.environ.get("CC_GHOSTTY_IT_ARTIFACTS", ROOT / "integration-artifacts")
)


def wait_for(
    predicate: Callable[[], Any], timeout: float = 20, message: str = "condition"
) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError(f"timed out after {timeout}s waiting for {message}")


@dataclass
class Ghostty:
    """The running Ghostty, and the environment cc-ghostty and the sessions share."""

    home: Path
    out: Path
    env: dict[str, str]
    pid: int | None = None
    colors: dict[str, str] = field(default_factory=dict)
    restart: Callable[[], int | None] | None = None

    def crash(self) -> None:
        """Kill Ghostty as a crash would, its tabs going down with it, and start it
        again."""
        assert self.restart is not None
        self.pid = self.restart()

    def cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        done = subprocess.run(
            [sys.executable, "-m", "cc_ghostty", *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if check and done.returncode != 0:
            raise AssertionError(
                f"cc-ghostty {' '.join(args)} failed ({done.returncode}):\n"
                f"{done.stdout}\n{done.stderr}"
            )
        return done

    def paint(self, name: str, color: str) -> None:
        """The background color the session named `name` will paint."""
        self.colors[name] = color
        (self.out / "colors.json").write_text(json.dumps(self.colors))

    def started(self, name: str, timeout: float = 20) -> dict[str, Any]:
        record = self.out / "started" / f"{name}.json"
        wait_for(record.exists, timeout, f"session '{name}' to start")
        return dict(json.loads(record.read_text()))

    def started_names(self) -> set[str]:
        return {p.stem for p in (self.out / "started").glob("*.json")}

    def repo(self, name: str) -> Path:
        path = self.home / "src" / name
        (path / ".git").mkdir(parents=True, exist_ok=True)
        return path

    def windows(self) -> list[dict[str, Any]]:
        """Each window's title and tab titles, through AT-SPI (Linux)."""
        code = (
            f"import json, sys; sys.path.insert(0, {str(ROOT / 'src')!r}); "
            "from cc_ghostty.ghostty import a11y; "
            f"print(json.dumps(a11y.windows({self.pid})))"
        )
        done = subprocess.run(
            [sys.executable, "-c", code],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return list(json.loads(done.stdout))

    def screenshot(self, name: str) -> Path:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        path = ARTIFACTS / f"{name}.png"
        if LINUX:
            from PIL import ImageGrab

            ImageGrab.grab(xdisplay=self.env["DISPLAY"]).save(path)
        else:
            subprocess.run(["screencapture", "-x", str(path)], check=True, timeout=30)
        return path


# Unfocused panes keep their colors, so screenshots can be checked for both sides.
# No windows brought back by Ghostty itself after a crash: restore's job.
GHOSTTY_CONFIG = "unfocused-split-opacity = 1\nwindow-save-state = never\n"


def _write_ghostty_config(config_home: Path) -> None:
    config = config_home / "ghostty" / "config"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(GHOSTTY_CONFIG)


def color_share(screenshot: Path, color: str) -> float:
    """The share of the screenshot's pixels close to `color` (#rrggbb)."""
    from PIL import Image

    wanted = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
    image = Image.open(screenshot).convert("RGB")
    image.thumbnail((400, 400))
    pixels = list(image.get_flattened_data())
    close = sum(1 for p in pixels if all(abs(a - b) <= 12 for a, b in zip(p, wanted)))
    return close / len(pixels)


def _base_env(home: Path, out: Path, fake_bin: Path) -> dict[str, str]:
    (fake_bin / "fake.json").write_text(
        json.dumps({"out": str(out), "home": str(home)})
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CLAUDE", "GHOSTTY", "CC_GHOSTTY_CONFIG"))
    }
    env.update(
        HOME=str(home),
        XDG_STATE_HOME=str(home / ".local" / "state"),
        XDG_CONFIG_HOME=str(home / ".config"),
        PATH=f"{fake_bin}{os.pathsep}{env.get('PATH', '')}",
        PYTHONPATH=str(ROOT / "src"),
        SHELL="/bin/bash",
    )
    return env


def _fake_bin(tmp: Path) -> Path:
    fake_bin = tmp / "bin"
    fake_bin.mkdir()
    (fake_bin / "claude").symlink_to(HERE / "fake_claude.py")
    return fake_bin


def _ghostty_on_bus(env: dict[str, str] | None = None) -> bool:
    """Whether a Ghostty owns its name on the bus of `env`: the tests' own, which a
    test's isolated environment leaves out of the process's."""
    reply = subprocess.run(
        [
            "gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
            "--object-path", "/org/freedesktop/DBus",
            "--method", "org.freedesktop.DBus.NameHasOwner", "com.mitchellh.ghostty",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )  # fmt: skip
    return reply.stdout.strip() == "(true,)"


def _start_linux_ghostty(env: dict[str, str], log: IO[str]) -> subprocess.Popen[bytes]:
    ghostty = subprocess.Popen(
        ["ghostty", "--gtk-single-instance=true", "--initial-window=false"],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for(lambda: _ghostty_on_bus(env), 30, "Ghostty on D-Bus")
    except AssertionError as error:
        ghostty.kill()
        ghostty.wait(10)
        pytest.fail(f"Ghostty did not start (exit {ghostty.returncode}): {error}")
    return ghostty


def _linux_ghostty(tmp: Path) -> Iterator[Ghostty]:
    for tool in ("ghostty", "Xvfb", "gdbus"):
        if shutil.which(tool) is None:
            pytest.fail(f"integration tests need {tool}")
    if _ghostty_on_bus():
        pytest.fail(
            "a Ghostty already owns this session bus: run the integration tests under "
            "`dbus-run-session`, never in a desktop session"
        )

    home, out = tmp / "home", tmp / "out"
    home.mkdir()
    out.mkdir()
    env = _base_env(home, out, _fake_bin(tmp))
    (out / "colors.json").write_text("{}")
    _write_ghostty_config(home / ".config")
    subprocess.run(
        [sys.executable, "-m", "cc_ghostty", "setup"], env=env, check=True, timeout=30
    )

    read_fd, write_fd = os.pipe()
    xvfb = subprocess.Popen(
        ["Xvfb", "-displayfd", str(write_fd), "-screen", "0", "1600x1000x24"],
        pass_fds=(write_fd,),
        stderr=subprocess.DEVNULL,
    )
    os.close(write_fd)
    with os.fdopen(read_fd) as display_pipe:
        display = display_pipe.readline().strip()
    env.update(DISPLAY=f":{display}", GDK_BACKEND="x11", LIBGL_ALWAYS_SOFTWARE="1")
    env.pop("WAYLAND_DISPLAY", None)

    log = (out / "ghostty.log").open("w")
    running: list[subprocess.Popen[bytes]] = []

    def restart() -> int:
        running[-1].kill()
        running[-1].wait(10)
        log.write("\n[ghostty killed]\n")
        wait_for(lambda: not _ghostty_on_bus(env), 15, "Ghostty to leave D-Bus")
        running.append(_start_linux_ghostty(env, log))
        return running[-1].pid

    try:
        running.append(_start_linux_ghostty(env, log))
        yield Ghostty(home=home, out=out, env=env, pid=running[-1].pid, restart=restart)
    finally:
        if running:
            running[-1].terminate()
            running[-1].wait(10)
            log.write(f"\n[ghostty exited with {running[-1].returncode}]\n")
        xvfb.terminate()
        xvfb.wait(10)
        log.close()
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        shutil.copy(out / "ghostty.log", ARTIFACTS / "ghostty.log")


def macos_ghostty_answers() -> bool:
    """Whether Ghostty runs and answers AppleScript (asking launches it)."""
    return (
        subprocess.run(
            ["osascript", "-e", 'tell application "Ghostty" to get version'],
            capture_output=True,
            check=False,
            timeout=30,
        ).returncode
        == 0
    )


def macos_ghostty_process() -> bool:
    return subprocess.run(["pgrep", "-x", "ghostty"], check=False).returncode == 0


def macos_ghostty_running() -> bool:
    """Whether Ghostty runs as AppleScript sees it (asking whether an application
    runs does not launch it)."""
    reply = subprocess.run(
        ["osascript", "-e", 'application "Ghostty" is running'],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return reply.stdout.strip() == "true"


def open_macos_ghostty() -> None:
    opened = subprocess.run(
        ["open", "/Applications/Ghostty.app"], capture_output=True, text=True
    )
    if opened.returncode != 0:
        pytest.fail(f"cannot open Ghostty: {opened.stderr.strip()}")
    wait_for(macos_ghostty_answers, 60, "Ghostty to answer AppleScript")


def kill_macos_ghostty() -> None:
    """Kill Ghostty as a crash would, its tabs going down with it."""
    subprocess.run(["pkill", "-9", "-x", "ghostty"], check=False)
    wait_for(lambda: not macos_ghostty_process(), 15, "Ghostty to exit")


def _macos_ghostty(tmp: Path) -> Iterator[Ghostty]:
    if not os.environ.get("CI"):
        pytest.fail("macOS integration tests drive the machine's Ghostty: CI only")
    home, out = tmp / "home", tmp / "out"
    home.mkdir()
    out.mkdir()
    env = _base_env(home, out, _fake_bin(tmp))
    (out / "colors.json").write_text("{}")
    # The app reads the runner user's config, not the tests' HOME.
    _write_ghostty_config(Path.home() / ".config")
    open_macos_ghostty()

    def restart() -> None:
        kill_macos_ghostty()
        open_macos_ghostty()

    yield Ghostty(home=home, out=out, env=env, restart=restart)


@pytest.fixture(scope="session")
def ghostty(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Ghostty]:
    tmp = tmp_path_factory.mktemp("ghostty")
    if LINUX:
        yield from _linux_ghostty(tmp)
    elif MACOS:
        yield from _macos_ghostty(tmp)
    else:
        pytest.skip("Ghostty integration tests run on Linux and macOS")
