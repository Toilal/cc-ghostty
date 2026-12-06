# <img src="https://raw.githubusercontent.com/Toilal/cc-ghostty/develop/.claude-plugin/icon.png" alt="" width="40" align="top"> [cc-ghostty](https://toilal.github.io/cc-ghostty/)

**Your Claude Code sessions, at home in [Ghostty](https://ghostty.org).**

[![PyPI](https://img.shields.io/pypi/v/cc-ghostty?cacheSeconds=3600)](https://pypi.org/project/cc-ghostty/)
[![Python](https://img.shields.io/pypi/pyversions/cc-ghostty?cacheSeconds=3600)](https://pypi.org/project/cc-ghostty/)
[![CI](https://github.com/Toilal/cc-ghostty/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Toilal/cc-ghostty/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Toilal/cc-ghostty/blob/main/LICENSE)

[![cc-ghostty at work: one prompt opens every tab, a task goes to its repository's session, Ctrl and the arrows walk the sessions](https://toilal.github.io/cc-ghostty/media/cc-ghostty-demo.gif)](https://toilal.github.io/cc-ghostty/)

*One prompt opens every tab; a task goes to its repository's session; Ctrl and the
arrows walk the sessions, follow those at work and answer the one that asks
([MP4](https://toilal.github.io/cc-ghostty/media/cc-ghostty-demo.mp4)).*

You run a dozen Claude Code sessions in Ghostty, one per tab, one per repository, all
at work at once. Which one is asking you something? Which one is done? cc-ghostty
lists them all under your prompt, a dot each in its state's color, and takes you to
the one that needs you in one key. Each session stays on its own repository, tabs and
dev servers open from one prompt, and when Ghostty crashes, they all come back.

*An unofficial plugin, not affiliated with the Ghostty project.*

## Install

In Claude Code:

```
/plugin marketplace add Toilal/cc-ghostty
/plugin install ghostty@cc-ghostty
```

That's it: sessions started from now on are remembered (sessions already running can
still be found after a crash: *"restore my sessions"* falls back to scanning
transcripts). Then run `/ghostty:doctor` once: it checks your setup and, on Linux,
offers the one-line Ghostty config panes need. You get the latest release (`main`);
GitHub shows `develop`, where the next one is prepared.

**After installing:** run `/reload-plugins` in the session you installed from, or
start a new one; sessions you start from then on load the plugin. In Ghostty, a new
session is renamed after its repository as it starts (`api`), and once a second
session is open there, the band of your sessions shows at the right end of the line
under the prompt. On macOS, the first time cc-ghostty drives Ghostty (soon after a
session starts in it), macOS asks to let your terminal control Ghostty: allow it.

For the shell commands too:

```sh
uv tool install cc-ghostty    # or: pipx install cc-ghostty
```

**Requirements:** a recent Claude Code (2.1.332+, for the mod: the part of the plugin
that runs inside each session, names it, shows the band of your sessions and hands
work over), Python 3.9+ as `python3` (standard library only;
on macOS, the one that comes with the Xcode Command Line Tools is enough), and

- **Linux:** Ghostty 1.4+ (GTK) and `gdbus`; for the band's tab order, the automatic
  switches and restoring tabs in their windows and order, the accessibility bus
  (`at-spi2-core`, there on every desktop); for the automatic switches, GNOME, which
  tells how long you have been idle;
- **macOS:** Ghostty 1.3+, driven through its AppleScript support: macOS asks once to
  let your terminal control Ghostty.

Where Ghostty cannot be driven (not installed, or `gdbus` or `osascript` missing),
restore prints the commands to run instead of opening tabs; from another terminal,
it opens Ghostty windows.

Options (the band, its keys, the automatic switches, where commands run…) are set
with `/plugin configure ghostty@cc-ghostty`:
[every option](https://github.com/Toilal/cc-ghostty/blob/main/docs/configuration.md).
Something off?
[Troubleshooting](https://github.com/Toilal/cc-ghostty/blob/main/docs/troubleshooting.md).

**Updating:** updates come with releases. From a shell:

```sh
claude plugin marketplace update cc-ghostty
claude plugin update ghostty@cc-ghostty       # then restart Claude Code
uv tool upgrade cc-ghostty                    # or: pipx upgrade cc-ghostty
```

**Uninstalling:**

1. `claude plugin uninstall ghostty@cc-ghostty` (or `/plugin uninstall
   ghostty@cc-ghostty` in Claude Code), then `claude plugin marketplace remove
   cc-ghostty`.
2. `uv tool uninstall cc-ghostty` (or `pipx uninstall cc-ghostty`), if you installed
   the CLI.
3. On Linux, if you ran `cc-ghostty setup`: delete these two lines from Ghostty's
   config (`~/.config/ghostty/config.ghostty` or `~/.config/ghostty/config`, under
   `$XDG_CONFIG_HOME` when set):

   ```
   # cc-ghostty: lets it open panes running a command (cc-ghostty split)
   config-file = ?<state directory>/ghostty-pane.conf
   ```

4. Delete the state directory: `~/.local/state/cc-ghostty` on Linux,
   `~/Library/Application Support/cc-ghostty` on macOS, `$XDG_STATE_HOME/cc-ghostty`
   when `XDG_STATE_HOME` is set. The `?` of the include line makes it optional:
   Ghostty ignores it once the file is gone.

## Features

### 🪟 Tabs, panes and dev servers from one prompt

> *"Open each project in its own tab, with its dev server in a pane on the right."*

Claude writes the plan, cc-ghostty carries it out one tab at a time, in the window of
the session that asked: the tab, then its panes, then the next tab, and brings you
back to the tab you asked from. Every tab and pane it opens is remembered: a crash
takes none of them away, dev servers included.

And when Claude is about to start something that keeps running, that you will want to
watch, or that needs you (a dev server, `tail -f`, a login, an interactive tool), it
asks first, in Claude Code's own question dialog:

> Where should `npm run dev` run?
> **Run it here** · **Pane on the right** · **Pane below** · **New tab**

The first answer is what Claude Code does without the plugin. Tired of the question?
The `run_commands` plugin option picks for you: `here`, `pane-right`, `pane-down`,
`pane-left`, `pane-up` or `tab` (`ask` by default); `run_commands_also` and
`run_commands_never` add commands to those it knows or take some away (`just serve`,
`ssh`). Say where in your request ("start the server on the right") and that wins over
both. Where a command goes is the plugin's
question, whether it runs stays Claude Code's: a command it would ask about with Bash
is asked about first, one it would refuse never starts. Stop a dev server (Ctrl-C) and its
pane stays, a shell with the command in its history: Up brings it back, to run it
again (bash and zsh).

### 🧭 One repository, one session

Ask Claude for work in another repository and cc-ghostty steps in before anything is
touched, offering a hand-over: the task sent to that repository's Claude session.

> This is work on **api**, outside **web**, with this task: … Where should it be done?
> **Keep working here** · **Send to an open tab** · **Open a new tab**

Send the task to the Claude tab already open on that repository and it comes to the
front, or start a fresh session in a new tab: it keeps the session that sent it posted,
at each important step and once done. Keep working here and it stops asking about
that repository until an hour goes by without this session touching it. Your sessions stay focused, and so do their contexts.
The `hand_over` plugin option asks only in Ghostty (`ghostty`) or never (`here`).

Every new session is named after its repository as it starts (`api`, then `api2`…),
so the band, tabs, `/resume` and `cc-ghostty ps` tell them apart at a glance. Resumed
and restored sessions keep their own name; the `auto_name` option turns it off.

### ⏭️ Walk your sessions

As soon as a second Claude session is open in Ghostty, a band at the right end of the
line under the prompt, where Claude Code shows its modes, lists them all, in the order
of Ghostty's tabs; walking the band is going from session to session with its keys:

<img src="https://raw.githubusercontent.com/Toilal/cc-ghostty/develop/docs/media/band.svg" alt="The band under the prompt: the sessions before and after this one, 3 sessions working, a question from api, a dot per session" width="560">

Each dot is a session, the disc yours: orange asks you something, red is at work, a
dotted green ring finished its turn. The questions waiting show in orange, and how
many sessions are at work (`3 sessions working`; a single one when it is not yours).

Typed at the prompt, even with a draft in it:

| Keys | Take you to |
|---|---|
| Ctrl+← Ctrl+→ | the session before or after, round the list |
| Ctrl+↑ | the questions waiting: answer them all, one after the other, then back where you were |
| Ctrl+↓ | the next session at work, to keep an eye on your agents |

Hold a key to run along the list: the tab comes to the front once you let go. Plugin
options pick other keys (`keyboard`: Shift or Alt with the arrows, or the numeric
keypad), another order (`order`: the sessions waiting for you first, or by start), or
a band of its own above the prompt, with buttons to click (`band`). Every key and
option, and the keys Ghostty or GNOME may keep for themselves:
[the band](https://github.com/Toilal/cc-ghostty/blob/main/docs/band.md).

### 🔔 Know which one needs you

A session that finishes its turn, asks you a question or needs a permission rings its
Ghostty tab: a 🔔 shows in the tab's title until you visit it, and the window asks for
attention. No sound unless you turned Ghostty's bell audio on. The `notify` plugin
option chooses what rings: `all` (the default), `questions` (only questions and
permissions, not finished turns) or `off`.

### 🤖 Taken to them once you are idle

Turn on `auto_switch` (`all`, or `questions` for questions and permissions only) and,
once you stop typing for a few seconds, the band counts down to the next session
waiting for you, then the watcher (cc-ghostty's one background process, which follows
your sessions in Ghostty) takes you there; once none is left, back where you were. Any
key calls it off, a draft in the prompt keeps you where you are, and it never leaves
a session that asks you something. Walking the band yourself pauses the switches
for 10 minutes after your last step, then they resume by themselves. Not now? `cc-ghostty waiting pause 1h`. It needs
GNOME on Linux (or macOS) to tell that you are idle; the details are in
[the band](https://github.com/Toilal/cc-ghostty/blob/main/docs/band.md#taken-to-them-once-you-are-idle).

### 🔁 Pick up where you left off: after a crash, the next morning, on Monday

One command reopens every session you had open **in its window, in its tab's place**,
resumed where it stopped: same conversation, same directory, same Claude account.

- **After a crash or a reboot:** everything Ghostty took down with it, back in seconds.
- **The next morning, or after the weekend:** quit Ghostty or shut the laptop down in
  the evening, and the next day the same command brings back yesterday's tabs, telling
  you where each session stopped (your last prompt, Claude's last answer) so you know
  what was next.

Sessions you closed on purpose stay closed, closing a tab or a window included, and
sessions still running elsewhere are left alone. Closed one by mistake? `--closed`
reopens the last tab or window you closed.

> *"My PC crashed, bring back everything I had open."*
>
> *"Good morning! Reopen yesterday's sessions."*
>
> *"Back from the weekend: where was I?"*

### 🗂️ All your sessions, one command away

```sh
cc-ghostty ps                 # every running session: name, account, state, repository
cc-ghostty focus api          # jump to its tab
cc-ghostty next               # jump to the session waiting for you
cc-ghostty waiting pause 1h   # no automatic switch for an hour
cc-ghostty close api2         # close its tab for good
cc-ghostty split right ~/api  # a new session in a pane on the right
cc-ghostty split down --run "npm run dev"   # or any command: a dev server, logs…
```

Or just ask Claude: *"open `<project>` in a new tab"*, *"run the app in a pane on the
right"*, *"run the tests below"*, *"go to the api tab"*, *"close the dev server"*. The
plugin's skills know the commands, so Claude never has to read their help.

### 👥 Multi-account aware

Work and personal Claude accounts side by side (several `CLAUDE_CONFIG_DIR`)? Each
session is restored, listed and opened under its own account. A new Claude tab starts
on the account a new terminal in its directory would pick (claude-switch, direnv, a
shell hook) or, with the `same_account` plugin option, on the account of the session
opening it.

## What it runs, reads and stores

Everything stays on your machine: cc-ghostty makes no network request and sends
nothing anywhere.

- **Hooks.** `SessionStart`, `Stop` and `SessionEnd` run
  `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty hook …`, which records the session
  (id, directory, `CLAUDE_CONFIG_DIR`, Claude's pid, Ghostty tab) and how it ended. When
  the watcher does not run, the first two also start a background snapshot of
  Ghostty's windows and tab titles: at most every 3 seconds as a session starts,
  every 20 seconds after a turn. A hook never fails a session: errors are swallowed.
- **The mod** (`hooks/register.ts` and the modules it imports, loaded by
  `hooks/hooks.json`):
  - names each new session you start yourself after its repository, by running
    `/rename` (resumed and restored sessions keep theirs);
  - adds three tools, `hand_over`, `report_back` (a handed-over task's progress,
    questions and end, sent back to the session that handed it over) and
    `run_in_terminal`, whose descriptions tell Claude when to use them;
  - asks you before Edit, Write, NotebookEdit or Bash changes another repository
    (reading one is not asked about), and
    before Bash runs a command that keeps running or needs you (a dev server, a
    login); a failure of its own lets the tool call through, but a new tab you chose
    that then fails to open refuses it;
  - has a command bound for a pane or a tab meet what the same command run with Bash
    meets: your permission rules and mode, and the `PreToolUse` hooks set on `Bash`;
    it reads Claude Code's `sandbox` setting, since a pane or a tab runs outside the
    sandbox: in a sandboxed session the `Bash` guard stays out of the way and
    `run_in_terminal` asks unless one of your permission rules allows the command;
  - records whether the session works, waits for an answer or finished its turn, as
    Claude Code tells it, ringing the tab's bell (the BEL character written to its
    terminal) when it starts waiting;
  - shows the band of the sessions under the prompt (or above it, `band` at `above`);
  - keeps your last prompt in memory, to hand it over to the Claude session you pick
    (`$.session.send`, local; to a session of another Claude account, through that
    session's socket in `$XDG_RUNTIME_DIR/cc-socks/`); a task handed to a new tab is
    that tab's first prompt, written to its record (see below);
  - writes the time of your last keystroke in the prompt box to its state directory,
    which the watcher counts as input, as it does any key, and runs
    `/reload-plugins` in each session when you run `cc-ghostty waiting reload`;
  - runs `scripts/cc-ghostty` for the machine work (finding sessions, opening tabs, panes).
- **The watcher** (`cc-ghostty watch`, one per machine) runs in the background while
  sessions are open in Ghostty: it starts as one starts or changes state there, and
  stops once none is left. A watcher of an earlier version is asked to step down for
  the new one, and stopped (`SIGTERM`) when it predates that request.
- **What it reads:** the focused Ghostty window's title, read by the watcher every
  second (every 5 seconds on macOS while no session waits for you), and the titles of
  Ghostty's windows and tabs for the layout snapshots: on Linux from the
  accessibility tree, over a local connection to the D-Bus session and accessibility
  buses, asking Ghostty alone; how long you have been idle (GNOME's idle monitor,
  IOKit on macOS), only while `auto_switch` is on, a switch is announced or a question
  is being answered; Claude Code's live sessions (`<config dir>/sessions/*.json`), the
  transcripts of the sessions it lists or restores (titles, and the last prompt and
  reply for "where you stopped"), the account email in `.claude.json`, and the
  environment of Claude processes (their Ghostty tab, through `GHOSTTY_SURFACE_ID`).
  When Claude lists interrupted sessions for you, it is shown a short excerpt of each
  one's last prompt and reply, the sessions of your other Claude accounts included.
- **What it stores:** session, tab, layout and session state records in its state
  directory: `~/.local/state/cc-ghostty/` on Linux, `~/Library/Application
  Support/cc-ghostty/` on macOS, `$XDG_STATE_HOME/cc-ghostty/` when that is set.
  A tab's record holds the command the tab runs, and the first prompt of a Claude
  tab (`--prompt`, a task handed over) until its session has taken it.
  Records are deleted 14 days after their session or tab ended, and only the
  last 50 layout snapshots are kept.
- **What it runs:** `ghostty` and `gdbus` on Linux, and `bash` on a script it writes
  to its state directory, run as a new window's first tab to open the others;
  `osascript`, `ioreg` (idle time), `ps` and `sysctl` (boot time) on macOS, and
  `defaults` and `pgrep` in `doctor`; `claude` to start or resume sessions in the tabs it opens, each tab's
  command through your login shell (`$SHELL -l`). To find the account a new Claude
  tab starts on (unless `same_account` is on), it runs `direnv exec <dir>` when
  direnv is installed and, when that sets nothing, your `$SHELL -i` in the
  directory: the directory's `.envrc` (as direnv allows it) and your shell's
  startup files run.
- **What it stops:** only when you ask to close a session or a command tab
  (`cc-ghostty close`, the `sessions` skill): `SIGTERM` to its Claude process and, to
  close its tab on Linux, `SIGKILL` to the other processes of that tab.
- **What it changes:** nothing in Claude Code's settings or permission rules. While
  one of its skills is active, Claude runs without asking a few cc-ghostty commands
  that open or close no tab or pane (listing sessions, bringing a tab to the front,
  pausing the automatic switches, `doctor`), [listed
  here](https://github.com/Toilal/cc-ghostty/blob/main/docs/how-it-works.md#commands-claude-runs-without-asking);
  every other one meets Claude Code's permission prompt.
  `cc-ghostty setup` (offered by `/ghostty:doctor`, on Linux) adds one `config-file`
  include line to Ghostty's config, so panes can run a command.

Found a security problem? Report it privately, as the
[security policy](https://github.com/Toilal/cc-ghostty/blob/main/SECURITY.md) says.

## Learn more

- [Website](https://toilal.github.io/cc-ghostty/): the demo video and the features at a glance
- [The band](https://github.com/Toilal/cc-ghostty/blob/main/docs/band.md): every key
  and option, the automatic switches
- [Command line reference](https://github.com/Toilal/cc-ghostty/blob/main/docs/cli.md)
- [Configuration](https://github.com/Toilal/cc-ghostty/blob/main/docs/configuration.md):
  every plugin option and environment variable, the state directory
- [Troubleshooting](https://github.com/Toilal/cc-ghostty/blob/main/docs/troubleshooting.md):
  symptoms, causes and fixes
- [How it works](https://github.com/Toilal/cc-ghostty/blob/main/docs/how-it-works.md):
  what counts as interrupted, the hand-over, driving Ghostty on Linux and macOS
- [Development](https://github.com/Toilal/cc-ghostty/blob/main/docs/development.md):
  setup, running your working copy as the plugin, releases
- [Changelog](https://github.com/Toilal/cc-ghostty/blob/main/CHANGELOG.md)

> **Status:** early. Daily-driven on Linux; macOS support is new: issues and ideas are
> welcome.

## License

MIT
