"""Writes capture.json for a take record.py played, from what it marked.

    python3 plan.py out/take.mp4        # reads out/take.marks.json

record.py marks each key it types and what follows (the window's title, which names
the tab shown, and each session's state), timed from the start of the take. From
them come the speed of each moment (as is when something happens, faster while
Claude works), the captions (one per scene) and the frames with their notes; the
prompt's footer, where the band shows, is found on the frames themselves.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
MAIN = "cc-tty"
PROJECTS = ("api", "web", "design")
ASKING = "design"
TABS = (MAIN, *PROJECTS)

# The window's layout (record.py's crop): its tab bar's top and bottom, the tabs
# sharing its width but for these margins.
CROP = [2, 1, 2, 2]
TAB_BAR_Y = (44, 85)
TAB_BAR_MARGIN = 8
CHIP_H = 70
CHIP_W = 330  # a note's width, its longest line included
ROW = 21  # a row of text

SCENES = {
    "tabs": (
        "One prompt, every tab",
        "Each project opens in its own tab, its dev server in a pane on its right.",
    ),
    "handover": (
        "One repository, one session",
        "Work on another repository goes to its open session, which reports back.",
    ),
    "walk": (
        "Walk your sessions",
        "Ctrl ← → takes you from one session to the next, right from the prompt.",
    ),
    "follow": (
        "Keep an eye on your agents",
        "Ctrl ↓ follows the sessions at work, one after the other.",
    ),
    "answer": (
        "Answer what waits",
        "Ctrl ↑ takes you through the questions waiting, then back where you were.",
    ),
    "done": (
        "Know who's done",
        "A finished session turns green and rings its tab.",
    ),
}

# Seconds as is around each kind of moment: before, after.
AROUND = {
    "sent": (0.5, 2.0),
    "key": (0.5, 3.2),
    "choice": (3.5, 3.8),
    "answer": (3.5, 3.0),
}
# A tab brought to the front draws this long after its title changes; the band
# shows a new state this long after the mod hears it.
SWITCH_DELAY = 0.4
BAND_DELAY = 1.0
TYPING_SPEED = 2.0
OPENING_SPEED = 0.75
WAIT_SPEED_MAX = 60.0


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return float(out)


def title_changes(take: Path, until: float) -> list[float]:
    """When the window's title bar changes in the first `until` seconds of `take`
    (its own times: a screen recording has a variable frame rate)."""
    w, h = 240, 24
    done = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-t",
            str(until),
            "-i",
            str(take),
            "-vf",
            f"crop={w}:{h}:280:10,format=gray,showinfo",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    times = [float(x) for x in re.findall(rb"pts_time:([\d.]+)", done.stderr)]
    pixels = np.frombuffer(done.stdout, dtype=np.uint8).reshape(-1, h, w)
    changed = np.abs(np.diff(pixels.astype(np.int16), axis=0)).max(axis=(1, 2)) > 50
    return [times[i + 1] for i in np.flatnonzero(changed)]


def lag_of(take: Path, marks: list[dict]) -> float:
    """How far the marks run ahead of the take: the shift that best lays the title
    changes record.py saw on those the take shows."""
    titles = [m["at"] for m in marks if m["what"] == "title" and m["at"] < 90]
    seen = np.array(title_changes(take, 95))
    if not titles or not len(seen):
        return 0.0

    def score(lag: float) -> int:
        return sum(np.abs(seen - (t - lag)).min() < 0.12 for t in titles)

    return max(np.arange(-1.0, 3.0, 0.02), key=score)


def frame(take: Path, t: float) -> np.ndarray:
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{t:.3f}",
            "-i",
            str(take),
            "-frames:v",
            "1",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    from io import BytesIO

    return np.asarray(Image.open(BytesIO(raw)).convert("RGB"), dtype=np.int16)


def session_right(im: np.ndarray) -> int:
    """Where the session's pane ends: at the divider of a pane on its right (a
    column of one color, unlike the background), else at the window's edge."""
    h, w, _ = im.shape
    area = im[TAB_BAR_Y[1] + 10 : h - 10]
    background = np.median(area.reshape(-1, 3), axis=0)
    for x in range(w // 3, 2 * w // 3):
        column = area[:, x]
        color = np.median(column, axis=0)
        same = (np.abs(column - color).max(axis=1) < 10).mean()
        if same > 0.95 and np.abs(color - background).max() > 8:
            return x
    return w


def rules(im: np.ndarray) -> list[int]:
    """Rows drawn as a line across the session (the prompt box's edges, a dialog's
    top): most of it one color, unlike the background (a label may sit on it, the
    session's name on the prompt box), and thin, unlike a prompt's shaded row."""
    h = im.shape[0]
    right = session_right(im)
    background = np.median(im[h // 2 :, 20 : right - 20].reshape(-1, 3), axis=0)
    runs: list[list[int]] = []
    for y in range(TAB_BAR_Y[1] + 4, h - 4):
        row = im[y, 20 : right - 20]
        color = np.median(row, axis=0)
        same = (np.abs(row - color).max(axis=1) < 12).mean()
        if same > 0.7 and np.abs(color - background).max() > 18:
            if runs and y == runs[-1][1] + 1:
                runs[-1][1] = y
            else:
                runs.append([y, y])
    return [top for top, bottom in runs if bottom - top < 4]


def text_block(
    im: np.ndarray, top: int, bottom: int, right: int
) -> tuple[int, int] | None:
    """The block of text at the right end of rows `top`..`bottom`, left of `right`:
    its left and right edges."""
    area = im[top:bottom, : right - 4]
    background = np.median(area.reshape(-1, 3), axis=0)
    ink = (np.abs(area - background).max(axis=2) > 50).any(axis=0)
    columns = np.flatnonzero(ink)
    if not len(columns):
        return None
    right = int(columns[-1])
    left = right
    for x in columns[::-1]:
        if left - x > 36:
            break
        left = int(x)
    return left, right


def band_box(take: Path, t: float) -> list[int] | None:
    """The band, in the prompt's footer: the two rows under the prompt box's last
    line, at their right end."""
    im = frame(take, t)
    lines = rules(im)
    # The prompt box: two lines one to three rows of text apart, the last such pair
    # (a pane below the session has lines of its own).
    boxes = [(a, b) for a, b in zip(lines, lines[1:]) if 25 < b - a < 3 * ROW + 10]
    if not boxes:
        return None
    h = im.shape[0]
    right = session_right(im)
    below = boxes[-1][1]
    found = []
    rows = text_rows(im, below + 3, min(h - 6, below + 4 + 4 * ROW), right)
    for n, (top, bottom) in enumerate(rows):
        block = text_block(im, top, bottom, right)
        # Right-aligned, and on the first row (the modes Claude Code shows on the
        # left) apart from them; a narrow session has the band on rows of its own.
        if block and block[1] > right - 40 and (n > 0 or block[0] > right // 4):
            found.append((*block, top, bottom))
    if not found:
        return None
    return [
        min(f[0] for f in found) - 8,
        min(f[2] for f in found) - 5,
        min(right - 3, max(f[1] for f in found) + 8),
        min(h - 3, max(f[3] for f in found) + 5),
    ]


def text_rows(
    im: np.ndarray, top: int, bottom: int, right: int
) -> list[tuple[int, int]]:
    """The lines of text between rows `top` and `bottom`, left of `right`: runs of
    rows with ink."""
    area = im[top:bottom, :right]
    background = np.median(area.reshape(-1, 3), axis=0)
    inked = (np.abs(area - background).max(axis=2) > 50).any(axis=1)
    rows, start = [], None
    for y, on in enumerate([*inked, False]):
        if on and start is None:
            start = y
        elif not on and start is not None:
            rows.append((top + start, top + y))
            start = None
    return rows


def usage_warning(im: np.ndarray) -> list[int] | None:
    """Claude Code's usage warning ("You've used N% of your … limit", amber), which
    no setting hides: the row it takes right above the prompt box, the row of the
    effort hint, empty once the warning is gone."""
    lines = rules(im)
    boxes = [(a, b) for a, b in zip(lines, lines[1:]) if 25 < b - a < 3 * ROW + 10]
    if not boxes:
        return None
    top, right = boxes[-1][0], session_right(im)
    # The session's name on the prompt box's line reaches into the rows above it.
    for start, end in reversed(text_rows(im, top - 2 * ROW, top - 1, right)):
        y0, y1 = start - 2, min(end + 2, top - 1)
        row = im[y0:y1, :right]
        r, g, b = row[..., 0], row[..., 1], row[..., 2]
        amber = (r > 180) & (g > 140) & (g < 210) & (b < 130) & (r - b > 90)
        columns = np.flatnonzero(amber.any(axis=0))
        # The spinner's word shimmers through amber too, but spans a few words only.
        if len(columns) >= 40 and columns[-1] - columns[0] >= 0.6 * right:
            return [0, y0, right - 2, y1]
    return None


def usage_warnings(take: Path, until: float) -> list[dict]:
    """Where and when the usage warning shows, a few frames a second, each stretch
    widened on both sides by `margin`, as ffmpeg's `fps` takes a frame up to a
    quarter of a second off its time; with the background to paint it over with."""
    fps, margin = 4, 0.5
    w, h = (int(v) for v in probe_size(take))
    reader = subprocess.Popen(
        [
            *("ffmpeg", "-v", "error", "-t", str(until), "-i", str(take)),
            *("-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"),
        ],
        stdout=subprocess.PIPE,
    )
    assert reader.stdout is not None
    found: list[dict] = []
    n = 0
    while chunk := reader.stdout.read(w * h * 3):
        if len(chunk) < w * h * 3:
            break
        im = np.frombuffer(chunk, dtype=np.uint8).reshape(h, w, 3).astype(np.int16)
        t = n / fps
        n += 1
        box = usage_warning(im)
        if box is None:
            continue
        last = found[-1] if found else None
        if last and last["box"] == box and t - last["until"] <= 1.5 / fps:
            last["until"] = t
            continue
        background = np.median(im[box[1] : box[3], box[0] : box[2]].reshape(-1, 3), 0)
        color = "0x" + "".join(f"{int(c):02x}" for c in background)
        found.append({"from": t, "until": t, "box": box, "background": color})
    reader.wait()
    return [
        {**f, "from": max(0, f["from"] - margin), "until": f["until"] + margin}
        for f in found
    ]


def probe_size(path: Path) -> list[str]:
    return (
        subprocess.run(
            [
                *("ffprobe", "-v", "error", "-select_streams", "v:0"),
                *("-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .split(",")
    )


def dialog_box(take: Path, t: float) -> list[int] | None:
    """A question asked in place of the prompt box: from its top line down, or from
    the session's top when it runs past it."""
    im = frame(take, t)
    lines = rules(im)
    if not lines:
        return None
    top = TAB_BAR_Y[1] + 4 if runs_past_top(im, lines[0]) else lines[0] - 4
    return [6, top, session_right(im) - 6, im.shape[0] - 6]


def runs_past_top(im: np.ndarray, line: int) -> bool:
    """Whether the question's left edge, a bar down its text, starts at the top of
    the session: its top line is then out of sight, above it."""
    top = TAB_BAR_Y[1] + 6
    if line - top < 3 * ROW:
        return False
    area = im[top : top + 2 * ROW, 2:12]
    background = np.median(im[top:line].reshape(-1, 3), axis=0)
    drawn = (np.abs(area - background).max(axis=2) > 25).mean(axis=0)
    return bool(drawn.max() > 0.9)


def quiet_spot(take: Path, t: float, box: list[int]) -> list[int]:
    """Where a note fits inside `box` at its right end, over as little text as can
    be: for a frame around the whole session, which leaves no room outside."""
    im = frame(take, t)
    w, h = CHIP_W, CHIP_H
    x1 = box[2] - 8
    background = np.median(im[box[1] : box[3], box[0] : box[2]].reshape(-1, 3), 0)

    def ink(y: int) -> int:
        area = im[y : y + h, x1 - w : x1]
        return int((np.abs(area - background).max(axis=2) > 50).sum())

    y = min(range(box[1] + 8, box[3] - h - 8, 4), key=ink)
    return [box[2], y]


def shown_name(title: str) -> str:
    """The name a window title gives, without the state Claude puts first (`✳ api`,
    `◐ api`)."""
    first, _, rest = title.partition(" ")
    return rest if rest and len(first) == 1 and first not in "▶" else title


def tab_box(index: int, count: int, window_width: int) -> list[int]:
    (y0, y1), x0 = TAB_BAR_Y, TAB_BAR_MARGIN
    width = (window_width - 2 * TAB_BAR_MARGIN) / count
    return [int(x0 + index * width), y0, int(x0 + (index + 1) * width), y1]


def chip_below(box: list[int]) -> list[int]:
    return [box[0] + 12, box[3] + 12]


def chip_above(box: list[int]) -> list[int]:
    return [box[0] + 12, box[1] - CHIP_H]


def segments(
    moments: list[tuple[float, float, float]], end: float
) -> list[list[float]]:
    """The whole take cut in segments: `moments` (start, end, speed) at their speed,
    the slowest winning where they overlap, and the waits between them sped up to a
    second or two each."""
    step = 0.05
    cells = int(end / step) + 1
    speed: list[float | None] = [None] * cells
    for start, stop, s in moments:
        for i in range(max(0, int(start / step)), min(cells, int(stop / step) + 1)):
            speed[i] = s if speed[i] is None else min(speed[i], s)
    runs: list[list[float]] = []
    i = 0
    while i < cells:
        j = i
        while j + 1 < cells and speed[j + 1] == speed[i]:
            j += 1
        a, b = round(i * step, 3), round(min((j + 1) * step, end), 3)
        s = speed[i]
        if s is None:
            gap = b - a
            shown = min(gap, max(0.8, min(3.0, gap / 5)))
            s = min(WAIT_SPEED_MAX, max(1.0, gap / shown))
        runs.append([a, b, round(s, 2)])
        i = j + 1
    return [r for r in runs if r[1] > r[0]]


class Plan:
    def __init__(self, take: Path, marks: list[dict]) -> None:
        self.take = take
        lag = float(lag_of(take, marks))
        self.marks = [{**m, "at": round(m["at"] - lag, 3)} for m in marks]
        stop = next(m["at"] for m in self.marks if m["what"] == "stop")
        self.end = min(probe_duration(take), stop)
        self.width = frame(take, 1).shape[1]
        print(f"marks {lag:+.2f} s ahead of the take")
        self.moments: list[tuple[float, float, float]] = []
        self.captions: list[dict] = []
        self.highlights: list[dict] = []

    def scene_of(self, t: float) -> str:
        scene = "tabs"
        for m in self.marks:
            if m["what"] == "scene" and m["at"] <= t:
                scene = m["scene"]
        return scene

    def shown_after(self, t: float) -> tuple[float, str] | None:
        """The session a key typed at `t` went to, and when the title named it: the
        next name the title gives, past the turns of Claude's spinner."""
        titles = [
            (m["at"], shown_name(m["title"]))
            for m in self.marks
            if m["what"] == "title"
        ]
        before = next((n for at, n in reversed(titles) if at <= t), None)
        return next(
            (
                (at, n)
                for at, n in titles
                if t < at < t + 3 and n != before and n in TABS
            ),
            None,
        )

    def highlight(
        self,
        start: float,
        stop: float,
        box,
        label: str,
        note: str,
        chip,
        fade: float = 0.15,
    ) -> None:
        if box is None:
            return
        self.highlights.append(
            {
                "from": round(start, 2),
                "to": round(stop, 2),
                "fade": fade,
                "box": box,
                "chip": chip,
                "label": label,
                "note": note,
            }
        )

    def band(self, start: float, stop: float, label: str, note: str) -> None:
        """A frame on the band, or on the question a session shows in its place."""
        at = min(stop, start + 1.2)
        box = band_box(self.take, at) or dialog_box(self.take, at)
        if box:
            self.highlight(start, stop, box, label, note, chip_above(box))

    def build(self) -> dict:
        marks = self.marks
        for m in marks:
            if m["what"] == "scene":
                title, body = SCENES[m["scene"]]
                self.captions.append({"from": m["at"], "title": title, "body": body})
        typing = None
        for m in marks:
            what, at = m["what"], m["at"]
            if what == "typing":
                typing = at
            elif what == "sent" and typing is not None:
                self.moments.append((typing, at, TYPING_SPEED))
                typing = None
            if what in AROUND:
                before, after = AROUND[what]
                self.moments.append((at - before, at + after, 1.0))
        self.opening()
        self.handover()
        self.keys()
        self.question()
        self.finish()
        self.moments.append((0, 1.5, 1.0))
        self.moments.append((self.end - 4, self.end, 1.0))
        return {
            "_doc": "Written by plan.py from the take's marks: rerun it, do not edit.",
            "crop": CROP,
            "segments": segments(self.moments, self.end),
            "captions": self.captions,
            "highlights": self.one_at_a_time(),
            "wipes": usage_warnings(self.take, self.end),
            "hold_last_frame": 3,
        }

    def one_at_a_time(self) -> list[dict]:
        """The frames in order, each gone before the next shows."""
        frames = sorted(self.highlights, key=lambda h: h["from"])
        for frame_, after in zip(frames, frames[1:]):
            frame_["to"] = round(min(frame_["to"], after["from"] - 0.1), 2)
        return frames

    def opening(self) -> None:
        """The plan opening each tab with its pane, a frame on each tab.

        A tab cc-tty opens is titled `Ghostty`, then `▶ NAME` (its launcher, the
        tab drawn) until Claude names it."""
        sent = next(m["at"] for m in self.marks if m["what"] == "sent")
        handover = next(
            m["at"]
            for m in self.marks
            if m["what"] == "scene" and m["scene"] == "handover"
        )
        titles = [
            (m["at"], m["title"])
            for m in self.marks
            if m["what"] == "title" and sent < m["at"] < handover
        ]
        starts: list[tuple[float, str]] = []
        for at, title in titles:
            project = title.removeprefix("▶ ")
            if title.startswith("▶ ") and project in PROJECTS:
                starts.append((at + SWITCH_DELAY, project))
        if not starts:
            return
        last = starts[-1][0]
        back = SWITCH_DELAY + next(
            (a for a, t in titles if a > last and shown_name(t) == MAIN), last + 1.4
        )
        self.moments.append((starts[0][0] - 0.3, back + 0.3, OPENING_SPEED))
        for n, (at, project) in enumerate(starts):
            until = starts[n + 1][0] if n + 1 < len(starts) else back
            box = tab_box(n + 1, n + 2, self.width)
            self.highlight(
                at,
                until - 0.05,
                box,
                f"+ {project}",
                "its own session, its dev server on the right",
                chip_below(box),
                0.1,
            )
        box = tab_box(0, len(TABS), self.width)
        self.moments.append((back, back + 4.5, 1.0))
        self.highlight(
            back,
            back + 4.5,
            box,
            "Back to the main tab",
            "where you asked",
            chip_below(box),
        )

    def handover(self) -> None:
        asked = next(
            (
                m["at"]
                for m in self.marks
                if m["what"] == "state"
                and m["session"] == MAIN
                and m["state"] == "waiting"
                and self.scene_of(m["at"]) == "handover"
            ),
            None,
        )
        choice = next((m["at"] for m in self.marks if m["what"] == "choice"), None)
        if asked is None or choice is None:
            return
        self.moments.append((asked - 0.3, choice, 1.0))
        box = dialog_box(self.take, choice - 0.5)
        if box:
            full = box[1] <= TAB_BAR_Y[1] + 4
            self.highlight(
                asked,
                choice + 0.4,
                box,
                "Work on api, from cc-tty",
                "cc-tty asks where it should run",
                quiet_spot(self.take, choice - 0.5, box) if full else chip_above(box),
            )
        api = tab_box(TABS.index("api"), len(TABS), self.width)
        self.highlight(
            choice + 0.5,
            choice + 3.6,
            api,
            "Sent to api's open tab",
            "its session gets the task and reports back",
            chip_below(api),
        )

    def keys(self) -> None:
        keys = [m for m in self.marks if m["what"] == "key"]
        notes = {
            "Ctrl right": "{}: the next session",
            "Ctrl left": "{}: the session before",
            "Ctrl down": "{}: the next session at work",
            "Ctrl up": "{}: the question waiting",
        }
        for n, m in enumerate(keys):
            shown = self.shown_after(m["at"])
            if shown is None:
                continue
            # From when the session the key took you to is drawn: the band is its.
            at, dest = shown[0] + SWITCH_DELAY, shown[1]
            stop = (
                min(at + 3.2, keys[n + 1]["at"] - 0.1)
                if n + 1 < len(keys)
                else at + 3.2
            )
            self.moments.append((m["at"] - 0.5, stop, 1.0))
            label = (
                m["key"]
                .replace("right", "→")
                .replace("left", "←")
                .replace("down", "↓")
                .replace("up", "↑")
            )
            self.band(at, stop, label, notes[m["key"]].format(dest))

    def question(self) -> None:
        asked = next(
            (
                m["at"]
                for m in self.marks
                if m["what"] == "state"
                and m["session"] == ASKING
                and m["state"] == "waiting"
                and self.scene_of(m["at"]) == "answer"
            ),
            None,
        )
        if asked is None:
            asked = next(
                m["at"]
                for m in self.marks
                if m["what"] == "scene" and m["scene"] == "answer"
            )
        self.moments.append((asked - 0.3, asked + BAND_DELAY + 4.0, 1.0))
        self.band(
            asked + BAND_DELAY,
            asked + BAND_DELAY + 3.8,
            f"? {ASKING}",
            "a question waits: orange dot, its tab rings",
        )
        answer = next((m["at"] for m in self.marks if m["what"] == "answer"), None)
        if answer is None:
            return
        back = next(
            (
                m["at"]
                for m in self.marks
                if m["what"] == "title" and m["at"] > answer and MAIN in m["title"]
            ),
            None,
        )
        if back is not None:
            back += SWITCH_DELAY
            box = tab_box(0, len(TABS), self.width)
            self.moments.append((back - 0.3, back + 3.7, 1.0))
            self.highlight(
                back,
                back + 3.5,
                box,
                "Back where you were",
                "once no question is left",
                chip_below(box),
            )

    def finish(self) -> None:
        start = next(
            m["at"] for m in self.marks if m["what"] == "scene" and m["scene"] == "done"
        )
        for m in self.marks:
            if m["what"] == "state" and m["at"] > start and m["state"] == "done":
                self.moments.append((m["at"] - 0.3, m["at"] + 1.2, 1.0))
        end = next(m["at"] for m in self.marks if m["what"] == "end")
        self.band(end - 4.5, self.end, "All done", "every dot green, every tab rang")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("take", type=Path)
    parser.add_argument("--out", type=Path, default=HERE / "capture.json")
    args = parser.parse_args()
    marks = json.loads(args.take.with_suffix(".marks.json").read_text())
    plan = Plan(args.take, marks).build()
    args.out.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n")
    edited = sum((b - a) / s for a, b, s in plan["segments"])
    print(
        f"{args.out}: {len(plan['segments'])} segments, {edited:.1f} s edited, "
        f"{len(plan['highlights'])} frames"
    )


if __name__ == "__main__":
    main()
