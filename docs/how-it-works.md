# How cc-ghostty works

## Remembering sessions

- A `SessionStart` hook records each interactive session (id, cwd, `CLAUDE_CONFIG_DIR`,
  Claude's pid, Ghostty surface) under `~/.local/state/cc-ghostty/`; the `Stop` hook
  records a session the plugin was loaded into after it started. A `SessionEnd` hook
  records how it ended. Non-interactive runs (`claude -p`, the SDK) are ignored.
- A session is **interrupted** when its process is gone without a deliberate exit
  (`/exit`, `/clear`, logout, `cc-ghostty close`). Killed processes (SIGHUP, SIGTERM,
  SIGKILL) count as interrupted.
- A crash and a closed tab look alike (Ghostty sends SIGHUP either way), but only a
  crash takes Ghostty down. Each record keeps the Ghostty process it ran under (pid and
  start time): when that Ghostty still runs 10 seconds after a session or tab ended by a
  signal, the user closed its tab or window, and it is recorded as **closed** (checked
  by a detached process the ending tab starts, so a tab closed just before quitting
  Ghostty is not reopened the next day, and again by the hooks and `list` /
  `restore`). Quitting Ghostty, a reboot or a kill take
  Ghostty down too, so their sessions stay interrupted. `--closed` brings back the
  closed ones instead: the last tab or window closed (closed within two minutes of
  each other), or every one with `--all`.
- By default, only the **last batch** is restored: the sessions interrupted within two
  minutes of the most recent one, i.e. what a single crash took down.
- Sessions still running somewhere are skipped, using Claude Code's own registry of live
  sessions (`<config dir>/sessions/*.json`).
- Each session reopens in its directory, under its Claude account (`CLAUDE_CONFIG_DIR`).

### Tabs cc-ghostty opens

Every tab or pane cc-ghostty opens (`open-tab`, `split`, `restore`, the hand-over)
runs a small launcher, `cc-ghostty exec-run <id>`, with a record under
`~/.local/state/cc-ghostty/runs/`:

- it records its process and titles the tab `▶ <name>`, then runs the command: a
  new or resumed Claude session, or yours (`--run`);
- for Claude, it follows which session runs in the tab (its id changes on `/clear`),
  so `restore` resumes that conversation, even on an account whose Claude Code does
  not run cc-ghostty's hooks;
- once the command ends, Ctrl-C and `/exit` included, the end is recorded as
  deliberate: a Claude tab closes when Claude is quit, while a command's tab (or a
  Claude one that failed) becomes a plain shell, so its last output can be read; a
  signal while it runs (Ghostty sends SIGHUP when it closes or crashes) records it as
  interrupted, hence restorable, unless Ghostty outlives it (a closed tab, see above).

`ps` lists the command tabs beside the sessions, `focus` and `close` find them by
name, and layout snapshots place them by their `▶ <name>` title.

### Windows and tab order

The hooks snapshot the layout in the background, at most every 20 seconds: when a
session starts and when Claude finishes a turn. A snapshot lists, per Ghostty window,
the sessions of its tabs in order (panes of one tab in a row), read from Ghostty
(AppleScript on macOS, the accessibility tree on Linux). Tabs are matched to sessions
by title: Claude Code shows the session's name, else its conversation title. The last
50 distinct snapshots are kept under `~/.local/state/cc-ghostty/layouts/`.

`restore` follows the snapshot holding most of the sessions to restore (a session
opened after the crash may have taken a newer one): one new window per window they
were in, tabs in their order. Sessions no snapshot knows go last. When the window
`restore` runs from holds only the tab running it (the window opened after a reboot
to ask Claude for the restore), that window takes the first window's tabs instead of
staying empty beside a new one; the others still get new windows. `--target` forces
either way. Where that window's tabs cannot be counted (outside Ghostty, no
accessibility tree on Linux, a tab cc-ghostty cannot tell by its title), new windows
it is. `cc-ghostty snapshot
--show` prints the last snapshot.

### Sessions started before the plugin was installed

Hooks only know about sessions started after installation. `--scan` finds candidates in
the transcripts Claude Code wrote recently instead: a killed session leaves its
transcript written at the instant it died.

```sh
cc-ghostty list --scan --since 1 --config-dir ~/.claude-work
```

`--config-dir` (or `CC_GHOSTTY_CONFIG_DIRS`, colon-separated) adds config dirs besides
`~/.claude`, for setups with several `CLAUDE_CONFIG_DIR`. The current
`CLAUDE_CONFIG_DIR` and claude-switch
accounts (`~/.claude-switch/accounts/*`) are found on their own.

## Naming sessions

