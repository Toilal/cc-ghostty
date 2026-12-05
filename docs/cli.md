# Command line reference

The plugin runs `bin/cc-ghostty` from its own folder. To use the CLI from a shell,
install it with `uv tool install cc-ghostty` (or `pipx install cc-ghostty`). Each command
has `--help`.

## Sessions

```sh
cc-ghostty ps                         # running sessions: name, account, state, tab, repository
cc-ghostty ps --repo ~/src/api --json # only one repository's, as JSON
cc-ghostty ps --account work.com      # only one Claude account's (email match)
cc-ghostty focus api2                 # bring a session's tab to the front (name or id)
cc-ghostty next                       # ... the next one waiting for you: a question first
cc-ghostty waiting                    # the sessions waiting for you, the band's queue
cc-ghostty waiting pause 2h           # no automatic switch for two hours (1h by default)
cc-ghostty waiting resume             # switch again
cc-ghostty waiting back               # back along the band's round (forward: ahead)
cc-ghostty waiting log                # what the watcher decided lately, and why
cc-ghostty waiting log --full         # ... home paths and terminal titles unmasked
cc-ghostty waiting reload             # every session with the band reloads its plugins
cc-ghostty close api2                 # close its tab; not offered by restore afterwards
cc-ghostty close api2 --keep-shell    # stop Claude only, keep the tab and its shell
cc-ghostty open-tab ~/src/api --prompt "fix the login test"   # new tab, session "api"
cc-ghostty split right ~/src/api      # a new session in a pane right of this one
cc-ghostty split down                 # ... below it, in the current directory
cc-ghostty open-tab ~/src/api --run "npm run dev"     # a tab running a command
cc-ghostty open-tab ~/src/api --window                # ... in a new window
cc-ghostty open-tab ~/src/api --pane-run "npm run dev" --pane-name api-server
                                     # a session tab, then a pane on its right running
                                     # the command; returns once both are open
cc-ghostty open-tab ~/src/api --pane-run "npm run dev" --pane-name api-server \
  --pane-run "npm test -- --watch" --pane-name api-tests --pane-direction down
                                     # repeated: the --pane-* options after a --pane-run
                                     # are that pane's; a missing one is the previous
                                     # pane's (right, beside the previous pane)
cc-ghostty open-tab ~/src/api --pane-run "npm run dev" --pane-direction left \
  --pane-beside tab --pane-run "npm test -- --watch" --pane-direction right
                                     # both split the tab's Claude: one each side
cc-ghostty open-tabs plan.json       # several tabs from a JSON plan (- for stdin),
                                     # each complete with its panes before the next
cc-ghostty split down --run "docker compose logs -f" --name logs
```

`--run` runs a shell command instead of Claude; `--name` names the tab (`▶ logs`),
which `ps`, `focus` and `close` then know it by. Every tab cc-ghostty opens, Claude or
command, is remembered and restored after a crash; a command that ended by itself
(or with Ctrl-C) is not restarted.

Where Ghostty cannot be driven (Linux: no `ghostty` or `gdbus`; macOS: no `osascript`
or Ghostty.app), `open-tab`, `open-tabs` and `split` open nothing and record nothing:
they exit 1 with one line on stderr naming what is missing. `--dry-run` prints the
commands they would run, Ghostty or not.

`ps` shows each session's STATE: `working`, `waiting` (a question or a permission to
answer) or `done` (its turn is over), `-` for a session started before the plugin
was loaded. `next` brings to the front the tab of the session that has waited longest
for an answer, else the one whose turn ended first. With the CLI installed (`uv tool
install cc-ghostty`), bind it to a desktop keyboard shortcut (GNOME: Settings,
Keyboard, Custom Shortcuts): Ghostty's own keybindings cannot run a command.

An `open-tabs` plan is a list of tabs, or `{"window": true, "tabs": [...]}` to open
them in a new window:

```json
[
  {"dir": "~/src/api", "panes": [{"run": "npm run dev", "name": "api-server"}]},
  {"dir": "~/src/web", "prompt": "fix the login test",
   "panes": [{"run": "npm run dev", "name": "web-server"},
             {"run": "npm test -- --watch", "name": "web-tests", "direction": "down"}]}
]
```

