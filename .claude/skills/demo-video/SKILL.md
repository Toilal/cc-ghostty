---
name: demo-video
description: "Edit a screen recording of the cc-ghostty demo into the README promo video (MP4 and GIF), or update that edit for a new take or a new feature. Use when the user gives a new recording of the demo, asks to (re)do the demo video's montage, to change its captions, highlights or speed, or to show a new feature in it: 'refais le montage', 'nouvelle capture de la démo', 'mets à jour la vidéo', 'ajoute un encadré sur…', 'redo the demo video'."
allowed-tools: ["Bash(python3 demo/video/build.py:*)", "Bash(python3 demo/video/measure.py:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Read", "Edit", "Write"]
---

# The demo video's montage

`demo/video/` turns a recording of the demo (step 1 of `demo/README.md`) into the
promo video: an intro card, the recording sped up where nothing happens, captions on
the right, orange frames with notes on what cc-ghostty does, an outro card.

- `build.py` — the look (cards, captions, notes, layout) and the ffmpeg pipeline.
- `capture.json` — everything tied to one take, in seconds and pixels **of the
  recording**; its keys are described in `demo/video/README.md`. A new take means a
  new `capture.json`, not a new `build.py`.
- `measure.py` — the measurements `capture.json` needs, read off the recording.

Run everything with `LC_ALL=C` (a French locale breaks ffmpeg's decimals) and Python
with Pillow and numpy; `ffmpeg` and the Ubuntu fonts (`fonts-ubuntu`) are needed.
- `redact.py` — finds personal text in every frame, for `build.py` to blur.

## 1. Find the take

`python3 demo/video/record.py demo/video/out/take.webm` records one by script (see
`demo/video/README.md`). Recordings by hand land in `~/Vidéos/Captures vidéo/`
(`Capture vidéo du <date>.mp4`): take the newest, unless the user names one. `ffprobe` it: the window size and the duration.

## 2. See what happens

```sh
python3 demo/video/build.py RECORDING --sheets --out OUT   # sheet_NN.png, 1 frame/s
python3 demo/video/measure.py RECORDING --out OUT          # edges, rows, tab changes
python3 demo/video/measure.py RECORDING --frames 23,33.5 --out OUT   # frames.png
```

Read the sheets to write down the story (prompt sent, Claude thinking, each tab, each
pane, long waits, the end), then `measure.py`'s output for the exact times:

- **title / tab bar changes**: each new tab, pane (a pane first shows as `Ghostty`,
  then `▶ NAME` once its command runs) and tab switch, to the frame. Screen
  recordings have a variable frame rate: use these times, never `frame / fps`.
- **edges** and its `crop` suggestion: the shadow is lopsided (wider left and top).
- **highlighted conversation rows**: the `/clear` row is the first band, the prompt the
  next. Each time they jump (the conversation scrolls), that is a new `clear_row`
  phase: `row_top` is the `/clear` band's top, `content_top` the prompt's, `until`
  the last time before the jump. Stop once `/clear` leaves the screen or tabs open.
- **input box lines**: `content_bottom` sits a few pixels above the highest first line
  (the input box is taller while the prompt is typed).

Get positions for frames and notes from `--frames` at full size. With the window
unchanged (800 px wide inside), the tab bar is y 62–97 and tabs share its width:
2 tabs → second at x 418–808, 3 tabs → third at 550–808, 4 tabs → first at 26–220,
fourth at 614–808; a pane on the right is `[418, 102, 815, 614]`. Re-measure when the
window size changes.

## 3. Write capture.json

- `redact`: **no personal data may show**: the home directory and user name
  (`/home/<user>/`), the folders above the demo (`~/projects/…/cc-ghostty/`), account
  names (`.claude-switch/accounts/<name>/`), emails. List each text once as a template:
  its length `chars`, a `what` that describes it without quoting it (the repository is
  public: never write the personal text itself, here or in a commit), a time `at` at
  which it shows on one line, and the top-left `x`, `y` of its first character (`cell` is a character's size, 10 × 21 here: cells start at x 19 +
  10 n). Crop a `--frames` image around it to place it to the pixel. Matching is by
  pixels, so a text in another color, or cut by a line wrap, needs its own template.
  Blur what makes a path personal, keep what tells the story (`demo/cc-ghostty/api`,
  `skills/cc-ghostty/bin/cc-ghostty`).
- `segments` (`start, end, speed`) cover the whole take in order: speed 1 when
  cc-ghostty acts (prompt sent, a tab or pane appearing, a tab switch), 2–2.5 while a
  pane starts, 4–6 while Claude thinks, up to 30 across a long idle wait. Aim at
  35–45 s between the cards.
- `captions`: 4 or 5, each starting where its step starts; English, short, about what
  the user gets (not how).
- `highlights`: one per thing cc-ghostty did, from when it appears to just before the
  next thing; the `chip` (note) sits below or inside the box, not over what it points
  at. Name the command or port in `note` when it helps (`python3 -m http.server 6006`).
- Keep the prompts and on-screen text in English.

## 4. Build and check

```sh
python3 demo/video/build.py RECORDING --out OUT
ffmpeg -v error -i OUT/cc-ghostty-demo.mp4 -vf "fps=1,scale=480:-1,drawtext=text='%{pts\:hms}':fontcolor=yellow:fontsize=20:box=1:boxcolor=black" OUT/t%02d.png
ffmpeg -v error -i OUT/t%02d.png -vf tile=5x8 -frames:v 1 OUT/check.png
```

Read `check.png` and look for: personal text left readable (check full-size frames
where commands and session headers show: `ffmpeg -ss T -i OUT/cc-ghostty-demo.mp4
-frames:v 1 frame.png`), the `/clear` row or a gap showing, a frame off its tab
or pane, a note covering what it explains, a caption out of step, a stretch too fast to
follow or too slow. Fix `capture.json`, rebuild.

## 5. Deliver

Copy `cc-ghostty-demo.mp4` and `.gif` next to the recording (replacing the previous
ones) and into `media/` of the `gh-pages` branch (a worktree under
`.claude/worktrees/gh-pages`): the site plays the MP4, the README shows the GIF from
there. Say how long it lasts and what it shows.
Commit `capture.json` (and `build.py` if the look changed) on `develop`, and the media
on `gh-pages`; never the recording or `out/`.

## Changing the look or the story

The cards' text (`FEATURES`, install lines), colors and layout are in `build.py`: keep
`FEATURES` in step with the README's features. The outro stays `OUTRO` seconds (14):
long enough to read every line; lengthen it with the text. When the demo itself changes, update
`demo/README.md`'s script and the captions together.
