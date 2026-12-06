---
name: doctor
description: "Check or set up cc-ghostty when tabs or panes fail: 'cc-ghostty doesn't work', 'tabs don't open', 'split doesn't work', 'enable panes', 'check my setup'."
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty doctor:*)"]
---

# Check the setup

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/cc-ghostty` (written `cc-ghostty` below).

```
cc-ghostty doctor
```

Summarize: what is fine in one line, then each `warn` or `FAIL` with what to do:

- Ghostty or `gdbus` missing, Ghostty not on D-Bus (Linux): Ghostty 1.4+ must be
  running; tabs need `ghostty +new-tab`.
- Ghostty.app too old or AppleScript not answering (macOS): Ghostty 1.3+, allow
  Automation for the terminal in System Settings > Privacy & Security, keep
  `macos-applescript` enabled.
- `panes (split)` warning (Linux): offer to run `cc-ghostty setup`, which adds one
  `config-file` include line to Ghostty's config, then to reload Ghostty's config
  (Ctrl+Shift+, by default) or restart Ghostty, as `setup` says.
- `pane config` warning (Linux): a split left its command in cc-ghostty's pane
  config. Unless a split is under way, offer to run `cc-ghostty setup`, which empties
  it.
- `inside Ghostty` warning (`no`): this session's terminal is not Ghostty: no band
  and no automatic switch for it. Run Claude Code in a Ghostty terminal.
- `claude` FAIL (`not found`): no `claude` on `PATH`, so tabs cannot start Claude:
  install Claude Code, or fix `PATH`.
- `config …` warning (`no account`): no account email in that Claude config
  directory (never logged in there, or an API key): its sessions show no account and
  `--account` cannot pick them. Nothing to do for a directory no longer used.
- `hook records` warning (`none yet`): the plugin's hooks have not recorded a session
  yet; new sessions will be, and tabs cc-ghostty opens are remembered anyway.
- `Claude Code` FAIL: update Claude Code to the version shown; the band, the session
  names and the hand-over need it.
- `ghostty` FAIL (Linux): Ghostty older than 1.4, update it.
- `accessibility bus` warning (Linux): without `at-spi2-core` answering, no tab order,
  no automatic switch, no restoring tabs in their windows.
- `idle time` warning: this desktop does not tell how long the user is idle (GNOME
  or macOS needed), so `auto_switch` never fires; offer to turn it off.
- `watcher` warning: run `cc-ghostty waiting log` and summarize its last lines.
- `mod` warning: Claude Code too old, or the plugin not reloaded: `/reload-plugins`
  in each session.
- `tabs` warning: sessions are matched to Ghostty's tabs by the name in the tab's
  title. Sessions sharing a name: `/rename` one. None matched: no tab order, no
  automatic switch, no restoring tabs in their windows.
- `versions` warning: sessions run another plugin version than this cc-ghostty;
  `/reload-plugins` in them, or update the CLI (`uv tool upgrade cc-ghostty`).
- A login shell finding another `claude`: informational, new tabs run the one shown.
