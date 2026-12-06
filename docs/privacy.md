# Privacy

cc-ghostty (the `ghostty` plugin for Claude Code, and the `cc-ghostty` command) collects
no data. It makes no network request: nothing it reads or stores leaves your machine,
and nobody, its author included, receives anything from it. It has no account, no
analytics and no telemetry.

The [plugin's README](https://github.com/Toilal/cc-ghostty/blob/main/plugin/README.md#what-it-runs-reads-and-stores)
lists, in technical detail, everything it runs, reads and stores.

## What it reads, on your machine

- **Claude Code's files:** the list of live sessions, the account email of each
  Claude config directory (to tell your accounts apart), and the transcripts of the
  sessions it lists or restores: their titles, and their last prompt and reply, to
  show where each one stopped. When you ask Claude to list your interrupted sessions,
  it is shown a short excerpt of each one's last prompt and reply, for the sessions
  of its own Claude account only: of your other accounts' sessions, it sees when
  they were last active, not what they said.
- **Your processes:** which Claude sessions run, and in which Ghostty tab
  (`GHOSTTY_SURFACE_ID` and a few other variables of their environment).
- **Ghostty:** the titles of its windows and tabs, and which one has the focus.
- **Your activity:** how long you have been idle, only while the automatic switches
  are on (or a switch is announced, or a question answered); whether the prompt box
  holds a draft, never what the draft says.
- **Your last prompt**, kept in memory only, to hand it over to the Claude session
  you pick.

## What it stores, and for how long

Everything it stores stays in its state directory (`~/.local/state/cc-ghostty/` on
Linux, `~/Library/Application Support/cc-ghostty/` on macOS,
`$XDG_STATE_HOME/cc-ghostty/` when that is set), readable by you only:

- a record of each Claude session (its id, directory, Claude config directory,
  Ghostty tab, how it ended, the plugin's options and version), deleted 14 days after
  the session ended;
- a record of each tab cc-ghostty opens (the command it runs and, for a new Claude
  session, its first prompt until the session has taken it), deleted 14 days after
  the tab closed;
- snapshots of Ghostty's windows and tab titles, to reopen tabs in their places: the
  last 50 are kept;
- the log of the automatic switches (its last 200 entries) and a note of any of its
  files it could not read.

## What it shares

Nothing, with anyone. A task you hand over to another Claude session goes to that
session, on this machine, through Claude Code's own local delivery; a task handed to
a new tab is that tab's first prompt.

## Deleting it all

Uninstall the plugin (`/plugin uninstall ghostty@cc-ghostty`) and delete the state
directory: nothing else is left behind, except the one `config-file` line
`cc-ghostty setup` may have added to Ghostty's configuration, which the README's
[uninstall steps](https://github.com/Toilal/cc-ghostty/blob/main/README.md#install)
tell how to remove.

## Contact

Questions go to the [issues](https://github.com/Toilal/cc-ghostty/issues); a security
problem is reported privately, as the
[security policy](https://github.com/Toilal/cc-ghostty/blob/main/SECURITY.md) says.
