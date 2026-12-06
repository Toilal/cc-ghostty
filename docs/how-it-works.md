# How cc-ghostty works

## Remembering sessions

- A `SessionStart` hook records each interactive session (id, cwd, `CLAUDE_CONFIG_DIR`,
  Claude's pid, Ghostty surface) under the [state directory](configuration.md#state-directory)
  (`~/.local/state/cc-ghostty/` on Linux, the path used below); the `Stop` hook
  records a session the plugin was loaded into after it started. A `SessionEnd` hook
  records how it ended. Non-interactive runs (`claude -p`, the SDK) are ignored.
- A session is **interrupted** when its process is gone without a deliberate exit
  (`/exit`, `/clear`, `/resume` to another conversation, logout, `cc-ghostty close`):
  ended by a signal, or with no end recorded at all. Killed processes (SIGHUP, SIGTERM,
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
- A power loss, a freeze or SIGKILL records no end. Such sessions and tabs are dated
  once, when first found gone (by the hooks, `list` and `restore`), together with
  the others found gone with them, however long each had been idle: when the
  Ghostty they ran under went, if it recorded the end of others; else at the boot,
  for those last alive before it; else when the last of them was last alive. The
  first time cc-ghostty looks, nothing tells since when a session is gone: each is
  dated when it was last alive. Records are deleted 14 days after their end, never
  before they have one.
- Sessions still running somewhere are skipped, using Claude Code's own registry of live
  sessions (`<config dir>/sessions/*.json`). So is a tab cc-ghostty opened whose
  session went on elsewhere since (resumed by hand): that session is restored only if
  it was interrupted again, at that date.
- One `restore` runs at a time, and what it reopens is not restored again while its
  tabs start (a minute at most).
- Each session reopens in its directory, under its Claude account (`CLAUDE_CONFIG_DIR`).
- Each tab reopens once. A tab cc-ghostty opened (see below) restarts what it ran,
  and the session that ran inside it is not reopened beside it. A tab whose
  conversation Claude Code moved to a background job resumes that job's
  conversation, not the one it was left showing; the job gets no tab of its own.
  cc-ghostty notes which tab each moved conversation belongs to while both run,
  since a crash leaves no trace of it in Claude Code's files, and drops the note at
  the tab's next turn once Claude Code no longer names a job for it.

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
  command's shell has the command in its history (bash through an `--rcfile`, zsh
  through a relaying `ZDOTDIR`, each loading the user's own rc files first), so Up
  brings it back to run it again; a
  signal while it runs (Ghostty sends SIGHUP when it closes or crashes) records it as
  interrupted, hence restorable, unless Ghostty outlives it (a closed tab, see above).

`ps` lists the command tabs beside the sessions, `focus` and `close` find them by
name, and layout snapshots place them by their `▶ <name>` title.

### Windows and tab order

The watcher snapshots the layout each time it reads Ghostty's tabs: when the sessions
or the focused terminal change, else once a minute. When it does not run, the hooks
do, in the background, at most every 20 seconds: when a session starts and when
Claude finishes a turn. A snapshot lists, per Ghostty window,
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
The `auto_name` plugin option turns it off (no `auto-name` process, no `/rename`), and
so does `CC_GHOSTTY_AUTO_NAME=0` in the environment.

## Sessions waiting for you

Each session's last state is a small file, `attention/<session id>.json` in the state
directory: `working`, `waiting` or `done`, since when, the session's `auto_switch` and
`auto_switch_delay` options, and whether the user visited it since (`served`).

The mod follows Claude Code's own `session.state`: `busy` is `working`, `waiting` (a
permission prompt, a question, a dialog) is `waiting`, and `idle` after either is
`done`, the turn over. It records each change with `cc-ghostty signal`. `SessionEnd`
deletes the file. Sessions without one (started before the plugin was loaded) show
`-` in `ps`.

On `waiting` and `done` (as the `notify` option says), cc-ghostty rings the session's
bell: it writes BEL (`\a`) to the terminal Claude draws in, found from Claude's pid
(`/proc/<pid>/fd/0` on Linux, `ps -o tty=` on macOS), only when the session runs in
Ghostty. Ghostty's `bell-features` do the rest: `title` (a 🔔 in the tab's title until
the tab is focused) and `attention` (the window's urgency hint, the dock icon bouncing
on macOS) are on by default, `audio` and `system` off.

