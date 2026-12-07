"""Edits a screen recording of the demo into the promo video.

    python3 build.py RECORDING [--capture capture.json] [--out DIR]
    python3 build.py RECORDING --sheets      # timestamped contact sheets, to measure

Needs ffmpeg and Pillow. Everything tied to one recording (times, positions) lives in
capture.json; the look (cards, captions, notes) lives here.
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

import redact
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
FPS = 30
VIDEO_AT = (40, 62)
VIDEO_MAX = (820, 640)
RADIUS = 10
PANEL_X = 880
PANEL_W = W - PANEL_X - 40
PANEL_Y = 200
INTRO, OUTRO, CROSSFADE = 3.0, 14.0, 0.6
# Each scene opens on its slide, full screen, held long enough to read it
# (`reading_time`), which then moves to the panel as the recording comes in.
SLIDE_SCALE = 2.0
TRANSITION = 1.4
SCENE_FADE = 0.6
SCENE_REST = 2.5

UBUNTU = "/usr/share/fonts/truetype/ubuntu/Ubuntu[wdth,wght].ttf"
WEIGHTS = {"R": b"Regular", "M": b"Medium", "B": b"Bold"}
MONO = "/usr/share/fonts/truetype/ubuntu/UbuntuMono-R.ttf"
LABEL_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
# Ubuntu has no arrows: the keys' arrows are drawn in DejaVu.
ARROWS = "←→↑↓"
ARROW_FONTS = {
    "R": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "M": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "B": LABEL_FONT,
}
ORANGE = (217, 119, 87)
TEXT = (236, 236, 240)
MUTED = (160, 164, 176)
CODE_BG = (40, 43, 52)
DARK = (20, 20, 24)

FEATURES = [
    ("Tabs, panes & dev servers", "from one prompt, one tab per repository"),
    ("One repository, one session", "work on another repository goes to its tab"),
    ("Walk your sessions", "the one that needs you, one key away"),
    ("Know which one needs you", "its tab rings, or you are taken there once idle"),
    ("Pick up where you left off", "after a crash, the next morning or on Monday"),
]


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def probe(path: Path, entries: str) -> list[str]:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            entries,
            "-of",
            "csv=p=0",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.strip().split(",")


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    fnt = ImageFont.truetype(UBUNTU, size)
    fnt.set_variation_by_name(WEIGHTS[weight])
    fnt.weight = weight  # type: ignore[attr-defined]
    return fnt


def runs(text: str, fnt) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """`text` cut where its font changes: Ubuntu, DejaVu for the arrows."""
    arrows = ImageFont.truetype(ARROW_FONTS[getattr(fnt, "weight", "R")], fnt.size)
    out: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for char in text:
        f = arrows if char in ARROWS else fnt
        if out and out[-1][1] is f:
            out[-1] = (out[-1][0] + char, f)
        else:
            out.append((char, f))
    return out


def length(draw: ImageDraw.ImageDraw, text: str, fnt) -> float:
    return sum(draw.textlength(chunk, font=f) for chunk, f in runs(text, fnt))


def put(draw: ImageDraw.ImageDraw, xy, text: str, fnt, fill) -> None:
    """`text` at `xy` (its top left), each run on the same baseline."""
    x, y = xy
    baseline = y + fnt.getmetrics()[0]
    for chunk, f in runs(text, fnt):
        draw.text((x, baseline), chunk, font=f, fill=fill, anchor="ls")
        x += draw.textlength(chunk, font=f)


def margins(crop) -> tuple[int, int, int, int]:
    """`crop` as left, top, right, bottom: one number for all sides, or four."""
    return (crop,) * 4 if isinstance(crop, int) else tuple(crop)


class Layout:
    """Where the recording sits in the 1280×720 composition."""

    def __init__(self, width: int, height: int, crop) -> None:
        self.crop = margins(crop)
        left, top, right, bottom = self.crop
        inner_w, inner_h = width - left - right, height - top - bottom
        self.scale = min(1.0, VIDEO_MAX[0] / inner_w, VIDEO_MAX[1] / inner_h)
        self.w = int(inner_w * self.scale) // 2 * 2
        self.h = int(inner_h * self.scale) // 2 * 2
        self.x, self.y = VIDEO_AT

    @property
    def box(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.x + self.w, self.y + self.h

    def point(self, x: float, y: float) -> tuple[int, int]:
        """A point of the recording, in the composition."""
        return (
            int(self.x + (x - self.crop[0]) * self.scale),
            int(self.y + (y - self.crop[1]) * self.scale),
        )


# ---- stills -------------------------------------------------------------------------


def gradient() -> Image.Image:
    top, bottom = (24, 26, 33), (14, 15, 20)
    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        draw.line(
            [(0, y), (W, y)],
            fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)),
        )
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W - 520, -260, W + 260, 420), fill=70)
    img.paste(
        Image.new("RGB", (W, H), ORANGE),
        (0, 0),
        glow.filter(ImageFilter.GaussianBlur(120)),
    )
    return img


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if length(draw, trial, fnt) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return [*lines, line]


def shadow(layout: Layout) -> Image.Image:
    """The recording's drop shadow, alone."""
    alpha = Image.new("L", (W, H), 0)
    x0, y0, x1, y1 = layout.box
    ImageDraw.Draw(alpha).rounded_rectangle(
        (x0 + 6, y0 + 14, x1 + 6, y1 + 14), 14, fill=160
    )
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.putalpha(alpha.filter(ImageFilter.GaussianBlur(18)))
    return img