A tab takes `dir` (default `.`), and optionally `name`, `prompt` or `run`, as `open-tab`
does; a pane takes `run`, and optionally `name`, `direction` and `beside` (`tab`,
`previous` or an earlier pane's name), as the `--pane-*` options. The whole plan is
checked before anything opens, and the focus comes back to the terminal that ran
`open-tabs` once all is open. Each split halves the terminal it splits; after the
last pane of a tab, cc-ghostty evens its panes out on macOS (AppleScript `perform
action "equalize_splits"`). Ghostty's D-Bus offers no such action on Linux.

On Linux, `split` needs a one-time `cc-ghostty setup` (then restart Ghostty): it adds
one `config-file` include line to Ghostty's config. See
[how it works](how-it-works.md#linux).

## In Claude Code

The plugin's skills turn plain requests into these commands; each is also a slash
command (`/ghostty:<skill> [arguments]`).

| Skill | Asked as | Runs |
| --- | --- | --- |
| `restore` | "my PC crashed, bring back everything I had open" | `list`, then `restore` |
| `tab` | "open project `<project>` in a new tab", "run npm run dev in a tab" | `open-tab` (finds the project's directory) |
| `window` | "open project `<project>` in a new window" | `open-tab --window` |
| `split` | "run the app in a pane on the right", "run the tests below" | `split --run` (works out the project's run command) |
| `sessions` | "what's running in my tabs", "go to the api tab", "which session waits for me?", "close the dev server" | `ps`, `focus`, `next`, `close` |
| `doctor` | "cc-ghostty doesn't work", "set up panes" | `doctor`, `setup` |

## Restoring

```sh
cc-ghostty list                       # interrupted sessions of the last batch
cc-ghostty restore                    # reopen them as tabs, in their windows
cc-ghostty restore --account work.com # only sessions of a Claude account (email match)
cc-ghostty restore --all              # every interrupted session of the last 24 hours
cc-ghostty restore --since 72 --all   # ... of the last 72 hours
cc-ghostty restore --target current-window  # all in the current window
cc-ghostty restore --target new-window      # all in new windows
cc-ghostty restore --dry-run          # print the commands only
cc-ghostty list --scan                # sessions started before the plugin was installed
cc-ghostty restore --closed           # reopen the last tab or window closed on purpose
cc-ghostty list --since 168           # the next morning or after a weekend: the last batch of the week
cc-ghostty list --summary             # where each stopped: last activity, prompt, reply
cc-ghostty list --closed --all        # every tab closed on purpose in the last 24 hours
```

`list` and `restore` tell where each session stopped (last activity, last prompt,
Claude's last text) when even the latest one stopped working over an hour ago: back the
next day rather than after a crash. `--summary` and `--no-summary` force it.

See [how restoring works](how-it-works.md#remembering-sessions) for what counts as
interrupted and for `--scan`.

## Checking the setup

```sh
cc-ghostty doctor         # Ghostty, Claude Code, accounts, the watcher and the mod
cc-ghostty doctor --full  # ... home paths and emails unmasked
cc-ghostty setup          # Linux: let split open panes (one include line in Ghostty's config)
```

`doctor` checks, read-only: Ghostty (its version, D-Bus and the accessibility bus on
Linux, Ghostty.app and AppleScript on macOS), the pane include, which `claude` new
tabs run and its version, the Claude accounts, the hook records, the idle time
`auto_switch` needs, whether the watcher runs and the mod reports the sessions'
states, and whether the running sessions' plugin is this cc-ghostty's version. It
exits 1 on a `FAIL` only.

`doctor` and `waiting log` print what an issue needs: by default, the home directory
shows as `~`, an email as `j…@e….com`, a `login@host` terminal title as `…@…`, so
their output can be pasted as is. `--full` prints them raw; the log file itself is
kept raw.

## Internal

`hook` (the plugin's hooks), `route` (used by the mod to find a repository's
sessions), `signal` (the mod recording whether a session works or waits), `watch`
(the watcher behind the band, started by `signal`) and `waiting cancel`, `id`, `to`,
`start` and `where` (the mod's band) are not meant to be run by hand.
