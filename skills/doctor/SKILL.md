---
name: doctor
description: "Check and set up what cc-ghostty relies on (Ghostty, D-Bus or AppleScript, which claude new tabs run, Claude accounts, hook records), and enable panes on Linux. Use when the user says cc-ghostty, its tabs or its panes do not work, or asks to check or set it up: 'cc-ghostty doesn't work', 'tabs don't open', 'split doesn't work', 'set up cc-ghostty', 'enable panes', 'check my setup', 'cc-ghostty doctor'."
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty:*)"]
---

# Check the setup

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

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
  `config-file` include line to Ghostty's config, then restart Ghostty.
- `hook records: none yet`: the plugin's hooks have not recorded a session yet; new
  sessions will be, and tabs cc-ghostty opens are remembered anyway.
- A login shell finding another `claude`: informational, new tabs run the one shown.
