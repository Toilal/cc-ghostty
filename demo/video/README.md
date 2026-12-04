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

## A new take

Record only the Ghostty window (GNOME: Print, video, window or area). Everything tied
to the recording lives in `capture.json`, in seconds and pixels of the recording;
measure them on a new take with `--sheets` and `measure.py` (window edges, the `/clear`
row as the conversation scrolls, when tabs and titles change, `--frames T1,T2` for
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
