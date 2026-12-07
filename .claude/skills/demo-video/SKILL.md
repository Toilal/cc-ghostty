---
name: demo-video
description: "Record the cc-tty demo and edit it into the README promo video (MP4 and GIF), or update that video for a new take, new pacing or a new feature. Use when the user asks to (re)record the demo, to (re)do the video's montage, to change its captions, frames, notes or speed, or to show a new feature in it: 'refais la vidéo', 'refais le montage', 'nouvelle capture de la démo', 'mets à jour la vidéo', 'ça va trop vite', 'ajoute un encadré sur…', 'redo the demo video'."
allowed-tools: ["Bash(/usr/bin/python3 video/record.py:*)", "Bash(LC_ALL=C uv run --with pillow --with numpy python video/plan.py:*)", "Bash(LC_ALL=C uv run --with pillow --with numpy python video/build.py:*)", "Bash(LC_ALL=C uv run --with pillow --with numpy python video/measure.py:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Read", "Edit", "Write"]
---

# The demo video

`video/` records the demo (the script in `README.md`) and edits it into the
promo video: an intro card, then one scene per caption, an outro card. A scene
opens on its caption full screen, long enough to read it (`reading_time`, 3.5 to
5.5 s by word count); the caption then shrinks to the right while the take's window
slides in (`TRANSITION`); the take plays, sped up where nothing happens, with orange
frames and notes on what cc-tty does, and rests on its last frame
(`SCENE_REST`) before fading (`SCENE_FADE`) into the next scene. Each scene adds
about 9 s to the take's own edited length.

| File | Role |
| --- | --- |
| `record.py` | Plays the script in a headless GNOME Shell and records it. Writes `out/take.mp4` (cropped to the window), `out/take.raw.mkv` (the whole monitor), `out/take.marks.json` (every key typed and what followed, timed), `out/take.shell.log` and `out/take.gst.log`. |
| `plan.py` | Writes `capture.json` from the marks and the take's frames: speeds, captions, frames and notes. |
| `build.py` | The look (cards, captions, notes, layout) and the ffmpeg pipeline. Writes `out/cc-tty-demo.mp4` and `.gif`. |
| `capture.json` | Everything tied to one take, in seconds and pixels **of the take**. Its keys are described in `video/README.md`. A new take needs a new `capture.json`, never a new `build.py`. |
| `measure.py`, `redact.py` | Only for a take recorded by hand (see "A take recorded by hand"). |

The demo lives on the `demo` branch (orphan: the plugin's branches hold none of
it), checked out in the worktree `.claude/worktrees/demo` of the cc-tty
repository; create it with `git worktree add .claude/worktrees/demo demo` from the
main checkout if it is missing. The take runs the plugin of the main checkout
(`develop`), or of `CC_TTY_PLUGIN`.