def header() -> Image.Image:
    """The panel's header, alone."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text((PANEL_X, 62), "cc-tty", font=font("B", 34), fill=TEXT)
    draw.text(
        (PANEL_X, 104), "Claude Code × your terminal", font=font("R", 19), fill=ORANGE
    )
    return img


def background(layout: Layout) -> Image.Image:
    img = gradient().convert("RGBA")
    img.alpha_composite(shadow(layout))
    img.alpha_composite(header())
    return img.convert("RGB")


def mask(layout: Layout) -> Image.Image:
    img = Image.new("L", (layout.w, layout.h), 0)
    ImageDraw.Draw(img).rounded_rectangle(
        (0, 0, layout.w - 1, layout.h - 1), RADIUS, fill=255
    )
    return img


def caption(
    step: int, total: int, title: str, body: str, scale: float = 1.0
) -> Image.Image:
    """A scene's slide, the panel's size times `scale`: its lines break where the
    panel's do, so that it shrinks into the panel."""
    measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    titles = wrap(measure, title, font("B", 34), PANEL_W)
    bodies = wrap(measure, body, font("R", 21), PANEL_W)
    height = 34 + 42 * len(titles) + 34 + 30 * len(bodies)

    def s(value: float) -> int:
        return round(value * scale)

    img = Image.new("RGBA", (s(PANEL_W + 40), s(height + 12)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text((0, 0), f"{step} / {total}", font=font("M", s(18)), fill=ORANGE)
    y = 34
    for line in titles:
        draw.text((0, s(y)), line, font=font("B", s(34)), fill=TEXT)
        y += 42
    draw.rectangle((0, s(y + 10), s(56), s(y + 14)), fill=ORANGE)
    y += 34
    for line in bodies:
        put(draw, (0, s(y)), line, font("R", s(21)), MUTED)
        y += 30
    return img


def reading_time(title: str, body: str) -> float:
    """How long a slide stays full screen: enough to read it at ease."""
    words = len(f"{title} {body}".split())
    return round(min(5.5, max(3.5, 1.5 + 0.25 * words)), 2)


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


def faded(img: Image.Image, alpha: float) -> Image.Image:
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda a: int(a * alpha)))
    return out


