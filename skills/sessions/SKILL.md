---
name: sessions
description: "List, switch to and close the Claude sessions (every Claude account) and the command tabs running in Ghostty, with their tab. Prefer it to ListAgents whenever the user speaks of tabs, panes, Ghostty or accounts, or wants to go to or close a session or a dev server. Use when the user says 'what sessions are running', 'list my tabs', 'what's running in my tabs', 'switch to the api tab', 'show me the <project> session', 'close the server tab', 'close session api2', 'stop the dev server'."
argument-hint: "[list | focus NAME | close NAME]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty:*)"]
---

# Running sessions and tabs

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

## List

```
cc-ghostty ps [--repo PATH] [--account TEXT] [--json]
```

Every running Claude session (any account) and every command tab cc-ghostty opened
(`▶ NAME`, SESSION `command`): name, account, whether it runs in Ghostty, directory.
`*` marks this session. Show it as is, or answer the question asked from it.

## Switch to one

```
cc-ghostty focus NAME_OR_ID
```

Brings its Ghostty tab or pane to the front. A command tab is found by its name with
or without the `▶ ` prefix, or by its id with or without `run:` (`ps --json`), even
once its command is over and the tab is left as a shell.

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
