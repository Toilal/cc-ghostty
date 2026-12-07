# Promo video

Turns a take of the demo into the README video: intro card, then one scene per
caption (the caption full screen, then moving to the right as the take comes in, sped
up where nothing happens, with orange frames and notes on what cc-tty does, and a
short rest on its last frame), and an outro card with the features and the install. Recorded, planned and
edited by script, with nothing to do by hand:

```sh
python3 record.py out/take.mp4      # the system Python: it needs PyGObject
python3 plan.py out/take.mp4        # -> capture.json, from the take's marks
python3 build.py out/take.mp4       # -> out/cc-tty-demo.mp4 and .gif
python3 build.py out/take.mp4 --sheets   # -> out/sheet_NN.png, one frame a second
```

Run them with `LC_ALL=C` (ffmpeg's decimals), `plan.py` and `build.py` with Pillow
and numpy (`uv run --with pillow --with numpy python …`); `build.py` needs `ffmpeg`
and the Ubuntu and DejaVu fonts.

## Recording a take

`record.py` plays the script of `../README.md` (five scenes, about two minutes) and
records it, nothing shown on the desktop:

- A GNOME Shell of its own runs headless, on a private session bus, with a virtual
  monitor (`--size`), banners off. Ghostty runs in it as on a desktop, one instance
  owning its D-Bus name, at a fixed size (100 columns, 30 rows: a session and its dev
  server side by side). Mutter's RemoteDesktop API types the prompts and the keys;
  its ScreenCast API streams the monitor through PipeWire to GStreamer (JPEG frames
  in Matroska: fast enough to keep up), and ffmpeg crops the take to the window,
  found on its last frame (H.264, MP4).
- Claude runs on a claude-switch profile of its own (`--profile`, `cc-tty-demo`),
  checked with `claude-acc doctor` first: a missing profile is added (`claude-acc
  add`), a signed-out one signed in again (`claude-acc login`), in the terminal.
  `record.py` marks its onboarding done, trusts the workspace, links cc-tty from
  this repository into it, sets cc-tty's options to their defaults and turns off
  what is not the demo: tips, prompt suggestions, Claude Code's built-in extras (the
  example prompt, promotions, the progress bar), the auto-updater and surveys.
- Under a HOME of its own (`/dev/shm/cc-tty-demo`: the paths Claude shows are not
  the user's, and out of the temporary directories, whose repositories cc-tty
  never hands over), the workspace is built anew in `~/cc-tty` (`../setup.sh`):
  the main session is named `cc-tty` and sees neither this repository's CLAUDE.md
  nor its branch, and the user's sessions stay off the band.
- Each step waits on what the sessions do (the window's title, which names the tab
  shown; `cc-tty ps --json`: working, waiting, done), not on fixed delays. Each
  key, prompt and change is marked, timed, in `out/take.marks.json`, kept even when
  the take fails.
- Claude Code warns in the prompt's footer once the account has used most of its
  weekly or 5-hour limit: record with the limits fresh.

- The private bus starts with the demo's HOME and a runtime directory of its own
  (`/dev/shm/cc-tty-demo/.run`), and no `DISPLAY`: the services it starts on
  demand (dconf, the accessibility bus, gvfs, portals…) inherit them, so none writes
  the user's settings or takes the desktop's sockets. Before and after a take,
  `record.py` stops every process whose HOME is the demo's or that sits on its bus;
  `python3 record.py --stop` does only that, after a take killed or crashed.

It needs `gnome-shell`, `ghostty`, `gst-launch-1.0` with `pipewiresrc` and `jpegenc`,
`ffmpeg` with `libx264`, `dbus-run-session`, and claude-switch.

## Planning the edit

`plan.py` writes `capture.json` from the marks: speed 1 around each key, prompt and
answer, typing ×3, Claude's work squeezed to a second or two, a caption per scene, a
frame on each new tab, on the hand-over's question, on the band at each key (found on
the frames: the session's pane, its prompt box, the right-aligned rows below it), on
the question waiting and on the end. It first finds how far the marks run ahead of
the take, matching the title changes the marks give with those of the window's title
bar.

Its keys, which a take recorded by hand needs written by hand (`measure.py` and
`--sheets` help; the `demo-video` skill walks through it):

| Key | What |
| --- | --- |
| `crop` | pixels cut on each side (one number, or `left, top, right, bottom`): the shadow, the window's light edge and corners |
| `clear_row` | a `/clear` to hide: where the conversation ends (`content_bottom`, above the input box) and, for each scroll position (`phases`: `from`, `until`), the row's top and the top of the conversation below it; remove the key when there is none |
| `redact` | personal text to blur wherever it shows (paths, user and account names): `cell` is a character's `width, height`; each template gives its length (`chars`), what it is (`what`, never the text itself: it would land in the repository) and where it shows once (`at` a time, top-left `x`, `y` of its first character). `redact.py` finds every occurrence, frame by frame (cached in `out/redact.json`) |
| `wipes` | the usage warning, which no setting hides: each stretch it shows (`from`, `until`), the row it takes (`box`) and the `background` it is painted with; found by `plan.py` |
| `blur` | `x, y, width, height` to blur for the whole take, e.g. an account email in Claude's status line; optional |
| `segments` | `start, end, speed`: 1 when cc-tty acts (prompt, new tab, new pane), 4 to 6 while waiting |
| `captions` | when each caption on the right starts |
| `highlights` | when a frame shows (`from`, `to`), around what (`box`: x0, y0, x1, y1), its note and where (`chip`) |
| `hold_last_frame` | seconds the last frame stays before the outro |

The cards' text (intro, features, install) and the look are in `build.py`.

The site (branch `gh-pages`, https://toilal.github.io/cc-tty/) plays
`media/cc-tty-demo.mp4`, and the README shows its `media/cc-tty-demo.gif`: copy
both into `media/` on that branch after a new build.