def slide_position(slide: Image.Image) -> tuple[int, int]:
    """Where the full-screen slide sits: centered, a little above the middle."""
    return (W - slide.width) // 2, int((H - slide.height) * 0.45)


def scene_opening(
    big: Image.Image, small: Image.Image, first: Image.Image, layout: Layout, out: Path
) -> int:
    """The frames taking the full-screen slide `big` to the panel (`small`) as the
    recording's window comes in from the left, ending on `first`, the scene's first
    frame. Written as out/NNN.png; returns their number."""
    base = gradient().convert("RGBA")
    shade, top = shadow(layout), header()
    window = first.crop(layout.box).convert("RGBA")
    window.putalpha(mask(layout))
    start, end = slide_position(big), (PANEL_X, PANEL_Y)
    frames = round(TRANSITION * FPS)
    for i in range(1, frames):
        t = i / frames
        move, come, show = ease(t / 0.65), ease_out((t - 0.4) / 0.6), (t - 0.55) / 0.45
        frame = base.copy()
        frame.alpha_composite(faded(top, min(1.0, max(0.0, show))))
        dx = round(-240 * (1 - come))
        frame.alpha_composite(faded(shade, come), (dx, 0))
        frame.alpha_composite(faded(window, come), (layout.x + dx, layout.y))
        zoom = (SLIDE_SCALE + (1 - SLIDE_SCALE) * move) / SLIDE_SCALE
        size = (round(big.width * zoom), round(big.height * zoom))
        slide = big.resize(size, Image.Resampling.LANCZOS)
        at = tuple(round(a + (b - a) * move) for a, b in zip(start, end, strict=True))
        frame.alpha_composite(slide, at)
        frame.convert("RGB").save(out / f"{i:03d}.png")
    first.convert("RGB").save(out / f"{frames:03d}.png")
    return frames


