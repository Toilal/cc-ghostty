---
name: split
description: "Open a Ghostty pane beside this session, running a command or a new Claude session: 'run the app in a pane on the right', 'start the server below', 'split right'. For a tab or a window, the tab skill."
argument-hint: "right|down|left|up [DIRECTORY] [--run COMMAND | --prompt TEXT] [--name NAME]"
---

# Open a pane beside this session

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty` (written `cc-ghostty` below).

```
cc-ghostty split right|down|left|up [DIRECTORY] [--run COMMAND | --prompt TEXT] [--name NAME]
```

The pane opens next to this session's pane: `right`, `down` (below), `left` or `up`
(above), whatever language the request is in; with none given, use `right`.
DIRECTORY defaults to the current directory.

- `--run "COMMAND"` runs a shell command in the pane, titled `▶ NAME` (`--name`).
- Without `--run`, the pane holds a new Claude session (`--prompt` for its first task).

## "The application", "the server", "the tests"

Work out the command from the project, in this order, and say which one you picked:

1. The project's CLAUDE.md, README or docs (a "run", "dev", "start" section).
2. `package.json` scripts: `dev`, then `start`, then `serve` (with the package manager
   its lockfile names: `pnpm`, `yarn`, `bun` or `npm run`).
3. `Makefile` targets `run`, `dev`, `serve`, `start`.
4. `pyproject.toml` scripts or a `__main__`, `manage.py runserver`, a `Procfile`.
5. `docker compose up` when a compose file holds the app.

For tests, the project's test command (`npm test`, `uv run pytest`, `make test`…). If
nothing fits or it is ambiguous, ask. Name the pane after the repository and its role,
so panes of several projects tell apart: `--name api-server`, `--name web-tests`,
`--name design-logs`.

## Errors

- "Ghostty cannot be driven here: …": nothing opened. Tell the user what is missing,
  and offer the command to run by hand (the same call with `--dry-run` prints it).

- On Linux, an error ending "run `cc-ghostty setup` once, then reload Ghostty's config
  or restart it":
  offer to run `cc-ghostty setup` (it adds one include line to Ghostty's config), then
  to reload Ghostty's config (Ctrl+Shift+, by default) or restart Ghostty, as `setup`
  says, and to open the command in a new tab meanwhile (tab skill).
- Panes are remembered like tabs: a crash does not lose them (restore skill).
