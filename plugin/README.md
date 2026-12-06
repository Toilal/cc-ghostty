# cc-ghostty

**Your Claude Code sessions, at home in [Ghostty](https://ghostty.org).**

You run a dozen Claude Code sessions in Ghostty, one per tab, one per repository, all
at work at once. This plugin lists them all under your prompt, a dot each in its
state's color, and takes you to the one that needs you in one key. Each session stays
on its own repository, tabs and dev servers open from one prompt, and when Ghostty
crashes, they all come back.

*An unofficial plugin, not affiliated with the Ghostty project.*

The features, the demo and the install steps are on the
[website](https://toilal.github.io/cc-ghostty/) and in the
[project's README](https://github.com/Toilal/cc-ghostty/blob/main/README.md).

## Requirements

Claude Code 2.1.332+, Python 3.9+ as `python3` (standard library only), and Ghostty:
1.4+ (GTK) with `gdbus` on Linux, 1.3+ on macOS. Run `/ghostty:doctor` once after
installing: it checks your setup and, on Linux, offers the one-line Ghostty config
panes need. Options are set with `/plugin configure`:
[every option](https://github.com/Toilal/cc-ghostty/blob/main/docs/configuration.md).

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

## License

[MIT](https://github.com/Toilal/cc-ghostty/blob/main/LICENSE)
