"""Find personal text (paths, user and account names) everywhere it shows in a
recording, to blur it.

No OCR: the terminal draws a given text with the same pixels wherever it is, so each
text to hide is cut once out of the recording (`templates` in capture.json: where and
when it shows, and its length in characters; never the text itself, which would put it
in the repository) and searched in every frame. Matches become boxes with the time
they stay on screen.
"""

import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

INK = 90  # grey above which a pixel is text (bright or dim) on the dark background
MIN_OVERLAP = 0.8  # share of the template's text pixels a match must cover


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int
    start: float
    end: float


def _decode(recording: Path, size: tuple[int, int]):
    """Every frame of the recording, grey, with its time (variable frame rate)."""
    w, h = size
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            ["ffmpeg", "-v", "info", "-i", str(recording),
             "-vf", "format=gray,showinfo",
             "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
            stdout=subprocess.PIPE, stderr=log,
        )  # fmt: skip
        assert proc.stdout is not None
        frames = []
        while chunk := proc.stdout.read(w * h):
            frames.append(np.frombuffer(chunk, np.uint8).reshape(h, w))
        proc.wait()
        log.seek(0)
        times = [float(t) for t in re.findall(rb"pts_time:([\d.]+)", log.read())]
    return list(zip(times, frames, strict=False))


def _templates(frames, specs, cell):
    found = []
    for spec in specs:
        _, frame = min(frames, key=lambda f: abs(f[0] - spec["at"]))
        w, h = spec["chars"] * cell[0], cell[1]
        x, y = spec["x"], spec["y"]
        found.append((frame[y : y + h, x : x + w] > INK).astype(np.float32))
    return found


def _matches(
    ink: np.ndarray, spectrum: np.ndarray, template: np.ndarray, kernel: np.ndarray
) -> list[tuple[int, int]]:
    """Top-left corners where `template`'s text shows in `ink`, through an FFT
    correlation (`spectrum` and `kernel` are their transforms); the window must not
    hold much more text than the template, so a dense area does not match."""
    th, tw = template.shape
    total = template.sum()
    overlap = np.fft.irfft2(spectrum * kernel, s=ink.shape)[th - 1 :, tw - 1 :]
    sums = np.pad(ink.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    window = sums[th:, tw:] - sums[:-th, tw:] - sums[th:, :-tw] + sums[:-th, :-tw]
    good = (overlap >= MIN_OVERLAP * total) & (window <= total / MIN_OVERLAP)
    found: list[tuple[int, int]] = []
    for y, x in sorted(zip(*np.nonzero(good), strict=True), key=lambda p: -overlap[p]):
        if all(abs(x - fx) > tw // 2 or abs(y - fy) > th // 2 for fy, fx in found):
            found.append((int(y), int(x)))
    return [(x, y) for y, x in found]


def find(recording: Path, cap: dict, size: tuple[int, int], cache: Path) -> list[Box]:
    redact = cap.get("redact")
    if not redact:
        return []
    key = hashlib.sha1(
        json.dumps([str(recording), recording.stat().st_mtime, redact]).encode()
    ).hexdigest()
    if cache.exists() and (stored := json.loads(cache.read_text())).get("key") == key:
        return [Box(**b) for b in stored["boxes"]]
    cell = redact["cell"]
    frames = _decode(recording, size)
    templates = [t for t in _templates(frames, redact["templates"], cell) if t.sum()]
    kernels = [np.fft.rfft2(t[::-1, ::-1], s=frames[0][1].shape) for t in templates]
    pad = redact.get("pad", 2)
    open_boxes: dict[tuple[int, int, int, int], float] = {}
    boxes: list[Box] = []
    previous, current = None, set()
    for i, (t, frame) in enumerate(frames):
        digest = hashlib.sha1(frame.tobytes()).digest()
        if digest != previous:
            ink = (frame > INK).astype(np.float32)
            spectrum = np.fft.rfft2(ink)
            current = set()
            for template, kernel in zip(templates, kernels, strict=True):
                th, tw = template.shape
                for x, y in _matches(ink, spectrum, template, kernel):
                    current.add((x - pad, y - pad, tw + 2 * pad, th + 2 * pad))
            previous = digest
        for gone in set(open_boxes) - current:
            boxes.append(Box(*gone, open_boxes.pop(gone), t))
        for new in current - set(open_boxes):
            open_boxes[new] = t
        if i == len(frames) - 1:
            end = t + 1
            boxes += [Box(*b, start, end) for b, start in open_boxes.items()]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"key": key, "boxes": [asdict(b) for b in boxes]}))
    return boxes


def merged(boxes: list[Box], gap: float = 0.05) -> list[Box]:
    """The same box back within `gap` seconds counts as one, so the blur does not
    blink."""
    out: list[Box] = []
    for box in sorted(boxes, key=lambda b: (b.x, b.y, b.w, b.h, b.start)):
        last = out[-1] if out else None
        same = last and (last.x, last.y, last.w, last.h) == (box.x, box.y, box.w, box.h)
        if last and same and box.start - last.end <= gap:
            out[-1] = Box(
                last.x, last.y, last.w, last.h, last.start, max(last.end, box.end)
            )
        else:
            out.append(box)
    return out