`cc-ghostty next` walks the queue below, its own session left out: the oldest
`waiting` first, then the oldest `done`, each not visited since. It focuses the first
whose terminal it finds and marks it visited: the next call goes to the one after.

### The band and the automatic switches

The watcher, `cc-ghostty watch`, runs while sessions are open in Ghostty: each one
starts it as it starts (`waiting start`, which also sets the session's `auto_switch` and delay as its mod has them, in the record of its state) and on each change of state, unless one runs
(a lock file, `waiting/watch.lock`): one per machine, whatever the account. It stops
once no session runs in Ghostty, and restarts itself when cc-ghostty's code changes
on disk. It records its version and the folder it runs from (`waiting/watcher.json`):
a session of a later version (a plugin update installs each version in a folder of
its own), or of the same version once that folder is gone, asks it to step down
(`waiting/step-down.json`, read every second) and starts its own watcher, which
waits up to 10 seconds for the lock; asked by an earlier version, it stays. A
watcher of 0.8.0 or before, which records nothing, is ended instead. The queue is
the sessions in Ghostty `waiting` or `done` that the user has
not visited since: `waiting` first, each the longest waiting first.

Every second it reads:

- how long the user has touched neither keyboard nor mouse, only while a session's
  `auto_switch` is on (or a switch is announced, or a question being answered): GNOME's
  `org.gnome.Mutter.IdleMonitor` (Wayland and X11), asked over one D-Bus connection
  kept open (`dbus.py`, on the bus of `DBUS_SESSION_BUS_ADDRESS`, else
  `$XDG_RUNTIME_DIR/bus`), sampled four times a second; `HIDIdleTime` from `ioreg`
  on macOS, a process each time, once a second; without either it never switches, and asks again a minute later. Neither tells a key from the mouse, so
  the mod of each Claude session with `auto_switch` on notes every key pressed there
  (`ui.key`, in `waiting/keyboard`, at most twice a second): a key always ends
  an idle spell, other input only when seen again within a second (a move, a
  scroll; by two samples in a row on macOS), so a mouse nudged does not;
- which terminal has the keyboard: the focused Ghostty window's title (Ghostty titles
  a window after its focused tab's focused pane), matched to a session's name, both
  without the glyphs in front (a session without a name is never switched from). On Linux the accessibility tree tells which window is
  active, read over the accessibility bus with cc-ghostty's own D-Bus client
  (`ghostty/a11y.py`, under a millisecond per look), asking only Ghostty: libatspi
  would open a direct connection to every application, which at-spi2-core before
  2.62 never releases, and gnome-shell would spend its frames on the dead ones; on macOS AppleScript's `front window`, when Ghostty is
  frontmost, an `osascript` each time: every second while a session waits or a
  switch is under way, every 5 seconds otherwise. No title, another application, or a title no Claude session has (a
  shell, a dev server): no switch.

The session with the keyboard counts as visited. The watcher lists every session in
Ghostty for the bands (`waiting/sessions.json`), each with its state and whether it
is in the queue, in the `order` the mods pass it (`waiting/order`):

- `tabs` (the default): as Ghostty's tabs, window by window, read from the
  accessibility tree (or AppleScript) and matched to the sessions by title (by name,
  else, for a session without one, by its conversation's title, read from its
  transcript as it grows). Walking every tab is costly: it is read again when the
  sessions or the focused terminal change, else once a minute. A tab's title is its focused pane's, so a session in another pane of it
  shows in no title: the watcher learns its tab when the user moves between the
  panes, one session leaving the titles as another one comes in
  (`waiting/tabs.json`), and lists the panes of a tab by start; sessions of no known
  tab come last;
- `waiting`: `waiting` first, then `done`, each the longest waiting first, then those
  in no known state, then those at work;
- `oldest`, `newest`: by Claude Code's `startedAt`.

A session changing state writes it into the list at once (`signal`), ahead of the
watcher's next look. The mod of each session reads it every
half second. With the `band` option at `above`, every session draws
its band above the prompt: a dot per session in its state's color (a heavy `⭘` in
orange a question, a dotted `◌` in `success` green a finished turn, a heavy `⭘` in `error` red at work), the full one its own,
then Back, the name of the session shown and Next; no band while the session is the
only one. Ctrl+← and Ctrl+→ at the prompt, a draft in it or not, move the band's pick in
place, round the list (Ctrl+Home or Alt+← to the first session, Ctrl+End or Alt+→
to the last, Ctrl+↑ on to the next question, the oldest first (`since` in the list), round them, Ctrl+↓ on to
the next busy session (at work or asking a question), round them, which the band
counts in red from two, the session shown included: `3 sessions working (Ctrl ↓)`;
the keypad's 5 resumes the switches, the band's ↻ Auto with the arrows); the
`keyboard` option picks Shift (`shift-arrow`) or Alt
(`alt-arrow`) instead, or the keypad (`pad`: 4, 6, 7, 9, 0, 5; `ctrl-pad`,
`shift-pad`, `alt-pad` with that modifier), and the band names
the keys it picked. The band offers the questions in orange while another session
asks one: `? NAME, NAME, NAME +N (Ctrl ↑)`, the oldest question first, the names
orange, the rest grey;
`waiting to --answer`, `waiting/answering.json`: once that session goes to work and
no input was seen for a second (still at the keyboard 10 seconds later, the user
stays), the watcher takes the user to the oldest question left, and once none is left back to
the session the chain started from; a turn that ends instead (the question
dismissed or chatted about), or the user gone elsewhere, ends the chain there, before the
hint's dots), and the pick's tab comes to the front once they rest for
0.6 seconds (`cc-ghostty waiting to`): longer than a held key takes to repeat, as a
tab switch would stop the repeat. The mod decides on each key without awaiting
anything (a key's hooks have 50 ms, past which it lands in the box), and a walking
digit that still reaches the empty box is not typed (the keypad's keys alone walk in the empty box only: with a draft, they type). They are dropped for 1.5
seconds after the band goes away by itself, and left to Claude Code while no band
shows; a survey of Claude Code's own takes the
band's place. The band's buttons make the keys' moves, at once (`cc-ghostty waiting to`): ◀ and ▶ go to the session
before or after in the list as shown, round it, the session left going back in the queue. With `band` at `hint` (the default), the terminal draws no band: the same list, as text,
sits at the right end of the line under the prompt, before Claude Code's mode labels,
its dots on the row below, at its right end
(`SessionMode`), the keys walking it, the countdown's spinner after the session it
goes to.

With `auto_switch` on (`all`, or `questions` for `waiting` sessions alone; `off` by
default): when the user has been idle for the delay of the session with the keyboard,
that session does not wait itself and its `auto_switch` is not `off`, the watcher
writes `waiting/pending.json` for the first session of the queue that `auto_switch`
lets it go to: from which session, to which, and when. The mod of the session being
left draws the seconds left and a spinner right of the button of the session it goes
to (Next mostly, Back for a return), which takes the band's color; with `band` at
`switches`, the band shows only then, and for 30 seconds after the last move, until
another key is pressed. Five seconds later, with no input since, the watcher focuses
that session (`present-surface`, AppleScript's `focus`), marks it visited and extends
the round's trail (`waiting/trail.json`, the sessions the switches went through and
where the user stands, cleared once nothing waits). Input in between, any key or mouse move (the idle time drops), a key typed
in that session's prompt or a draft already there (`cc-ghostty waiting cancel`) calls
it off. After a switch, or a switch called off, the next waits for the user to act and
be idle again.

Walking the list from a band shown all the time (`waiting to --pause`, as `back`
and `forward --pause`) pauses the switches for 10 minutes after the last step
(`waiting/by-hand`, dated by its last change), or until `cc-ghostty waiting resume`:
meanwhile both bands say so and offer it, `(5) ↻ Auto` where the countdown would run, and its key
in the empty prompt box presses it. A switch with no input at all for 30 seconds after
it is undone: announced 25 seconds in with the same countdown, the watcher brings the
user back to the session it left and puts the other back in the queue, ringing its
bell again.

The first switch of a round remembers the session it left; once the queue is empty,
the next idle spell announces a switch back to it. `cc-ghostty waiting pause
[DURATION]` holds every switch until then (`waiting/paused-until`), `resume` lifts
it, `cc-ghostty waiting` shows the queue and `cc-ghostty waiting log` what the watcher
decided lately, and why.

A tick that fails (Ghostty or a bus not answering as expected, a state file that
cannot be written) does not stop the watcher: it calls off the switch it announced,
logs one `tick failed` line while the same failure repeats, writes the traceback to
`waiting/watch-error.log` and tries again 1, 2, 4… up to 30 seconds later. After ten
failures in a row it gives up (`watcher gave up`); the next session that changes
state starts another.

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

A mod (Claude Code function hooks, `hooks/register.ts` and the modules it imports,
`hand-over.ts` for this part) adds:

- a `hand_over` tool, whose description has Claude offer the hand-over when you ask
  for work in another repository. What Claude needs to know lives in the tools'
  descriptions rather than in the system prompt, which an organization's plugin may
  keep a person's plugins out of (`prompt.compose`);
- a guard on `Edit`, `Write`, `NotebookEdit` and `Bash`: when one is about to change
  another repository, it asks first, once for each repository a command line changes;
  so does `run_in_terminal` given a `directory` in another repository. Paths are taken
  with their `.` and `..` resolved.
  Reading a repository is no work to hand over: a `Bash` command line is read for the
  places it writes, following its `cd`, `pushd` and `popd` (a subshell's own going
  away with it), each command read past `VAR=value` and wrappers (`env`, `sudo`,
  `timeout`, `nice`, `xargs`, `uv run`, `npx`…; `env -C`): where a writing git command
  works (`commit`, `checkout`, `add`…, `stash` but `stash list`, `tag`, `branch` and
  `worktree` in their writing forms; `git -C`, `--git-dir`, `--work-tree`), where a
  package manager installs (`npm`, `pnpm`, `yarn`, `bun`, `uv`,
  `pip`, `poetry`, `cargo`, `go`; their `--prefix`, `-C`, `--cwd` or `--directory`),
  what a formatter rewrites (`ruff format`, `black`, `prettier --write`, `eslint
  --fix`, `--fix` or `--write` anywhere), the paths `rm`, `mv`, `cp`, `mkdir`, `touch`,
  `chmod`, `ln`, `tee`, `truncate`, `patch`, `sed -i` and `perl -i` are given, and the
  file of an output redirection (not `/dev/null`); text in quotes is no command, a
  substitution (`$( )`, backticks) is one, inside double quotes too. A
  repository in a temporary directory (`/tmp`, `$TMPDIR`: a session's scratchpad, a
  clone made there to read or try something) is left alone.

  The guard is a courtesy, not a boundary (Claude Code's permissions decide what may
  run): it does not see what the text does not say. A word holding a variable or a
  command's output (`rm "$dir"/x`, `` cd `pwd`/x ``) is skipped, and so is the work of
  `eval`, `bash -c`, `make`, scripts, aliases and functions, or a `cd` made by an
  earlier call.

Answer "Keep working here" and neither asks again for that repository in this session,
until an hour goes by without the session touching it; another repository gets its own
question. The choice is kept with the conversation (`$.state`, declared in
`types/ghostty.d.ts`): a reload of the plugin, a resume or a restore keep it too. Tool
calls made together on one repository share one question.

Ask for the work in another tab afterwards ("do it in a new tab", "send it to the api
tab") and that wins: Claude passes `where` to `hand_over`, which puts that answer first
in the question (still asked: a new tab starts a session on Claude's text, and `where`
is Claude's word) and forgets "Keep working here" for that repository, so the next
change to it from this session asks again.

The question shows the task that would be sent: all of it up to 600 characters and
twelve lines, else its beginning, with how many characters of how many that is. The
task itself, in a new tab's prompt as in the message to an open tab, starts with a line
saying which session it comes from and that the user did not type it there.

The question (Claude Code's own dialog, each option saying what it leads to) offers,
depending on what runs:

- **Keep working here**, first: what Claude Code does without the plugin. A question
  dismissed counts as this answer.
- **Send to an open tab**: the Claude sessions already open on that repository (any
  account) are listed; the prompt is delivered to the one you pick, as a message from a
  peer session, and its Ghostty tab comes to the front.
- **Open a new tab**: a session named after the repository (`claude --name api`, or
  `api2`, `api3`… when the name is taken) starts with the prompt.

An answer typed in your own words instead of a choice, to this question as to the
others the mod asks, refuses the tool call that raised it and gives Claude your words:
nothing is handed over, started or remembered, and Claude acts on what you wrote.

Either way, the task ends with how to keep the session that handed it over posted: the
`report_back` tool, with that session's id, a status and a short report, at each
important step (`progress`), when it needs a decision there (`needs-decision`) and once
done (`done`). The tool delivers each report there (`$.session.send`), as a message:
that session tells you about it, brings a decision to you, and once the task is done
goes on with what depended on it. A session without the plugin is told to use
SendMessage instead.

`report_back` delivers only to a session that handed this one a task, whatever id the
model gives: one named by a task message the plugin itself sent from another session
(its `session.receive`: the message starts with the hand-over's heading and comes from
the plugin's own send; a message a model wrote, a report or a relay's event does not
count), or the one a new tab was opened for (`open-tab --handed-over-by`, which the
launcher exports as `CC_GHOSTTY_HANDED_OVER_BY`). The first are kept with the
conversation (`$.state`), so a resumed session keeps them, for a day after the task
came or the last report was delivered. The plugin's name on a message is the sending
session's claim: this keeps one user's sessions from reporting to the wrong one, and
is no protection against another program of the same user.

Worktrees count as their main repository. If anything fails before you answered, the
mod lets the tool call through: it never blocks your work. Once you chose a new tab,
a tab that fails to open (or does not open in time) refuses the call instead, and
Claude is told to ask you: the tab may still open, and the work would be done twice.

The `hand_over` plugin option turns the question off: `here` never asks (no `hand_over`
tool, no guard: the work stays in the session, as without the plugin), `ghostty` asks
only in sessions running in Ghostty; `ask`, the default, asks in every session.
`report_back` stays either way: a session takes tasks whatever its own option.

## Commands to watch or answer

Inside Ghostty, the mod also adds a `run_in_terminal` tool, whose description says when
to use it:
before running a command that keeps running (a dev server, a watcher, `tail -f`), that
you will want to watch (a long build, a deploy), or that needs you (a login, a
password, an interactive tool), Claude asks where it should run: **Run it here**
first (what Claude Code does without the plugin), **Pane on the right**, **Pane below**
or **New tab** (each remembered and restored like any tab cc-ghostty opens). A guard on
`Bash` asks the same when Claude runs a typical such command directly (`npm run dev`,
`docker compose up`, `tail -f`, `ssh host`, `gh auth login`, `make dev`, `tsc
--watch`…). It reads each command of the line (after `&&`, `;`, a newline, inside
`( )`, `$( )` or backticks, after `then`), past `VAR=value` and wrappers (`env`, `sudo`,
`nice`, `uv run`, `npx`…), its program by name whatever its path; text in quotes,
heredocs and comments do not count, nor does a `--watch` among the words `grep`, `echo`
or `git` are given, or after a bare `--` (but for `npm`, `pnpm`, `yarn`, `bun` and their
kin, which hand these words on). A command that ends by itself is let through: `--help`
or `--version`, `--watch=false`, anything under `timeout`,
`ssh host cmd`, `docker compose up -d`, `tail -f log | grep -m1 ready`, a login reading
its secret from stdin. "Run it here" is remembered for that command in this session.

Two more options adjust the commands the guard knows, each entry the first words of a
command, compared word by word past the wrappers: `run_commands_also` adds some
(`just serve` covers `just serve --port 3`, not `just serve-docs`), `run_commands_never`
takes some away (`ssh`); `run_commands_never` wins over `run_commands_also`. From a
shell: `echo '{"run_commands_never": ["ssh"]}' | claude plugin configure
ghostty@cc-ghostty --values-stdin`.

The `run_commands` plugin option (`/plugin configure`) answers for you: `here` (as
without the plugin: no question, no `run_in_terminal` tool), `pane-right`, `pane-down`,
`pane-left`, `pane-up` or `tab`; `ask`, the default, asks. When the request says where
("on the right", "in a new tab"), Claude passes it as the tool's `where`, which wins over
the option and skips the question.

`where` and `run_commands` pick the place, never whether the command runs: that stays
Claude Code's decision for the same command run with Bash. The mod answers
`run_in_terminal`'s permission check (`tool.check`) with Claude Code's verdict on
`Bash(command)` (`$.tool.check`), or on `Bash(cd 'directory' && command)` when the tool
is given a `directory` that is not the session's own, so that leaving the working
directories is judged as it is for Bash. It serves the tool only once the call is
allowed (`tool.run`): a command your rules allow runs unasked, one Claude Code would
ask about brings its permission dialog first (refused where nobody can be asked), one
a deny rule covers never starts. Under the sandbox, an allow that no rule of yours
gives is asked about too: a pane runs outside the sandbox. What is decided for the tool
itself counts first: a refusal stands, and so does a question a rule, a `PreToolUse`
hook, a setting or another plugin raises on `mcp__ghostty__run_in_terminal`, unless
Bash's verdict on the command is a refusal.

That verdict is a query, which runs no `PreToolUse` hook. So before a pane or a tab
starts the command, the mod hands the same line to a `Bash` call of its own
(`$.tool.call`) that it answers itself, nothing run: the `PreToolUse` hooks set on
`Bash`, and other plugins' hooks, see the command as they see one Bash runs. One that
refuses it stops it, one that rewrites it has the pane run the line as rewritten, and
a question one raises is put to you by the mod (Claude Code opens no dialog for a
plugin's own call). A `PreToolUse` hook that allows a command does not spare the
permission dialog here, and auto mode's classifier is not asked: a question is yours
to answer. The `Bash` guard acts once Bash's own check
has let the command run (`tool.run`), and stays out under the sandbox.

## Commands Claude runs without asking

While one of the skills is active, Claude runs these cc-ghostty command lines without
asking, and no other: `ps`, `focus`, `next` and `doctor` with any arguments, `waiting`,
`waiting log`, `waiting resume`, `waiting pause` with or without a duration, and,
written exactly so, `list`, `list --all`, `list --since 72 --all`, `list --scan`,
`list --closed`, `list --closed --all` and `list --since 168`. None opens or closes a
tab or a pane, or runs a command in one: `focus` and `next` bring a tab to the front,
`waiting pause` and `waiting resume` hold and release the automatic switches (`resume`
also starts the watcher when it is not running), the others only read (`list` shows
Claude an excerpt of each interrupted session's last prompt and reply). `open-tab`,
`open-tabs`, `split`, `restore`, `close`, `setup`, the other `waiting` actions and any
other `list` line (a name, `--repo`, `--config-dir`…) meet Claude Code's permission
prompt, which shows the whole command line, unless a rule of yours allows them. A
skill's pre-approval ends at your next message after the turn that invoked it.

## Driving Ghostty

One backend per platform (`src/cc_ghostty/ghostty/`).

### macOS

Ghostty 1.3+ has an AppleScript dictionary: windows, tabs (in order), terminals (with
their title and working directory), and commands to create a window, a tab or a split
running a given command, to focus and to close a terminal. cc-ghostty runs its scripts
with `osascript`, passing every value as an argument rather than in the script text.
AppleScript launches an application it sends a command to: every script but the one
opening tabs starts with `if application "Ghostty" is not running then return ""`, so
reading the layout (the hooks' snapshot, the watcher), focusing, closing or splitting
leaves a Ghostty you quit closed.

- Restoring creates a window running the first session, then one tab per other session.
- A session's terminal is found by its title (Claude Code shows the session name in
  it), else as the only terminal in the session's directory.
- macOS asks once (System Settings > Privacy & Security > Automation) before your
  terminal may control Ghostty. `macos-applescript = false` in Ghostty's config turns
  AppleScript off, and cc-ghostty with it.
- A split opens beside the calling session's terminal, whichever tab is selected,
  then gives the focus back to the terminal that had it. When that terminal cannot
  be told (no title or directory of its own), the split fails and opens nothing;
  from outside any session, it splits the focused terminal.
- A script that fails or does not answer within 30 s ends the command with one line
  (a refused Automation permission is named), and `close` then leaves the session
  recorded as running.
- Process information comes from `ps` (there is no `/proc`): one per process, or,
  for a poll looking at many (the watcher, a tab's launcher, `signal`), one table of
  every process. Claude Code's `procStart` cannot be compared with what `ps` gives,
  so an entry of its live sessions counts only if its process is not younger than
  the entry: after a crash and a reboot, its pid may name another process.

### Linux

Ghostty on Linux has no AppleScript; verified on Ghostty 1.4 (GTK):

- `ghostty +new-tab -e CMD` runs CMD in a new tab of the **focused** window. The D-Bus
  `new-tab` action ignores the command.
  So a tab asked for from a session opens after that session's surface is presented
  (`present-surface`), once: in its window, with several open, not the one last used.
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
  a split, cc-ghostty writes the session's command to a pending script
  (`pane-pending.sh`, with a deadline), points `command` at a dispatcher
  (`ghostty-pane.sh`), reloads the config (D-Bus `reload-config`), brings this
  session's pane to the front, splits its window, waits for the pending script to be
  taken, then empties `command` and reloads again; a script no pane took within
  10 s is taken back and the split fails. The dispatcher takes the pending
  script by renaming it and runs it in a login shell, unless its deadline is past;
  with nothing pending it gives a login shell. A lock keeps two splits apart; a tab
  you would open in that instant would start the session instead of the pane.
- A split killed midway (its terminal closed, the mod's time limit, a shutdown)
  leaves `command` set: new terminals then get the dispatcher's login shell, never a
  stale command. The `SessionStart` hook and `cc-ghostty setup` put the idle config
  back when no split runs, and `cc-ghostty doctor` warns about it.
- Every `gdbus` and `ghostty` call has a time limit (5 s for `gdbus`, 10 s for
  `ghostty +new-tab` and `+new-window`), and the split and tab locks are given up
  after 30 and 45 s: a frozen Ghostty makes `split`, `open-tab`, `open-tabs` and
  `restore` fail with one line rather than wait.
- A split then brings back the tab that was in front before it, when cc-ghostty can
  tell which surface it is: the active window's title is its selected tab's, matched
  to a named Claude session or a command tab (`▶ name`). Neither D-Bus nor AT-SPI
  gives a tab's surface, so a plain shell tab, or a title several tabs share, stays
  behind.
- Which window object (`/com/mitchellh/ghostty/window/N`) holds the active pane comes
  from the accessibility tree (AT-SPI, over the accessibility bus), whose windows
  come in the same order. With a single window, it is not needed.
- The included file also turns off Ghostty's "configuration reloaded" toast
  (`app-notifications = no-config-reload`).

New tabs run Claude by its path: claude-switch's wrapper when installed, else the
`claude` the current session runs, since a login shell may find another one.