When you start a new interactive session yourself, in a tab you opened, the mod names
it after its repository (else its directory), numbered when another running session has the name: `api`, `api2`… (the
same rule as `open-tab`). It works the name out while the session starts and queues
`/rename` right away, which Claude Code applies as soon as the session is ready; until
then the tab shows Claude Code's default name (`<directory>-<hex>`), which is replaced.
A name of your own (`claude --name`, `/rename`) is kept, and so is a resumed
session's, named or not: the mod leaves alone a session that starts with a
conversation (`claude --resume`, `--continue`, `restore`). Sessions in the tabs
cc-ghostty opens are named when it opens them (`claude --name`), or resumed: the
launcher sets `CC_GHOSTTY_RUN_ID` for their command, and the mod leaves them alone too.
`CC_GHOSTTY_AUTO_NAME=0` in the environment turns it off.

## Sessions waiting for you

Each session's last state is a small file, `attention/<session id>.json` in the state
directory: `working`, `waiting` or `done`, and since when.

- The `Stop` hook records `done`: the turn is over, the session waits for a prompt.
- The `Notification` hook records `waiting` when Claude Code asks for a permission;
  its other notifications (the reminder after a minute without a prompt) are left
  alone.
- The mod records `waiting` when an `AskUserQuestion` dialog opens (Claude's questions
  and the plugin's own: the hand-over, where to run a command), and `working` once it
  is answered and on every prompt sent.
- `SessionEnd` deletes the file.

A permission prompt leaves no trace once answered, so `waiting` reads as `working`
when the transcript moved on since. Sessions without a file (started before the plugin
was loaded) show `-` in `ps`.

On `waiting` and `done` (as the `notify` option says), cc-ghostty rings the session's
bell: it writes BEL (`\a`) to the terminal Claude draws in, found from Claude's pid
(`/proc/<pid>/fd/0` on Linux, `ps -o tty=` on macOS), only when the session runs in
Ghostty. Ghostty's `bell-features` do the rest: `title` (a 🔔 in the tab's title until
the tab is focused) and `attention` (the window's urgency hint, the dock icon bouncing
on macOS) are on by default, `audio` and `system` off.

`cc-ghostty next` walks the live sessions in Ghostty, other than its own: the oldest
`waiting` first, then the oldest `done`, and focuses the first whose terminal it finds.

## Account of new sessions

