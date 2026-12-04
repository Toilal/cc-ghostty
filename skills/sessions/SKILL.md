---
name: sessions
description: "List, switch to and close the Claude sessions (every Claude account) and the command tabs running in Ghostty, with their tab. Prefer it to ListAgents whenever the user speaks of tabs, panes, Ghostty or accounts, or wants to go to or close a session or a dev server. Use when the user says 'what sessions are running', 'list my tabs', 'what's running in my tabs', 'switch to the api tab', 'show me the <project> session', 'which session is waiting for me', 'go to the next session that needs me', 'stop switching tabs for an hour', 'pause the automatic switches', 'go back to the previous session', 'close the server tab', 'close session api2', 'stop the dev server'."
argument-hint: "[list | focus NAME | next | waiting pause|resume | close NAME]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty:*)"]
---

# Running sessions and tabs

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

## List

```
cc-ghostty ps [--repo PATH] [--account TEXT] [--json]
```

Every running Claude session (any account) and every command tab cc-ghostty opened
(`▶ NAME`, SESSION `command`): name, account, state, whether it runs in Ghostty,
directory. STATE is `working`, `waiting` (a question or a permission to answer),
`done` (its turn is over, it waits for a prompt) or `-` (not known).
`*` marks this session. Show it as is, or answer the question asked from it.

## Switch to one

```
cc-ghostty focus NAME_OR_ID
```

Brings its Ghostty tab or pane to the front. A command tab is found by its name with
or without the `▶ ` prefix, or by its id with or without `run:` (`ps --json`), even
once its command is over and the tab is left as a shell.

## Go to the next one waiting

```
cc-ghostty next
```

Brings to the front the tab of the session waiting longest for an answer, else the one
whose turn ended first (this session left out), and says which; or says none waits.

## The band and the automatic switches

A band above every prompt lists the sessions waiting for the user, to walk them;
with `auto_switch` on, cc-ghostty also takes the user to them in turn once idle,
after a countdown on that band. To go along it, or hold the switches ("stop switching
tabs", "not now"):

```
cc-ghostty waiting                    # the queue, and whether the switches are paused
cc-ghostty waiting back               # the session before, along the round ("go back")
cc-ghostty waiting forward            # the next one
cc-ghostty waiting pause [DURATION]   # 30m, 2h… (1h by default)
cc-ghostty waiting resume
```

The switches are off by default: the plugin's `auto_switch` option (`/plugin`,
ghostty, options) turns them on (`all`, `questions`) or off; `auto_switch_delay` sets
the idle seconds (3). The band stays in every session unless `band` is `switches` (around a switch only)
or `hint` (as text at the right end of the line under the prompt).

## Close one

```
cc-ghostty close NAME_OR_ID [--keep-shell]
```

Closes its tab or pane and records the end as deliberate, so a later restore leaves it
closed; `cc-ghostty restore --closed` (restore skill) reopens it if the user changes
their mind. `--keep-shell`
stops it but keeps the tab and its shell. It refuses to close this session.

Confirm before closing unless the user named exactly what to close. When a name
matches nothing or several, the command says so: show `cc-ghostty ps` and ask.
