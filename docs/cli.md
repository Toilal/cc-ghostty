# Command line reference

The plugin runs `scripts/cc-ghostty` from its own folder. To use the CLI from a shell,
install it with `uv tool install cc-ghostty` (or `pipx install cc-ghostty`). Each
command has `--help`; `cc-ghostty --version` prints the version. Without the CLI on
your `PATH`, ask Claude: the plugin's skills run these commands for you
([In Claude Code](#in-claude-code)).

The commands below come in the order of `cc-ghostty --help`. A session is named by
its name (as `ps` shows it), its id or an id prefix; a command tab by its name, with
or without its `▶ `.

## Sessions

### `ps`

```sh
cc-ghostty ps                         # running sessions and command tabs
cc-ghostty ps --repo /work/api --json # only one repository's, as JSON
cc-ghostty ps --account example.com   # only one Claude account's (email match)
```

```
   NAME          ACCOUNT           STATE    GHOSTTY  PID    SESSION   WHERE
*  api           user@example.com  working  yes      48213  3f2a9c1e  api
   web           user@example.com  waiting  yes      48377  9b04d2aa  web
   docs          user@example.com  done     yes      49120  c71e5f03  docs/site
   ▶ api-server  -                 -        yes      48290  command   api
```

`*` marks the session that ran the command. STATE is `working`, `waiting` (a question
or a permission to answer) or `done` (its turn is over), `-` for a session that has
reported none since the plugin loaded in it, and for command tabs. WHERE is the
repository, and the directory inside it.

### `focus`

```sh
cc-ghostty focus api2                 # bring a session's tab to the front (name or id)
cc-ghostty focus api-server           # ... or a command tab's
```

### `waiting`

The sessions waiting for you, the band's walks and the automatic switches
([the band](band.md)).

```sh
cc-ghostty waiting                    # paused or not, the watcher, the queue
cc-ghostty waiting status             # ... the same
cc-ghostty waiting pause 2h           # no automatic switch for two hours
cc-ghostty waiting pause              # ... for an hour; 30 (minutes), 90s, 30m, 2h, 1d
cc-ghostty waiting resume             # switch again, ending either pause
cc-ghostty waiting back               # to the session before in the band's list
cc-ghostty waiting forward api        # to the session after api
cc-ghostty waiting forward --pause    # ... and pause the switches, as a walk does
cc-ghostty waiting log                # what the watcher decided lately, and why
cc-ghostty waiting log --full         # ... home paths and terminal titles unmasked
cc-ghostty waiting reload             # every session with the band reloads its plugins (development install)
```

```
$ cc-ghostty waiting
Paused until 10:42: you walked the band yourself (`waiting resume` to switch again now).
Watching.
  web: waits for your answer since 10:29
  docs: done since 10:31
```

`waiting log` prints the last 40 lines of the watcher's log:

```
10:29:12 watcher 0.8.0 started
10:31:40 announce waiting switch to web
10:31:45 switched to web
10:32:02 answered web: back to api
10:33:10 announce done switch to docs
10:33:12 call off the switch to docs: keyboard or mouse input
```

A walk (`back` or `forward` with `--pause`, or the keys and buttons of a band shown
all the time, with `auto_switch` on) pauses the switches until 10 minutes after the
last step.

### `next`

```sh
cc-ghostty next                       # the session waiting longest: a question first
```

`next` brings to the front the tab of the session that has waited longest for an
answer, else the one whose turn ended first, and marks it visited: the next call goes
to the one after. With the CLI installed, bind it to a desktop keyboard shortcut
(GNOME: Settings, Keyboard, Custom Shortcuts): Ghostty's own keybindings cannot run a
command.

### `close`

```sh
cc-ghostty close api2                 # close its tab; not offered by restore afterwards
cc-ghostty close api2 --keep-shell    # stop Claude only, keep the tab and its shell
```

## Opening tabs and panes

Every tab and pane cc-ghostty opens, Claude or command, is remembered and restored
after a crash; a command that ended by itself (or with Ctrl-C) is not restarted.
`--run` runs a shell command instead of Claude; `--name` names the session, or the
tab (`▶ logs`), which `ps`, `focus` and `close` then know it by.

Where Ghostty cannot be driven (Linux: no `ghostty` or `gdbus`; macOS: no `osascript`
or Ghostty.app), `open-tab`, `open-tabs` and `split` open nothing and record nothing:
they exit 1 with one line on stderr naming what is missing. `--dry-run` prints the
commands they would run, Ghostty or not.

### `open-tab`

```sh
cc-ghostty open-tab /work/api --prompt "fix the login test"   # new tab, session "api"
cc-ghostty open-tab /work/api --name api-review      # ... named api-review
cc-ghostty open-tab /work/api --dry-run              # print the tab's command only
cc-ghostty open-tab /work/api --run "npm run dev"    # a tab running a command
cc-ghostty open-tab /work/api --window               # ... in a new window
```

With panes, `open-tab` returns once the tab and all its panes are open:

```sh
cc-ghostty open-tab /work/api --pane-run "npm run dev" --pane-name api-server
cc-ghostty open-tab /work/api --pane-run "npm run dev" --pane-name api-server \
  --pane-run "npm test -- --watch" --pane-name api-tests --pane-direction down
cc-ghostty open-tab /work/api --pane-run "npm run dev" --pane-direction left \
  --pane-beside tab --pane-run "npm test -- --watch" --pane-direction right
```

The first opens a session tab, then a pane on its right running the command. The
`--pane-*` options after a `--pane-run` are that pane's, and a missing one is the
previous pane's: right (`--pane-direction`), beside the previous pane
(`--pane-beside previous`). In the third, both panes split the tab's Claude
(`--pane-beside tab`), one on each side; `--pane-beside` also takes an earlier pane's
name.

```sh
cc-ghostty open-tab /work/api --prompt "…" --handed-over-by <session id>
```

`--handed-over-by` names the session that hands the task over: the one the new
session's `report_back` delivers to. The mod passes it for a hand-over.

### `open-tabs`

```sh
cc-ghostty open-tabs plan.json             # several tabs from a JSON plan (- for stdin)
cc-ghostty open-tabs plan.json --dry-run   # print the commands only
```

A plan is a list of tabs, or `{"window": true, "tabs": [...]}` to open them in a new
window:

```json
[
  {"dir": "/work/api", "panes": [{"run": "npm run dev", "name": "api-server"}]},
  {"dir": "/work/web", "prompt": "fix the login test",
   "panes": [{"run": "npm run dev", "name": "web-server"},
             {"run": "npm test -- --watch", "name": "web-tests", "direction": "down"}]}
]
```

A tab takes `dir` (default `.`), and optionally `name`, `prompt` or `run`, as
`open-tab` does; a pane takes `run`, and optionally `name`, `direction` and `beside`
(`tab`, `previous` or an earlier pane's name), as the `--pane-*` options. The whole
plan is checked before anything opens. Each tab opens complete with its panes before
the next, and the focus comes back to the terminal that ran `open-tabs` once all is
open. Each split halves the terminal it splits; after the last pane of a tab,
cc-ghostty evens its panes out on macOS (AppleScript `perform action
"equalize_splits"`). Ghostty's D-Bus offers no such action on Linux.

### `split`

```sh
cc-ghostty split right /work/api      # a new session in a pane right of this one
cc-ghostty split down                 # ... below it, in the current directory
cc-ghostty split left /work/web --prompt "review the diff"   # left, with a first prompt
cc-ghostty split up --dry-run         # ... above it; print the command only
cc-ghostty split down --run "docker compose logs -f" --name logs   # a command
```

On Linux, `split` needs `cc-ghostty setup` once: it adds one `config-file` include
line to Ghostty's config. See [how it works](how-it-works.md#linux).

## Restoring

`list` shows the interrupted sessions `restore` would reopen; both take the same
options. See [how restoring works](how-it-works.md#remembering-sessions) for what
counts as interrupted and for `--scan`.

### `list`

```sh
cc-ghostty list                       # interrupted sessions of the last batch
cc-ghostty list --all                 # every interrupted session of the last 24 hours
cc-ghostty list --since 168           # the last batch of the week
cc-ghostty list --repo . --all        # every interrupted session of this repository
cc-ghostty list --account example.com # only sessions of a Claude account (email match)
cc-ghostty list --closed              # the last tab or window closed on purpose
cc-ghostty list --closed --all        # every tab closed on purpose in the last 24 hours
cc-ghostty list --scan                # sessions started before the plugin was installed
cc-ghostty list --scan --config-dir /work/.claude-work   # also scan this config dir
cc-ghostty list --summary             # where each stopped: last activity, prompt, reply
cc-ghostty list --no-summary          # never where each stopped
cc-ghostty list --json                # as JSON
```

```
$ cc-ghostty list --summary
2026-12-05 18:47  3f2a9c1e-5b7d-4e21-9a0c-2d6f8e1b4c37  user@example.com  api  /work/api
    last active: 2026-12-05 18:47 (15 h ago)
    asked: add a retry to the upload client
    replied: The upload client retries three times, with a growing delay.
2026-12-05 18:47  9b04d2aa-71c3-4f5e-b2d8-6a9e0c3f5d12  user@example.com  web  /work/web
    last active: 2026-12-05 17:02 (16 h ago)
    asked: why does the login test fail on CI?
```

Each line gives when the session was interrupted, its id, account, title and
directory. `list` and `restore` tell where each session stopped (last activity, last
prompt, Claude's last text) when even the latest one stopped working over an hour
ago: back the next day rather than after a crash. `--summary` and `--no-summary`
force it. Run by Claude (`CLAUDECODE=1`), they leave out the prompt and the text of
the sessions of another account than its own (`CLAUDE_CONFIG_DIR`).

### `restore`

```sh
cc-ghostty restore                    # reopen the last batch as tabs, in their windows
cc-ghostty restore api web            # only the sessions named api and web
cc-ghostty restore --repo /work/api   # only that repository's (worktrees included): its last batch
cc-ghostty restore --account example.com   # only sessions of a Claude account
cc-ghostty restore --all              # every interrupted session of the last 24 hours
cc-ghostty restore --since 72 --all   # ... of the last 72 hours
cc-ghostty restore --closed           # reopen the last tab or window closed on purpose
cc-ghostty restore --scan --summary   # from transcripts, telling where each stopped
cc-ghostty restore --scan --config-dir /work/.claude-work
cc-ghostty restore --no-summary       # never where each stopped
cc-ghostty restore --target current-window  # all in the current window
cc-ghostty restore --target new-window      # all in new windows
cc-ghostty restore --target print     # print the commands to run them in tabs yourself
cc-ghostty restore --dry-run          # print the commands only
```

Sessions named on the command line (the name `list` shows, a command tab's with or
without its `▶ `, else an id, or an id prefix of 4 characters or more) are looked for
in the whole `--since` window, not only in the last batch, and come back in their
windows and tab order. Write the names together, before or after the options. A name
that matches nothing reopens nothing: `list` and `restore` exit 1. Two sessions with
the same title both match; an id tells them apart.

`--config-dir` (repeatable) adds a Claude config dir to scan with `--scan`, besides
`~/.claude`, the current `CLAUDE_CONFIG_DIR`, claude-switch's accounts and
`CC_GHOSTTY_CONFIG_DIRS` ([configuration](configuration.md#environment-variables)).
Where Ghostty cannot be driven (Linux: no `ghostty` or `gdbus`; macOS: no
`osascript` or Ghostty.app), `restore` prints the commands as `--target print` does; from another terminal, with
Ghostty installed, it opens Ghostty windows.

## Checking the setup

### `doctor`

```sh
cc-ghostty doctor         # Ghostty, Claude Code, accounts, the watcher and the mod
cc-ghostty doctor --full  # ... home paths and emails unmasked
```

```
[ok  ] ghostty            /usr/bin/ghostty, version 1.4.0
[ok  ] gdbus              /usr/bin/gdbus
[ok  ] Ghostty on D-Bus   com.mitchellh.ghostty
[ok  ] accessibility bus  2 Ghostty window(s)
[ok  ] panes (split)      Ghostty includes cc-ghostty's pane config
[ok  ] inside Ghostty     yes
[ok  ] claude             ~/.local/bin/claude
[ok  ] Claude Code        2.1.337
[ok  ] config ~/.claude   u…@e….com, 4 running session(s)
[ok  ] hook records       37 under ~/.local/state/cc-ghostty/sessions, last start 2026-12-06 09:12
[ok  ] idle time          idle for 0 s
[ok  ] watcher            running, version 0.8.0
[ok  ] mod                4 of 4 report their state
[ok  ] tabs               4 of 4 sessions matched a tab
[ok  ] versions           0.8.0, as the running sessions' plugin
```

`doctor` checks, read-only: Ghostty (its version, D-Bus and the accessibility bus on
Linux, Ghostty.app and AppleScript on macOS), the pane include, which `claude` new
tabs run and its version, the Claude accounts, the hook records, the idle time
`auto_switch` needs, whether the watcher runs and at which version, whether the mod
reports the sessions' states, how many sessions it matched to a Ghostty tab by their
title (naming the others), and whether the running sessions' plugin is this
cc-ghostty's version. It exits 1 on a `FAIL` only. Each warning and failure is in
[troubleshooting](troubleshooting.md#what-doctor-reports).

`doctor` and `waiting log` print what an issue needs: by default, the home directory
shows as `~`, an email as `j…@e….com`, a `login@host` terminal title as `…@…`, so
their output can be pasted as is. `--full` prints them raw; the log file itself is
kept raw.

### `setup`

```sh
cc-ghostty setup          # Linux: let split open panes (one include line in Ghostty's config)
```

Then reload Ghostty's config (Ctrl+Shift+, by default) or restart Ghostty, as
`setup` says. `setup` also empties the `command` an interrupted split left in the
pane config. On macOS there is nothing to set up.

## In Claude Code

The plugin's skills turn plain requests into these commands; each is also a slash
command (`/ghostty:<skill> [arguments]`).

| Skill | Asked as | Runs |
| --- | --- | --- |
| `restore` | "my PC crashed, bring back everything I had open" | `list`, then `restore` |
| `tab` | "open project `<project>` in a new tab", "new window for web", "run npm run dev in a tab" | `open-tab`, `--window` for a window (finds the project's directory) |
| `split` | "run the app in a pane on the right", "run the tests below" | `split --run` (works out the project's run command) |
| `sessions` | "what's running in my tabs", "go to the api tab", "which session waits for me?", "pause the automatic switches", "close the dev server" | `ps`, `focus`, `next`, `waiting`, `close` |
| `doctor` | "cc-ghostty doesn't work", "set up panes" | `doctor`, `setup` |

## Internal

The plugin's own commands, run by its hooks, its mod and the launcher of its tabs.
`cc-ghostty --help` leaves them out (each keeps its own `--help`), and they may change
in any release: do not build on them.

- `hook`: the plugin's hooks (`hook session-start`, `hook stop`, `hook session-end`);
- `route`: the mod finding a repository's sessions;
- `address`: the socket of a live session, which the mod sends a task or a report to
  when Claude Code cannot reach that session by its id (one of another account);
- `signal`: the mod recording whether a session works or waits
  (`signal working`, `signal waiting`, `signal done`, with `--session`, `--bell`,
  `--auto-switch`, `--delay`, `--order`);
- `watch`: the watcher behind the band, started by the mod (`watch --wait SECONDS`
  to wait for a running one to step down);
- `auto-name`: the name the mod gives a new session (`auto-name --directory DIR`);
- `exec-run`: the launcher of a tab cc-ghostty opened (`exec-run RUN_ID`);
- `settle`: recording the tabs closed in a running Ghostty, run as a tab ends;
- `snapshot`: the hooks recording where each session's tab is (`snapshot --show`
  prints the last one);
- the mod's band, actions `waiting --help` leaves out too: `waiting cancel WHY`,
  `waiting id SESSION`, `waiting to SESSION --from SESSION --answer`,
  `waiting start --order ORDER --session SESSION --auto-switch SETTING --delay
  SECONDS`, `waiting where`.