Every command below runs **from the demo worktree's root**, exactly as written:
`record.py` with the system Python (`/usr/bin/python3`, which has PyGObject),
`plan.py`, `build.py` and `measure.py` with `LC_ALL=C` (a French locale breaks
ffmpeg's decimals) through `uv run --with pillow --with numpy python`.

## Rules that are never broken

1. **The take never touches the user's desktop or settings.** `record.py` runs its
   GNOME Shell on a private D-Bus session bus, started with the demo's HOME
   (`/dev/shm/cc-tty-demo`) and runtime directory
   (`/dev/shm/cc-tty-demo/.run`), with no `DISPLAY`. Every service that bus starts
   on demand (dconf, the accessibility bus, gvfs, portals, evolution, goa…) inherits
   that environment. Never run the demo's GNOME Shell, Ghostty, `gsettings` or
   `gdbus` another way: with the user's environment, these services write the
   user's GNOME settings (banners, animations…), replace the desktop's accessibility
   bus in `/run/user/$UID`, leave the user's GNOME Shell spinning at 100 % CPU, and
   outlive the take.
2. **Nothing of a take survives it.** `record.py` stops, before and after the take,
   every process whose HOME is the demo's or that sits on the take's bus
   (`stop_strays`). After every take, and after any failure, run
   `/usr/bin/python3 video/record.py --stop`: it must print `still running:
   none`.
3. **One take at a time**, in the background (`run_in_background`), never while
   another one runs. Stop one with `kill PID` (or `kill -INT PID` to keep its marks),
   never with `pkill -f` and a pattern that also appears in the command running it:
   that kills its own shell.
4. **No personal text in the video, the repository or a commit**: no home directory,
   user name, account name or email. The demo's HOME exists for that. Check the
   frames (step 4).
5. **Nothing but the demo shows**: no notification, no usage warning, no tip, no
   example prompt, no resize overlay (see "What the take relies on"). The usage
   warning alone is painted over by the edit (`wipes`); everything else must stay
   out of the take.
6. **Commit and push only when the user asks.** Deliver to the worktrees (step 5),
   then report.

## The steps

### 1. Record the take

```sh
/usr/bin/python3 video/record.py video/out/take.mp4
```

Run it in the background and wait for its end notification, not in a loop of
`sleep`. It lasts about 3 minutes: it waits on the sessions' real states, so its length
follows Claude's pace. It prints each mark as it goes. It needs `gnome-shell`,
`ghostty`, `gst-launch-1.0` (with `pipewiresrc` and `jpegenc`), `ffmpeg` (with
`libx264`), `dbus-run-session` and claude-switch.

The demo runs on the claude-switch profile `cc-tty-demo` (`--profile`).
`record.py` checks it with `claude-acc doctor` first. When the profile is "offline"
(an expired access token reads as "API unreachable"), it refreshes the token with a
`claude -p` on that profile. A missing or signed-out profile needs
`claude-acc add cc-tty-demo` or `claude-acc login cc-tty-demo`, which only
the user can run (suggest `! claude-acc login cc-tty-demo`).

Past most of a weekly or 5-hour limit, Claude Code writes "You've used N% of your
… limit" in the prompt's footer, and no setting hides it (it comes from the API's
rate-limit headers). It takes the row above the prompt box, the effort hint's,
which stays empty once it is gone: `plan.py` finds it on the frames (amber, across
the session) and `build.py` paints that row with the background while it shows
(`wipes`). It may flash for a tenth of a second in a session: the 1 fps sheets miss
it, the plan does not.

Then run rule 2's `--stop` check.

### 2. Review the raw take

The take must be clean before any edit. Make contact sheets of the cropped take, one
frame a second, stamped with the time, and read them all:

```sh
mkdir -p video/out/chk
ffmpeg -v error -i video/out/take.mp4 -vf "fps=1,scale=500:-1,drawtext=text='%{pts\:hms}':fontcolor=yellow:fontsize=18:box=1:boxcolor=black" video/out/chk/r%03d.png
ffmpeg -v error -y -pattern_type glob -i 'video/out/chk/r*.png' -vf tile=4x11 video/out/chk/sheet%d.png
```

Check each scene of `README.md` happens, in order, and that none of these shows:
a GNOME notification, a `Try "…"` placeholder, a "100 x 30" size
overlay, a question nobody answers, a session working in the wrong repository. Look
at full-size frames where in doubt (`ffmpeg -ss T -i video/out/take.mp4
-frames:v 1 frame.png`). A flaw in the take means a new take (step 1), after fixing
its cause in `record.py`. The edit cannot hide it, the usage warning aside.

### 3. Plan the edit

```sh
LC_ALL=C uv run --with pillow --with numpy python video/plan.py video/out/take.mp4
```

It writes `video/capture.json` and prints how far the marks run ahead of the
take, the number of segments, the edited length and the number of frames. Aim at
85-95 s between the cards: the user found 80 s too fast to read.

### 4. Build and check

```sh
LC_ALL=C uv run --with pillow --with numpy python video/build.py video/out/take.mp4
```

It writes `video/out/cc-tty-demo.mp4` and `.gif`. Check the edit twice:

- **The whole video**, one frame a second (as in step 2, on
  `video/out/cc-tty-demo.mp4`, `tile=8x14`): the captions follow the
  scenes, nothing is too fast to read or too slow, the cards are complete.