def highlight(layout: Layout, box, label: str, note: str, chip_at) -> Image.Image:
    """An orange frame around part of the recording, with a short note."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x0, y0 = layout.point(box[0], box[1])
    x1, y1 = layout.point(box[2], box[3])
    bx0, by0, bx1, by1 = layout.box
    x0, y0, x1, y1 = (
        max(x0, bx0 + 2),
        max(y0, by0 + 2),
        min(x1, bx1 - 2),
        min(y1, by1 - 2),
    )
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle(
        (x0, y0, x1, y1), 8, outline=(*ORANGE, 200), width=8
    )
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(6)))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((x0, y0, x1, y1), 8, outline=(*ORANGE, 255), width=3)
    title, body = font("B", 19), font("R", 15)
    w = (
        int(
            max(
                length(draw, label, title),
                length(draw, note, body) if note else 0,
            )
        )
        + 28
    )
    h = 62 if note else 36
    cx, cy = layout.point(*chip_at)
    cx = min(cx, bx1 - 8 - w)
    draw.rounded_rectangle(
        (cx + 3, cy + 4, cx + w + 3, cy + h + 4), 10, fill=(0, 0, 0, 110)
    )
    draw.rounded_rectangle((cx, cy, cx + w, cy + h), 10, fill=(*ORANGE, 245))
    put(draw, (cx + 14, cy + 7), label, title, DARK)
    if note:
        put(draw, (cx + 14, cy + 34), note, body, (45, 30, 25))
    return img


def centered(draw, y: int, text: str, fnt, fill) -> None:
    draw.text(((W - draw.textlength(text, font=fnt)) / 2, y), text, font=fnt, fill=fill)


def intro() -> Image.Image:
    img = gradient()
    draw = ImageDraw.Draw(img)
    centered(draw, 250, "cc-tty", font("B", 92), TEXT)
    centered(
        draw,
        372,
        "Your Claude Code sessions, at home in your terminal",
        font("R", 32),
        ORANGE,
    )
    centered(
        draw,
        430,
        "Every session one key away",
        font("R", 24),
        MUTED,
    )
    return img


def outro() -> Image.Image:
    img = gradient()
    draw = ImageDraw.Draw(img)
    draw.text((110, 84), "cc-tty", font=font("B", 64), fill=TEXT)
    draw.text(
        (112, 166),
        "Claude Code × your terminal · Ghostty on Linux & macOS",
        font=font("R", 26),
        fill=ORANGE,
    )
    y = 236
    for title, body in FEATURES:
        draw.ellipse((112, y + 11, 124, y + 23), fill=ORANGE)
        draw.text((144, y), title, font=font("B", 27), fill=TEXT)
        draw.text((144, y + 34), body, font=font("R", 21), fill=MUTED)
        y += 76
    x0, y0 = 720, 270
    mono = ImageFont.truetype(MONO, 20)
    draw.text((x0, y0 - 44), "Install in Claude Code", font=font("M", 22), fill=TEXT)
    draw.rounded_rectangle((x0, y0, W - 70, y0 + 112), 12, fill=CODE_BG)
    draw.text(
        (x0 + 24, y0 + 26),
        "/plugin marketplace add Toilal/cc-tty",
        font=mono,
        fill=TEXT,
    )
    draw.text((x0 + 24, y0 + 64), "/plugin install cc-tty@cc-tty", font=mono, fill=TEXT)
    draw.text(
        (x0, y0 + 140), "github.com/Toilal/cc-tty", font=font("M", 24), fill=ORANGE
    )
    return img


# ---- timeline -----------------------------------------------------------------------


def edited_time(segments, src: float) -> float:
    """Time in the edited recording of a moment of the original one."""
    out = 0.0
    for start, end, speed in segments:
        if src <= start:
            break
        out += (min(src, end) - start) / speed
    return out


def retime(segments) -> str:
    """The time of a frame in the edited recording, as an ffmpeg expression of its
    time `T` in the original one: one pass, whatever the number of segments (a split
    per segment would hold every frame of a long take until its turn)."""
    return "+".join(
        f"clip(T-{start},0,{end - start})/{speed}" for start, end, speed in segments
    )


def redaction(boxes: list[redact.Box], size: tuple[int, int]) -> tuple[str, str]:
    """Filters blurring each box while it is on screen; with the label of their
    output."""
    if not boxes:
        return "", "[0:v]"
    w, h = size
    graph = (
        "[0:v]format=gbrp,split=2[r0][full];[full]gblur=sigma=8:steps=3,"
        f"split={len(boxes)}" + "".join(f"[b{i}]" for i in range(len(boxes))) + ";"
    )
    for i, box in enumerate(boxes):
        x, y = max(box.x, 0), max(box.y, 0)
        bw, bh = min(box.w, w - x), min(box.h, h - y)
        on = f"enable='between(t,{box.start},{box.end})'"
        graph += (
            f"[b{i}]crop={bw}:{bh}:{x}:{y}[k{i}];"
            f"[r{i}][k{i}]overlay={x}:{y}:{on}[r{i + 1}];"
        )
    return graph, f"[r{len(boxes)}]"


def clear_row(clear: dict, width: int, source: str) -> str:
    """Filters hiding a conversation row: the rows below it moved up over it, one
    placement per scroll position of the conversation (`phases`)."""
    phases = clear["phases"]
    bottom = clear["content_bottom"]
    graph = (
        f"{source}split={len(phases) + 1}[c0]"
        + "".join(f"[m{i}]" for i in range(len(phases)))
        + ";"
    )
    for i, phase in enumerate(phases):
        on = f"enable='between(t,{phase['from']},{phase['until']})'"
        row, content = phase["row_top"], phase["content_top"]
        graph += (
            f"[m{i}]crop={width}:{bottom - content}:0:{content}[moved{i}];"
            f"[c{i}]drawbox=x=0:y={row}:w={width}:h={bottom - row}"
            f":color={clear['background']}:t=fill:{on}[cleared{i}];"
            f"[cleared{i}][moved{i}]overlay=0:{row}:{on}[c{i + 1}];"
        )
    return graph + f"[c{len(phases)}]"


def wipes(found: list[dict]) -> str:
    """Filters painting each box with its background while it shows."""
    return "".join(
        f"drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color={f['background']}"
        f":t=fill:enable='between(t,{f['from']},{f['until']})',"
        for f in found
        for x0, y0, x1, y1 in [f["box"]]
    )


def edit_recording(recording: Path, cap: dict, layout: Layout, out: Path) -> float:
    """The recording cut, sped up, cleaned (personal text and the /clear row
    hidden) and its last frame held."""
    left, top, right, bottom = layout.crop
    w, h = (int(v) for v in probe(recording, "stream=width,height"))
    boxes = redact.merged(
        redact.find(recording, cap, (w, h), out.parent / "redact.json")
    )
    graph, source = redaction(boxes, (w, h))
    graph += clear_row(cap["clear_row"], w, source) if "clear_row" in cap else source
    graph += wipes(cap.get("wipes", []))
    graph += (
        f"crop={w - left - right}:{h - top - bottom}:{left}:{top},fps={FPS},format=gbrp"
    )
    if blur := cap.get("blur"):
        bx, by, bw, bh = blur[0] - left, blur[1] - top, blur[2], blur[3]
        graph += (
            f",split=2[base][blur];[blur]crop={bw}:{bh}:{bx}:{by},gblur=sigma=7:steps=3[b];"
            f"[base][b]overlay={bx}:{by}"
        )
    segments = cap["segments"]
    first, last = segments[0][0], segments[-1][1]
    graph += (
        f",select='between(t,{first},{last})',setpts='({retime(segments)})/TB'"
        f",fps={FPS},scale={layout.w}:{layout.h}:flags=lanczos,"
        f"tpad=stop_mode=clone:stop_duration={cap.get('hold_last_frame', 2.5)}[out]"
    )
    ffmpeg(
        "-i",
        str(recording),
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-preset",
        "slow",
        "-pix_fmt",
        "yuv420p",
        str(out),
    )
    return float(probe(out, "format=duration")[0])


def compose(
    main: Path, length: float, overlays, layout: Layout, assets: Path, out: Path
) -> None:
    """The edited recording on the background, captions and notes fading in and
    out."""
    inputs = [
        "-loop",
        "1",
        "-t",
        f"{length}",
        "-i",
        str(assets / "bg.png"),
        "-i",
        str(main),
        "-loop",
        "1",
        "-t",
        f"{length}",
        "-i",
        str(assets / "mask.png"),
    ]
    graph = (
        "[1:v]format=rgba[mv];[2:v]format=gray[mk];[mv][mk]alphamerge[rounded];"
        f"[0:v][rounded]overlay={layout.x}:{layout.y}:shortest=1[c0];"
    )
    last = "c0"
    for n, (image, x, y, start, end, fade) in enumerate(overlays, start=3):
        inputs += ["-loop", "1", "-t", f"{length}", "-i", str(image)]
        fades = (
            f",fade=in:st={start:.3f}:d={fade}:alpha=1"
            f",fade=out:st={end - fade:.3f}:d={fade}:alpha=1"
            if fade
            else ""
        )
        graph += (
            f"[{n}:v]format=rgba{fades}[k{n}];"
            f"[{last}][k{n}]overlay={x}:{y}"
            f":enable='between(t,{start:.3f},{end - 0.001:.3f})'[c{n}];"
        )
        last = f"c{n}"
    graph += f"[{last}]fps={FPS},format=yuv420p[out]"
    ffmpeg(
        *inputs,
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-t",
        f"{length}",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-preset",
        "slow",
        str(out),
    )


def frame_at(video: Path, at: float, out: Path) -> Image.Image:
    ffmpeg("-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", str(out))
    return Image.open(out).convert("RGB")


def opening(
    slide: Image.Image, hold: float, frames: Path, count: int, out: Path
) -> float:
    """A scene's opening: its slide held full screen, then the frames taking it to
    the panel. Returns its length."""
    still = frames / "slide.png"
    background_ = gradient().convert("RGBA")
    background_.alpha_composite(slide, slide_position(slide))
    background_.convert("RGB").save(still)
    ffmpeg(
        "-loop", "1", "-framerate", f"{FPS}", "-t", f"{hold}", "-i", str(still),
        "-framerate", f"{FPS}", "-i", str(frames / "%03d.png"),
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1[out]", "-map", "[out]",
        "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p",
        str(out),
    )  # fmt: skip
    return hold + count / FPS


def assemble(
    comp: Path, scenes: list[tuple[Path, float, float, float]], out: Path
) -> float:
    """Each scene's opening, then its part of the composition (`start`, `end`) held
    on its last frame for `SCENE_REST`, so its last action settles before the next
    slide, the scenes cross-faded into one another. Returns the length."""
    inputs, graph = ["-i", str(comp)], f"[0:v]split={len(scenes)}"
    graph += "".join(f"[part{i}]" for i in range(len(scenes))) + ";"
    lengths = []
    for i, (clip, clip_length, start, end) in enumerate(scenes):
        inputs += ["-i", str(clip)]
        rest = SCENE_REST if i < len(scenes) - 1 else 0.0
        graph += (
            f"[part{i}]trim=start={start:.4f}:end={end:.4f},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration={rest},"
            f"fps={FPS},format=yuv420p,settb=1/{FPS}[body{i}];"
            f"[{i + 1}:v]fps={FPS},format=yuv420p,settb=1/{FPS}[open{i}];"
            f"[open{i}][body{i}]concat=n=2:v=1[scene{i}];"
        )
        lengths.append(clip_length + end - start + rest)
    last, total = "scene0", lengths[0]
    for i in range(1, len(scenes)):
        graph += (
            f"[{last}][scene{i}]xfade=transition=fade:duration={SCENE_FADE}"
            f":offset={total - SCENE_FADE:.4f}[joined{i}];"
        )
        last, total = f"joined{i}", total + lengths[i] - SCENE_FADE
    graph += f"[{last}]format=yuv420p[out]"
    ffmpeg(
        *inputs, "-filter_complex", graph, "-map", "[out]", "-c:v", "libx264",
        "-crf", "14", "-preset", "slow", str(out),
    )  # fmt: skip
    return total


def bookend(comp: Path, length: float, assets: Path, out: Path) -> None:
    """Intro and outro cards, cross-faded with the composition."""
    graph = (
        f"[0:v]format=yuv420p,fade=in:st=0:d=0.5,settb=1/{FPS}[i];"
        f"[1:v]format=yuv420p,settb=1/{FPS}[m];"
        f"[2:v]format=yuv420p,settb=1/{FPS},fade=out:st={OUTRO - 0.6}:d=0.6[o];"
        f"[i][m]xfade=transition=fade:duration={CROSSFADE}"
        f":offset={INTRO - CROSSFADE}[im];"
        f"[im][o]xfade=transition=fade:duration={CROSSFADE}"
        f":offset={INTRO + length - 2 * CROSSFADE:.3f},format=yuv420p[out]"
    )
    ffmpeg(
        "-loop",
        "1",
        "-t",
        f"{INTRO}",
        "-framerate",
        f"{FPS}",
        "-i",
        str(assets / "intro.png"),
        "-i",
        str(comp),
        "-loop",
        "1",
        "-t",
        f"{OUTRO}",
        "-framerate",
        f"{FPS}",
        "-i",
        str(assets / "outro.png"),
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-r",
        f"{FPS}",
        "-c:v",
        "libx264",
        "-crf",
        "20",
        "-preset",
        "slow",
        "-movflags",
        "+faststart",
        str(out),
    )


def gif(video: Path, out: Path) -> None:
    """Under 10 MB: GitHub's image proxy shows no larger image in the README."""
    ffmpeg(
        "-i",
        str(video),
        "-vf",
        "fps=8,scale=800:-1:flags=lanczos,split[a][b];"
        "[a]palettegen=max_colors=80:stats_mode=diff[p];"
        "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle",
        str(out),
    )


