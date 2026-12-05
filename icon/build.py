"""Draws the plugin's icon: a terminal window with its tabs, and a prompt the resume
arrow comes back around.

    uv run --with pillow python icon/build.py [--out PATH]

It writes `.claude-plugin/icon.png` of the cc-ghostty checkout: `CC_GHOSTTY_PLUGIN`,
else the main worktree of this repository, where `develop` is checked out.
"""

import argparse
import math
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = 1024
SCALE = 4  # drawn larger, then downsampled: smooth edges
ORANGE = (217, 119, 87)
TEXT = (236, 236, 240)
MUTED = (160, 164, 176)
CODE_BG = (40, 43, 52)
DARK = (20, 20, 24)
MONO_BOLD = "/usr/share/fonts/truetype/ubuntu/UbuntuMono-B.ttf"


def plugin_checkout() -> Path:
    if path := os.environ.get("CC_GHOSTTY_PLUGIN"):
        return Path(path).resolve()
    common = subprocess.run(
        ["git", "-C", str(Path(__file__).parent), "rev-parse",
         "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    return Path(common).parent


ROOT = plugin_checkout()


def gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]):
    image = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(image)
    for y in range(size):
        t = y / (size - 1)
        draw.line(
            [(0, y), (size, y)],
            fill=tuple(
                round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)
            ),
        )
    return image


def resume_arrow(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, w: float):
    start, end = 40, 320  # degrees, clockwise from 3 o'clock; the gap faces right
    draw.arc([cx - r, cy - r, cx + r, cy + r], start, end, fill=ORANGE, width=int(w))
    # Arrowhead at the arc's end, pointing along the clockwise direction.
    a = math.radians(end)
    tip_x, tip_y = cx + r * math.cos(a), cy + r * math.sin(a)
    tangent = a + math.pi / 2
    normal = a
    head = w * 1.6
    forward = (math.cos(tangent), math.sin(tangent))
    outward = (math.cos(normal), math.sin(normal))
    draw.polygon(
        [
            (tip_x + forward[0] * head, tip_y + forward[1] * head),
            (tip_x + outward[0] * head, tip_y + outward[1] * head),
            (tip_x - outward[0] * head, tip_y - outward[1] * head),
        ],
        fill=ORANGE,
    )


def build(out: Path) -> None:
    s = SIZE * SCALE
    u = s / 1024  # one unit of the 1024 px design

    canvas = gradient(s, CODE_BG, DARK).convert("RGBA")
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s, s], radius=int(220 * u), fill=255)
    canvas.putalpha(mask)
    draw = ImageDraw.Draw(canvas)

    # The window.
    x0, y0, x1, y1 = 150 * u, 210 * u, 874 * u, 830 * u
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=int(56 * u),
        fill=DARK,
        outline=MUTED,
        width=int(14 * u),
    )
    # Its tabs: the first, active, in orange.
    tab_y0, tab_y1 = y0 + 44 * u, y0 + 104 * u
    tab_w, gap = 168 * u, 22 * u
    for i in range(3):
        tx0 = x0 + 52 * u + i * (tab_w + gap)
        box = [tx0, tab_y0, tx0 + tab_w, tab_y1]
        if i == 0:
            draw.rounded_rectangle(box, radius=int(18 * u), fill=ORANGE)
        else:
            draw.rounded_rectangle(
                box, radius=int(18 * u), outline=MUTED, width=int(10 * u)
            )
    draw.line(
        [(x0 + 7 * u, tab_y1 + 36 * u), (x1 - 7 * u, tab_y1 + 36 * u)],
        fill=MUTED,
        width=int(10 * u),
    )

    # The prompt, and the arrow bringing it back.
    cx, cy = (x0 + x1) / 2, (tab_y1 + 36 * u + y1) / 2 + 6 * u
    resume_arrow(draw, cx, cy, 200 * u, 42 * u)
    prompt = ImageFont.truetype(MONO_BOLD, int(150 * u))
    draw.text((cx - 6 * u, cy + 4 * u), ">_", font=prompt, fill=TEXT, anchor="mm")

    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.resize((SIZE, SIZE), Image.LANCZOS).save(out, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / ".claude-plugin/icon.png")
    build(parser.parse_args().out)


if __name__ == "__main__":
    main()
