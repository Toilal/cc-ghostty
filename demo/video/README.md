# Promo video

Turns a screen recording of the demo (step 1 of `../README.md`: one prompt opens a tab
per project, each starting its dev server in a pane) into the README video: intro card,
the recording sped up where nothing happens, captions on the right, orange frames and
notes on what cc-ghostty does, and an outro card with the features and the install.

```sh
python3 build.py RECORDING            # -> out/cc-ghostty-demo.mp4 and .gif
python3 build.py RECORDING --sheets   # -> out/sheet_NN.png, one frame a second, timed
```

Needs `ffmpeg`, Pillow, numpy and the Ubuntu fonts (`fonts-ubuntu`).

## Recording a take

```sh
python3 record.py out/take.mp4   # the system Python: it needs PyGObject
```

`record.py` plays the take by script and records it, with nothing to do by hand and
nothing shown on the desktop: in the main session (`cc-ghostty`), the prompt of step 1
of `../README.md` opens a tab per project, each with its dev server in a pane on the
right, and the take ends on Claude's summary, back on the main tab.

- A GNOME Shell of its own runs headless, on a private session bus, with a virtual
  monitor (`--size`). Ghostty runs in it as on a desktop, one instance owning its
  D-Bus name, and opens its window at its default size (800x600). Mutter's
  RemoteDesktop API types the prompt; its ScreenCast API streams that window through
  PipeWire to GStreamer, and ffmpeg crops the take to the window (H.264, MP4).
- Claude runs on a claude-switch profile of its own (`--profile`, `cc-ghostty-demo`),
  checked with `claude-acc doctor` first: a missing profile is added (`claude-acc
  add`), a signed-out one signed in again (`claude-acc login`), in the terminal.
  `record.py` marks its onboarding done, trusts the workspace and links cc-ghostty
  from this repository into it.
- Under a HOME of its own (`/tmp/cc-ghostty-demo`, so the paths Claude shows are not
  the user's), the workspace is built anew in `~/cc-ghostty` (`../setup.sh`), out of
  this repository: the main session is named `cc-ghostty` and sees neither this
  repository's CLAUDE.md nor its branch, and the user's sessions, which would show on
  the band and take the demo's names, stay out of sight.
- Each step waits on what cc-ghostty records of the sessions (`cc-ghostty ps --json`:
  started, named, working, done), not on fixed delays.

It needs `gnome-shell`, `ghostty`, `gst-launch-1.0` with `pipewiresrc` and `vp8enc`,
`ffmpeg` with `libx264`, `dbus-run-session`, and claude-switch.

## A new take

By hand, record only the Ghostty window (GNOME: Print, video, window or area).
Everything tied to the recording lives in `capture.json`, in seconds and pixels of the
recording; measure them on a new take with `--sheets` and `measure.py` (window
edges, the `/clear` row as the conversation scrolls, when tabs and titles change, `--frames T1,T2` for
full-size frames). The `demo-video` skill (`.claude/skills/`) walks through it:

| Key | What |
| --- | --- |
| `crop` | pixels cut on each side (one number, or `left, top, right, bottom`): the shadow, the window's light edge and corners |
| `clear_row` | a `/clear` to hide: where the conversation ends (`content_bottom`, above the input box) and, for each scroll position (`phases`: `from`, `until`), the row's top and the top of the conversation below it; remove the key when there is none |
| `redact` | personal text to blur wherever it shows (paths, user and account names): `cell` is a character's `width, height`; each template gives its length (`chars`), what it is (`what`, never the text itself: it would land in the repository) and where it shows once (`at` a time, top-left `x`, `y` of its first character). `redact.py` finds every occurrence, frame by frame (cached in `out/redact.json`) |
| `blur` | `x, y, width, height` to blur for the whole take, e.g. an account email in Claude's status line; optional |
| `segments` | `start, end, speed`: 1 when cc-ghostty acts (prompt, new tab, new pane), 4 to 6 while waiting |
| `captions` | when each caption on the right starts |
| `highlights` | when a frame shows (`from`, `to`), around what (`box`: x0, y0, x1, y1), its note and where (`chip`) |
| `hold_last_frame` | seconds the last frame stays before the outro |

The cards' text (intro, features, install) and the look are in `build.py`.

The site (branch `gh-pages`, https://toilal.github.io/cc-ghostty/) plays
`media/cc-ghostty-demo.mp4`, and the README shows its `media/cc-ghostty-demo.gif`: copy
both into `media/` on that branch after a new build.