def sheets(recording: Path, out: Path) -> None:
    """Contact sheets, one frame a second, stamped with the time: to measure a new
    take."""
    ffmpeg(
        "-i",
        str(recording),
        "-vf",
        f"fps=1,scale=400:-1,drawtext=fontfile={LABEL_FONT}:text='%{{pts\\:flt}}'"
        ":x=5:y=5:fontsize=18:fontcolor=yellow:box=1:boxcolor=black,tile=4x4",
        str(out / "sheet_%02d.png"),
    )
    print(f"Contact sheets in {out}; frame N of sheet K is second (K-1)*16+N-1.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recording", type=Path)
    here = Path(__file__).resolve().parent
    parser.add_argument("--capture", type=Path, default=here / "capture.json")
    parser.add_argument("--out", type=Path, default=here / "out")
    parser.add_argument(
        "--sheets", action="store_true", help="only make contact sheets"
    )
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.sheets:
        sheets(args.recording, out)
        return

    cap = json.loads(args.capture.read_text())
    w, h = (int(v) for v in probe(args.recording, "stream=width,height"))
    layout = Layout(w, h, cap["crop"])
    assets = out / "assets"
    assets.mkdir(exist_ok=True)

    background(layout).save(assets / "bg.png")
    mask(layout).save(assets / "mask.png")
    intro().save(assets / "intro.png")
    outro().save(assets / "outro.png")

    length = edit_recording(args.recording, cap, layout, out / "main.mp4")
    segments = cap["segments"]
    at = lambda src: edited_time(segments, src)  # noqa: E731

    def frame(t: float) -> float:
        return round(t * FPS) / FPS

    overlays = []
    captions = cap["captions"]
    starts = [0.0] + [frame(at(c["from"])) for c in captions[1:]]
    ends = [*starts[1:], length]
    for i, c in enumerate(captions):
        image = assets / f"caption{i + 1}.png"
        caption(i + 1, len(captions), c["title"], c["body"]).save(image)
        overlays.append((image, PANEL_X, PANEL_Y, starts[i], ends[i], 0))
    for i, hl in enumerate(cap.get("highlights", [])):
        image = assets / f"highlight{i + 1}.png"
        highlight(layout, hl["box"], hl["label"], hl.get("note", ""), hl["chip"]).save(
            image
        )
        overlays.append(
            (image, 0, 0, at(hl["from"]), at(hl["to"]), hl.get("fade", 0.2))
        )

    compose(out / "main.mp4", length, overlays, layout, assets, out / "comp.mp4")
    scenes = []
    for i, c in enumerate(captions):
        frames = assets / f"scene{i + 1}"
        shutil.rmtree(frames, ignore_errors=True)
        frames.mkdir()
        first = frame_at(out / "comp.mp4", starts[i], frames / "first.png")
        args_ = (i + 1, len(captions), c["title"], c["body"])
        big = caption(*args_, scale=SLIDE_SCALE)
        count = scene_opening(big, caption(*args_), first, layout, frames)
        clip = frames / "opening.mp4"
        clip_length = opening(
            big, reading_time(c["title"], c["body"]), frames, count, clip
        )
        scenes.append((clip, clip_length, starts[i], ends[i]))
    length = assemble(out / "comp.mp4", scenes, out / "scenes.mp4")
    video, animation = out / "cc-tty-demo.mp4", out / "cc-tty-demo.gif"
    bookend(out / "scenes.mp4", length, assets, video)
    gif(video, animation)
    print(f"{video} ({float(probe(video, 'format=duration')[0]):.1f} s)\n{animation}")


if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is needed")
    main()
