# Troubleshooting

Start with `/ghostty:doctor` in Claude Code (or `cc-ghostty doctor` from a shell): it
checks Ghostty, Claude Code, the accounts, the watcher and the mod, and says what to
do about each warning. Its output masks your home directory and emails, so it can be
pasted into an issue as is.

| Symptom | Cause | Fix |
| --- | --- | --- |
| No band under the prompt | a single Claude session in Ghostty; a session outside Ghostty; `band` set to `switches`, which shows it only around automatic switches | open a second session in Ghostty; set `band` to `hint` or `above` ([options](configuration.md)) |
| No band at all, no session names, no hand-over | a Claude Code older than 2.1.332, or the plugin not loaded in the session | update Claude Code, then `/reload-plugins` |
| The band's keys type characters, or do nothing | Ghostty or GNOME keep them for themselves ([the keys](band.md#keys-that-may-not-reach-claude-code)) | unbind them in Ghostty's config, or pick another `keyboard` |
| `split` refuses: "run `cc-ghostty setup` once" (Linux) | Ghostty's config does not include cc-ghostty's pane config, through which a pane runs a command | `cc-ghostty setup` (or `/ghostty:doctor`, which offers it), then restart Ghostty |
| "cannot tell which Ghostty window is active" (Linux) | several Ghostty windows, and the accessibility bus does not answer | install `at-spi2-core` (there on every desktop); `doctor`'s `accessibility bus` line tells when it answers |
| A new tab stays empty | Ghostty starts a tab's process only once the tab is shown | select the tab |
| A new tab's session runs on the wrong Claude account | a new tab starts on the account a new terminal would pick in its directory ([details](how-it-works.md#account-of-new-sessions)) | turn on `same_account` to use the account of the session opening it |
| No automatic switch | `auto_switch` is `off` (the default); the desktop cannot tell that you are idle (GNOME or macOS needed); switches paused (`waiting pause`, or for 10 minutes after walking the band yourself); another application has the focus; a draft in the prompt | `cc-ghostty waiting` tells whether they are paused, `cc-ghostty waiting log` what the watcher decided and why |
| `restore` finds nothing | the sessions started before the plugin was installed; they stopped over 24 hours ago; they were closed on purpose (`/exit`, a closed tab or window) | `--scan`, `--since HOURS`, `--closed` ([restoring](cli.md#restoring)) |
| `ps` shows `-` as a session's state | the session has not reported a state since the plugin loaded in it (started before it, or not changed state yet) | `/reload-plugins` in it, or restart it; it shows once its state changes |
| `doctor` warns about plugin versions | sessions run another version of the plugin than the CLI you ran | `/reload-plugins` in them, or update the CLI (`uv tool upgrade cc-ghostty`) |
| macOS: nothing opens | macOS was not allowed to let your terminal control Ghostty | System Settings > Privacy & Security > Automation: allow your terminal to control Ghostty; keep Ghostty's `macos-applescript` enabled |

Still stuck? Open an issue at https://github.com/Toilal/cc-ghostty/issues with
`cc-ghostty doctor`'s output and, for the band or the switches, the last lines of
`cc-ghostty waiting log`.
