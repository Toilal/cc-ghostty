---
name: sessions
description: "List, go to or close the Claude sessions and command tabs in Ghostty, every account: 'what's running in my tabs', 'go to the api tab', 'which session waits for me', 'pause the switches', 'close the dev server'. Unlike ListAgents, it knows the tabs."
argument-hint: "[ps | focus NAME | next | waiting pause|resume | close NAME]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty ps:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty focus:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty next:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty waiting)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty waiting log)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty waiting pause:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty waiting resume)"]
---

# Running sessions and tabs

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty` (written `cc-ghostty` below).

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
whose turn ended first, among those not visited since (this session left out), and
says which; or says none waits. Run again, it goes to the one after.

## The band and the automatic switches

A band lists the sessions in Ghostty, to walk them with the keyboard: by default as
keys at the right end of the line under the prompt (`band` `hint`); on a line of its
own above the prompt, with buttons to click (`above`); above the prompt only around
automatic switches (`switches`). With `auto_switch` on, cc-ghostty also takes the
user to the sessions waiting for them in turn once idle, after a countdown on the
band. To go along it, or hold the switches ("stop switching tabs", "not now"):

```
cc-ghostty waiting                    # the queue, and whether the switches are paused
cc-ghostty waiting back               # the session before, along the round ("go back")
cc-ghostty waiting forward            # the next one
cc-ghostty waiting pause [DURATION]   # 30m, 2h… (1h by default)
cc-ghostty waiting resume
cc-ghostty waiting log                # what the watcher decided lately, and why
```

The switches are off by default: the plugin's `auto_switch` option turns them on
(`all`, `questions`) or off; `auto_switch_delay` sets the idle seconds (3); `band`
places the band and `order` sorts it. The user sets these options with `/plugin
configure ghostty@cc-ghostty`.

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