- **Every frame and note at full size**: take each highlight of `capture.json`
  (`from`, `to`, in take seconds), map its middle to the edited video's time
  (3 s of intro, then each segment's length divided by its speed), extract that
  frame and look at it. Each frame must surround what its note names (the new tab,
  the band, the question), its note must not cover it, and only one frame shows at
  a time.

Fix the cause in `plan.py` (or `build.py` for the look), never by editing
`capture.json` by hand: it is regenerated by every plan. Re-run steps 3 and 4.

### 5. Deliver

1. Copy `video/out/cc-tty-demo.mp4` and `.gif` into `media/` of the
   `gh-pages` worktree (`../gh-pages` from here; create it with
   `git worktree add .claude/worktrees/gh-pages gh-pages` from the main checkout if
   it is missing). The site plays the MP4, the README shows the GIF from there.
2. Replace `media/poster.jpg` (1280×720, the site shows it before the video plays)
   with a frame of the new video where the band shows every session:
   `ffmpeg -ss T -i video/out/cc-tty-demo.mp4 -frames:v 1 -q:v 3 ../gh-pages/media/poster.jpg`.
3. Tell the user the video's path, its length, what it shows, and what is left
   uncommitted: `video/capture.json` (and `plan.py`, `build.py`, `record.py` if
   changed) on `demo`, the media on `gh-pages`. Never commit `out/`.

## What the take relies on (record.py)

The demo:

- The demo's HOME is in `/dev/shm`, out of `/tmp`: cc-tty takes repositories
  in temporary directories for scratchpads and never hands them over.
- The workspace is built anew for each take (`setup.sh`): the main session
  is `cc-tty`, started with `--name` (cc-tty would otherwise name it with a
  `/rename` the take shows). The sessions may edit and run Bash without asking
  (`settings.local.json`). The demo's CLAUDE.md keeps them from starting servers:
  the `run_commands` question would stop them.
- A task, and the answer to a question, must stay in its session's repository.
  Work on another one (the Order button lives in `web`, not `design`) makes
  cc-tty ask where to run it: a second question the take never answers.
- A session given its task by hand-over asks its questions to the session that
  handed it over (`report_back` needs-decision), not in its own tab. So the
  question Ctrl+↑ answers comes from a session given its task directly (`ASKING`).
- The question comes 13-30 s after its task. The session asking is the last one
  given a task, so the sessions at work are followed (two Ctrl+↓) before it asks.
  Should Ctrl+↓ land on it, `record.py` answers it there.
- The band's keys never reach a session showing a question: Claude Code raises no
  `ui.key` under its own dialogs. There, Ctrl+← and Ctrl+→ do nothing. Ctrl+↓ counts
  a session asking as at work, so the follow scene stops once the question is up,
  and the way back to the main tab goes round the session asking (`walk_to`).
- Sessions finish a task in 15-30 s, so a scene may overlap another session's
  work: the script waits for states, never for an order or a fixed delay.
- The window's title names the tab shown (`✳ api`; `◐ api` at work: its first
  character is Claude's state). `record.py` reads it through GNOME Shell's
  Introspect API to know where a key took it. A session's state is `-` in
  `cc-tty ps` until the mod has seen it change.

Nothing but the demo:

- The demo's GNOME settings (set in its own dconf): banners off
  (`show-banners`), no animations, windows centered.
- Claude Code's profile settings: no spinner tips, no prompt suggestions, no
  auto-updater, no surveys, and its built-in extras off (`enabledPlugins`
  `cc-plugin-…@builtin: false`, as `claude plugin list` names them; the
  `Try "…"` example prompt is `cc-plugin-example-prompts`).
- Ghostty runs at 100×30 (`resize-overlay = never`, no blinking cursor): the session
  and its dev server side by side, a pane on the right, the session wide enough for
  the band on its lines.

The recording:

- The recorder must keep up in real time: vp8 falls behind whenever the machine
  is busy (a stopped take then loses its end), and `x264enc` is not installed.
  JPEG frames in Matroska keep up. `record.py` stops at once when GStreamer dies at
  start (see `take.gst.log`).
- The demo's GNOME Shell reaches the user's PipeWire through
  `PIPEWIRE_RUNTIME_DIR`: its own runtime directory holds only its Wayland socket
  and the services of its bus.
- The crop is found by pixels on the raw take's last frame: through its middle row
  and column, what differs from the desktop under the top bar (`window_box`). The
  window's shadow fades into the wallpaper: a threshold too high cuts its title bar.

When a take fails: its log says the last mark, `take.marks.json` how far it went,
the transcripts under `/dev/shm/cc-tty-demo/.claude/projects/` what each session
got and did. To see a take still being written, decode the whole `.raw.mkv`
(`-update 1`): it has no index to seek in.

## What the edit relies on (plan.py, build.py)

- The screen lags the marks: about 0.9 s overall (`plan.py` measures it by matching
  the title changes of the marks with those of the window's title bar). A tab switch
  is drawn about 0.4 s after the title changes (`SWITCH_DELAY`), the band about 1 s
  after a session's state changes (`BAND_DELAY`).
- A key's frame starts when the title names the session the key took you to, not
  when the key went: the band then shows that session's neighbours.
- One frame at a time: each ends before the next starts (`one_at_a_time`).
- A session asking shows its question in place of the prompt box, so there is no
  band there: the frame of the key that took you to it surrounds the question
  (`dialog_box`). `rules` keeps only thin lines: a prompt's shaded row is no edge.
- `plan.py` finds the session's pane on the frames (the split's divider), then its
  prompt box and the right-aligned rows under it (`band_box`).
- Time to read: a note stays about 3 s after its key, a question 3.8 s. Typing
  plays at ×2, the tabs opening at ×0.75 (`AROUND`, `TYPING_SPEED`,
  `OPENING_SPEED`). The holds in `record.py` leave room for both.
- Ubuntu's font has no arrows: `build.py` draws ← → ↑ ↓ in DejaVu (`runs`, `put`),
  or the captions show empty boxes.

## Changing the look or the story

- The cards' text (`FEATURES`, install lines), colors and layout are in `build.py`.
  Keep `FEATURES` in step with the plugin README's features (on `develop`).
- The outro stays `OUTRO` seconds (14), long enough to read every line: lengthen
  it with the text.
- A change to the demo itself changes `README.md`'s script, `record.py`'s
  scenes and `plan.py`'s captions together, then needs a new take.

## A take recorded by hand

Only when the user gives a screen recording of their own (GNOME saves them in
`~/Vidéos/Captures vidéo/`, `Capture vidéo du <date>.mp4`: take the newest unless
they name one). There are no marks, so `capture.json` is written by hand:

1. `ffprobe` it for the window size and the duration.
2. See what happens:
   ```sh
   LC_ALL=C uv run --with pillow --with numpy python video/build.py RECORDING --sheets --out OUT
   LC_ALL=C uv run --with pillow --with numpy python video/measure.py RECORDING --out OUT
   LC_ALL=C uv run --with pillow --with numpy python video/measure.py RECORDING --frames 23,33.5 --out OUT
   ```
   The sheets give the story. `measure.py` gives the exact times of each title and
   tab bar change (screen recordings have a variable frame rate: use these times,
   never `frame / fps`), the window's edges with a `crop`, the highlighted
   conversation rows (for `clear_row`) and the input box's lines. `--frames` tiles
   frames at full size, to measure boxes in pixels.
3. Write `capture.json` (keys in `video/README.md`):
   - `redact`: every personal text, as a template: its length `chars`, a `what`
     describing it **without quoting it**, a time `at` where it shows on one line,
     the top-left `x`, `y` of its first character. Blur what makes a path personal,
     keep what tells the story (`cc-tty/api`).
   - `segments` covering the whole take in order: speed 1 when cc-tty acts,
     2-2.5 while a pane starts, 4-6 while Claude thinks, up to 30 across a long wait.
   - `captions`, 4 or 5, in English, about what the user gets; `highlights`, one per
     thing cc-tty did, the note beside what it points at.
4. Then steps 4 and 5 above.
