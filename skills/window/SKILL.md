---
name: window
description: "Open a new Ghostty window running a new Claude session on a project, or any command (a dev server, logs, tests). Use when the user asks for a new window: 'open a new window', 'open project <project> in a new window', 'start a Claude session on <project> in a new window', 'run the dev server in a new window', 'nouvelle fenêtre'. For a tab in the current window, use the tab skill; for a pane beside this session, the split skill."
argument-hint: "[PROJECT_OR_DIRECTORY] [--prompt TEXT | --run COMMAND] [--name NAME]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty:*)", "Bash(find:*)", "Bash(ls:*)"]
---

# Open a window

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

```
cc-ghostty open-tab --window [DIRECTORY] [--prompt TEXT | --run COMMAND] [--name NAME]
```

The tab skill's command with `--window`: the same session or command, in the first tab
of a new Ghostty window (`--pane-run` too, for a pane in it). Find the directory, name it and report it as the tab skill
says (`skills/tab/SKILL.md`). With no project named, use the current directory.

The window's tab is remembered like any other: a crash does not lose it (restore
skill), and the sessions skill can list, focus or close it.