A tab, window or pane cc-ghostty opens runs in Ghostty's environment, not in the
session's: a new Claude session there starts on the account a new terminal opened in
its directory would pick. Account switchers set `CLAUDE_CONFIG_DIR` where a tab's
shell, started for one command, never looks: a prompt hook (claude-switch's
`claude-acc init`, a `chpwd` function), direnv's `.envrc`, the shell's startup files.
So cc-ghostty asks: `direnv exec <dir>` when direnv is installed, else your `$SHELL`
started interactively in the directory, prints `CLAUDE_CONFIG_DIR`, and the tab's
command pins what it said (none: `claude` starts as is, on the default account, which
also covers switchers that swap the default account's credentials). With
claude-switch installed, tabs also run its `claude` wrapper rather than the binary
first on `PATH`. Switchers that only start Claude through their own command (`ccs`,
`mcc run`, an alias) have nothing to tell a new terminal: use the option below.

The plugin option **Open new sessions on this
session's account** (`same_account`, off by default; `/plugin configure`) starts it on
the account of the session opening it instead. Claude Code hands plugin options to
hooks only, so the `SessionStart` and `Stop` hooks record them with the session, where
`open-tab`, `split` and the hand-over read them: a change applies after the next turn.
`CC_GHOSTTY_SAME_ACCOUNT=1` (or `0`) in the environment overrides the option, also for
cc-ghostty run outside Claude. `restore` always resumes a session on its own account.

## Handing work over to another repository

A mod (Claude Code function hooks, `hooks/register.ts`) adds:

- a `hand_over` tool, whose description has Claude offer the hand-over when you ask
  for work in another repository. What Claude needs to know lives in the tools'
  descriptions rather than in the system prompt, which an organization's plugin may
  keep a person's plugins out of (`prompt.compose`);
- a guard on `Edit`, `Write`, `NotebookEdit` and `Bash` (`cd`, `git -C`, `pushd`): when
  one is about to change another repository, it asks first. Reading one is no work to
  hand over: a `Bash` command is asked about only when it changes files (`git commit`,
  `checkout`, `add`…, `rm`, `mv`, `cp`, `sed -i`, a redirection to a file, installing
  dependencies, a formatter or `--fix`), text in quotes aside. A repository in a
  temporary directory (`/tmp`, `$TMPDIR`: a session's scratchpad, a clone made there
  to read or try something) is left alone.

Answer "Keep working here" and neither asks again for that repository in this session,
until an hour goes by without the session touching it; another repository gets its own
question. The choice is kept with the conversation (`$.state`, declared in
`types/ghostty.d.ts`): a reload of the plugin, a resume or a restore keep it too. Tool
calls made together on one repository share one question.

Ask for the work in another tab afterwards ("do it in a new tab", "send it to the api
tab") and that wins: Claude passes `where` to `hand_over`, which skips the question and
forgets "Keep working here" for that repository, so the next change to it from this
session asks again.

The question (Claude Code's own dialog, each option saying what it leads to) offers,
depending on what runs:

- **Keep working here**, first: what Claude Code does without the plugin.
- **Send to an open tab**: the Claude sessions already open on that repository (any
  account) are listed; the prompt is delivered to the one you pick, as a message from a
  peer session, and its Ghostty tab comes to the front.
- **Open a new tab**: a session named after the repository (`claude --name api`, or
  `api2`, `api3`… when the name is taken) starts with the prompt.

Either way, the task ends with how to keep the session that handed it over posted: the
`report_back` tool, with that session's id, a status and a short report, at each
important step (`progress`), when it needs a decision there (`needs-decision`) and once
done (`done`). The tool delivers each report there (`$.session.send`), as a message:
that session tells you about it, brings a decision to you, and once the task is done
goes on with what depended on it. A session without the plugin is told to use
SendMessage instead.

Worktrees count as their main repository. If anything fails, the mod lets the tool call
through: it never blocks your work.

### Commands to watch or answer

Inside Ghostty, the mod also adds a `run_in_terminal` tool, whose description says when
to use it:
before running a command that keeps running (a dev server, a watcher, `tail -f`), that
you will want to watch (a long build, a deploy), or that needs you (a login, a
password, an interactive tool), Claude asks where it should run: **Run it here**
first (what Claude Code does without the plugin), **Pane on the right**, **Pane below**
or **New tab** (each remembered and restored like any tab cc-ghostty opens). A guard on
`Bash` asks the same when Claude runs a typical such command directly (`npm run dev`,
`docker compose up`, `tail -f`, `ssh`, `gh auth login`…; text in quotes does not
count). "Run it here" is remembered for that command in this session.

The `run_commands` plugin option (`/plugin configure`) answers for you: `here` (as
without the plugin: no question, no `run_in_terminal` tool), `pane-right`, `pane-down`,
`pane-left`, `pane-up` or `tab`; `ask`, the default, asks. When the request says where
("on the right", "in a new tab"), Claude passes it as the tool's `where`, which wins over
the option and skips the question.

## Driving Ghostty

One backend per platform (`src/cc_ghostty/ghostty/`).

### macOS

Ghostty 1.3+ has an AppleScript dictionary: windows, tabs (in order), terminals (with
their title and working directory), and commands to create a window, a tab or a split
running a given command, to focus and to close a terminal. cc-ghostty runs its scripts
with `osascript`, passing every value as an argument rather than in the script text.

- Restoring creates a window running the first session, then one tab per other session.
- A session's terminal is found by its title (Claude Code shows the session name in
  it), else as the only terminal in the session's directory.
- macOS asks once (System Settings > Privacy & Security > Automation) before your
  terminal may control Ghostty. `macos-applescript = false` in Ghostty's config turns
  AppleScript off, and cc-ghostty with it.
- A split opens beside the calling session's terminal, whichever tab is selected,
  then gives the focus back to the terminal that had it.
- Process information comes from `ps` (there is no `/proc`).

### Linux

Ghostty on Linux has no AppleScript; verified on Ghostty 1.4 (GTK):

- `ghostty +new-tab -e CMD` runs CMD in a new tab of the **focused** window. The D-Bus
  `new-tab` action ignores the command.
- A freshly opened window does not reliably get focus. So restoring opens a new window
  whose first tab runs a bootstrap script: the tab focuses its own surface once (D-Bus
  `present-surface` with `$GHOSTTY_SURFACE_ID`), opens the sibling tabs, then resumes
  its own session.
- Tabs are lazy: a tab's process starts only once the tab is shown, so each new tab
  keeps the focus for a moment before the next one opens.
- A session's tab is found through the `GHOSTTY_SURFACE_ID` of its process
  (`/proc/<pid>/environ`); `focus` presents that surface.
- The D-Bus `split-*` actions of a window take no command: a new pane runs the
  `command` of Ghostty's config. So `cc-ghostty setup` adds, once, an include of a file
  cc-ghostty owns (`config-file = ?~/.local/state/cc-ghostty/ghostty-pane.conf`). For
  a split, cc-ghostty writes the session's command to a one-shot script, points
  `command` at it, reloads the config (D-Bus `reload-config`), brings this session's
  pane to the front, splits its window, waits for the script to start, then empties
  `command` and reloads again. A lock keeps two splits apart; a tab you would open in
  that instant would start the session too.
- A split then brings back the tab that was in front before it, when cc-ghostty can
  tell which surface it is: the active window's title is its selected tab's, matched
  to a named Claude session or a command tab (`▶ name`). Neither D-Bus nor AT-SPI
  gives a tab's surface, so a plain shell tab, or a title several tabs share, stays
  behind.
- Which window object (`/com/mitchellh/ghostty/window/N`) holds the active pane comes
  from the accessibility tree (AT-SPI, through the system Python's PyGObject), whose
  windows come in the same order. With a single window, it is not needed.
- The included file also turns off Ghostty's "configuration reloaded" toast
  (`app-notifications = no-config-reload`).

New tabs run Claude by its path: claude-switch's wrapper when installed, else the
`claude` the current session runs, since a login shell may find another one.
