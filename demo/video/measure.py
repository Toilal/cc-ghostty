"""Measure a new take of the demo for capture.json: window edges, the /clear row's
positions, when tabs and titles change, and full-size frames at chosen times.

    python3 measure.py RECORDING                  # everything but frames
    python3 measure.py RECORDING --frames 23,33.5 # those frames, tiled, to frames.png

Times are seconds of the recording, positions pixels of it (what capture.json takes).
"""

import argparse
import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

DARK = 200  # sum of RGB under which a pixel is the window, not the shadow
ROW_SHADE = (45, 70)  # mean grey of a highlighted conversation row (the prompts)


def frames(
    recording: Path, out: Path, vf: str, start: float = 0, length: float | None = None
):
    """Every frame (the recording's own times: screen recordings have a variable
    frame rate) through `vf`, with its time."""
    args = ["ffmpeg", "-v", "info", "-y", "-ss", str(start)]
    if length is not None:
        args += ["-t", str(length)]
    args += [
        "-i",
        str(recording),
        "-vf",
        f"{vf},showinfo",
        "-fps_mode",
        "passthrough",
        str(out / "%05d.png"),
    ]
    log = subprocess.run(args, capture_output=True, text=True, check=True).stderr
    times = [start + float(t) for t in re.findall(r"pts_time:([\d.]+)", log)]
    return list(zip(times, sorted(out.glob("*.png")), strict=False))


def grab(recording: Path, t: float, out: Path) -> Image.Image:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-ss",
            str(t),
            "-i",
            str(recording),
            "-frames:v",
            "1",
            str(out),
        ],
        check=True,
    )
    return Image.open(out).convert("RGB")


def edges(im: Image.Image) -> None:
    w, h = im.size
    x, y = w // 2, h // 2
    dark = lambda p: sum(p) < DARK  # noqa: E731
    left = next(i for i in range(w) if dark(im.getpixel((i, y))))
    right = w - 1 - next(i for i in range(w - 1, 0, -1) if dark(im.getpixel((i, y))))
    top = next(i for i in range(h) if dark(im.getpixel((x, i))))
    bottom = h - 1 - next(i for i in range(h - 1, 0, -1) if dark(im.getpixel((x, i))))
    print(
        f"size {w}x{h}; shadow before the window edge: left {left}, top {top}, "
        f"right {right}, bottom {bottom}"
    )
    print(
        f"  crop suggestion (edge and one pixel in, even size): "
        f"[{left + 2}, {top + 1}, {right + 2}, {bottom + 2}]"
    )


def separators(im: Image.Image, label: str) -> None:
    w, h = im.size
    rows = [
        y
        for y in range(h // 2, h - 20)
        if all(sum(im.getpixel((x, y))) / 3 > 80 for x in range(w // 3, w // 3 + 20))
    ]
    print(
        f"  {label}: input box lines at y {rows} (content_bottom: a few pixels above "
        "the highest first line)"
    )


def bands(column: Image.Image, offset: int) -> list[list[int]]:
    found: list[list[int]] = []
    for y in range(offset, offset + column.size[1]):
        if ROW_SHADE[0] < sum(column.getpixel((0, y - offset))) / 3 < ROW_SHADE[1]:
            if found and y == found[-1][1] + 1:
                found[-1][1] = y
            else:
                found.append([y, y])
    return found


def highlighted_rows(recording: Path, until: float, x: int, work: Path) -> None:
    print(f"highlighted conversation rows (x={x}), as they move (first {until:g} s):")
    print("  /clear is the first band, the prompt the next: row_top and content_top")
    top = 60
    prev = None
    for t, path in frames(recording, work, f"crop=2:500:{x}:{top}", length=until):
        found = bands(Image.open(path).convert("RGB"), top)
        if str(found) != prev:
            print(f"  {t:7.3f}  {found}")
            prev = str(found)


def title_changes(recording: Path, work: Path) -> None:
    print("title / tab bar changes (a new tab, a pane, a switch):")
    prev = None
    for t, path in frames(recording, work, "crop=500:60:180:17"):
        im = Image.open(path).convert("L").point(lambda v: 255 if v > 150 else 0)
        digest = hashlib.md5(im.tobytes()).hexdigest()[:6]
        if digest != prev:
            print(f"  {t:7.2f}  {digest}")
            prev = digest


def tile(recording: Path, times: list[float], work: Path, out: Path) -> None:
    for i, t in enumerate(times):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-ss",
                str(t),
                "-i",
                str(recording),
                "-frames:v",
                "1",
                "-vf",
                f"drawtext=text='{t:g}':fontcolor=yellow:fontsize=28:box=1:boxcolor=black",
                str(work / f"k{i:03d}.png"),
            ],
            check=True,
        )
    columns = min(3, len(times))
    rows = -(-len(times) // columns)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(work / "k%03d.png"),
            "-vf",
            f"tile={columns}x{rows}",
            "-frames:v",
            "1",
            str(out),
        ],
        check=True,
    )
    print(f"{out}: full-size frames at {times}, {columns} a row")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("--frames", help="comma-separated times: tile those frames")
    parser.add_argument(
        "--rows-until",
        type=float,
        default=30,
        help="seconds to follow the conversation rows (default 30)",
    )
    parser.add_argument(
        "--rows-x",
        type=int,
        default=780,
        help="column the rows are read in (default 780)",
    )
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.frames:
            times = [float(t) for t in args.frames.split(",")]
            tile(args.recording, times, work, args.out / "frames.png")
            return
        first = grab(args.recording, 1, work / "first.png")
        edges(first)
        separators(first, "at 1 s")
        later = grab(args.recording, args.rows_until / 2, work / "later.png")
        separators(later, f"at {args.rows_until / 2:g} s")
        for name in ("rows", "titles"):
            (work / name).mkdir()
        highlighted_rows(args.recording, args.rows_until, args.rows_x, work / "rows")
        title_changes(args.recording, work / "titles")


if __name__ == "__main__":
    main()
