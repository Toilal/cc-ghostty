---
name: tab
description: "Open a Ghostty tab or window on a project, running a new Claude session or a command: 'open api in a new tab', 'new window for web', 'run the dev server in a tab', 'each project in its own tab'. For a pane, the split skill."
argument-hint: "[PROJECT_OR_DIRECTORY] [--window] [--prompt TEXT | --run COMMAND] [--name NAME] [--pane-run COMMAND]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty ps:*)", "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty focus:*)", "Bash(find:*)", "Bash(ls:*)"]
---

# Open a tab or a window

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

```
cc-ghostty open-tab [DIRECTORY] [--window] [--prompt TEXT | --run COMMAND] [--name NAME]
                    [--pane-run COMMAND [--pane-name NAME] [--pane-direction right|down|left|up]
                                        [--pane-beside tab|previous|NAME]]...
```

- No `--run`: a new Claude session, named after the repository (`api`, then `api2` when
  taken). `--prompt` gives its first prompt (a self-contained task).
- `--run "COMMAND"`: runs that shell command instead (dev server, logs, tests), in a tab
  titled `▶ NAME`; `--name` names it (default: the command).
- DIRECTORY defaults to the current directory.
- `--window`: the same, in the first tab of a new Ghostty window, when the user asks
  for a window ("new window for web", "nouvelle fenêtre"); `--pane-run` too, for a
  pane in it.
- `--pane-run "COMMAND"`: also opens, inside the new tab, a pane running that command.
  The options after it are that pane's: `--pane-name` names it, `--pane-direction`
  places it (`right`), `--pane-beside` picks the terminal it splits: `tab` (the tab's
  own, e.g. the Claude session), `previous` (the pane opened before it, the default)
  or an earlier pane's name. A pane without one of them takes the previous pane's
  value. Repeat for more panes; the call returns once the tab and all its panes are
  open. Each split halves the terminal it splits.

## Tabs with a pane each

When each tab should get a pane too ("each project in its own tab, with its dev server
on the right"), open every tab complete before the next one:

1. Work out each pane's command yourself first, as the split skill says (README,
   `package.json`…), and name it after the repository and its role (`api-server`).
   Do not leave the pane to the new session's `--prompt`: sessions would split in
   their own time, in any order.
2. Open them all with one plan, in the order given: write the JSON to `cc-ghostty
   open-tabs -` on stdin (a heredoc). Each tab opens, then its panes, before the next.

   ```
   cc-ghostty open-tabs - <<'EOF'
   [
     {"dir": "/abs/path/api", "panes": [{"run": "python3 -m api", "name": "api-server"}]},
     {"dir": "/abs/path/web", "panes": [{"run": "npm run dev", "name": "web-server"},
                                        {"run": "npm test -- --watch", "name": "web-tests", "direction": "down"}]}
   ]
   EOF
   ```

   A tab takes `dir`, and optionally `name`, `prompt` or `run` (as the options above);
   a pane takes `run`, and optionally `name`, `direction` and `beside` (default: the
   previous pane's; `right` and `previous` for the first). `{"window": true, "tabs": [...]}` opens them in a
   new window. The whole plan is checked before anything opens; once all is open, the
   focus comes back to this session's tab.

## Find the directory

When the user names a project rather than a path:

1. Check the running sessions first: `cc-ghostty ps --json` (their `repo` and `cwd`).
2. Else look where the user keeps their projects: beside the current repository and
   beside each running session's `repo`, in the folders holding them (PARENT below,
   each one once):

   ```
   find PARENT... -maxdepth 2 -type d -name 'NAME' 2>/dev/null
   ```

3. Else look under the usual roots, preferring git repositories:

   ```
   find ~/projects ~/src ~/code ~/dev -maxdepth 3 -type d -name 'NAME' 2>/dev/null
   ```

   Also try the name with other separators (`my-app`, `my_app`).
4. One match: use it. Several: ask which one, listing them. None: ask for the path.

## After opening

Say in one line what opened and its name. On `cc-ghostty: Ghostty cannot be driven
here: …`, nothing opened: tell the user what is missing, and offer the command to run
by hand (the same call with `--dry-run` prints it). If a session already runs on that project
(`cc-ghostty ps --repo DIRECTORY`), say so and offer `cc-ghostty focus NAME` instead of
a second session, unless the user asked for a new one.

Every tab opened this way, a new window's included, is remembered: a crash does not lose it (restore skill), and
the sessions skill can list, focus or close it.
