---
name: restore
description: "Reopen the Claude Code sessions and tabs a crash, a kill or a reboot took down, as Ghostty tabs in their windows and order, or the tabs and windows the user closed. Use when the user says their computer or terminal crashed, rebooted or killed their sessions, or asks to restore, reopen or bring back the sessions and tabs they had open: 'my computer crashed', 'Ghostty crashed', 'restore my sessions', 'reopen everything I had open', 'bring back my tabs', 'relaunch what I was working on', 'reopen the tab I just closed', 'I closed the window by mistake', or to pick up where they left off: 'reprends mon travail', 'back to work this morning', 'after the weekend', 'reopen what I had yesterday'."
argument-hint: "[SESSION...] [--repo PATH] [--all] [--since HOURS] [--summary | --no-summary] [--account TEXT] [--scan | --closed] [--target new-window|current-window]"
allowed-tools: ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty:*)"]
---

# Restore interrupted sessions

The CLI is `python3 ${CLAUDE_PLUGIN_ROOT}/bin/cc-ghostty` (written `cc-ghostty` below).

1. List what would come back:

   ```
   cc-ghostty list $ARGUMENTS
   ```

   It shows the last batch: the sessions and tabs interrupted together, i.e. what one
   crash took down (Claude sessions, and the command tabs cc-ghostty opened, such as dev
   servers). A tab or window the user closed is not interrupted: when they ask to
   reopen what they closed, add `--closed` (the last tab or window closed; with
   `--all`, every one of the last 24 hours).

   When the user names sessions or a project, choose them: their names (or ids)
   right after `list`, written together (`cc-ghostty list api web --since 72`, never
   `list api --since 72 web`), or `--repo PATH` for a project's sessions (its last
   batch; with `--all`, every one of the window). A named session is looked for in
   the whole `--since` window, not only the last batch. A name that matches nothing
   exits 1 with one line saying so: look further back with `--since`, or try
   `--closed` or `--scan`.

   When the user picks up their work the next morning or after a weekend, add
   `--since 168`: the last batch of the past week, the evening Ghostty was quit or
   the computer shut down.

   Each session comes with where it stopped (`last active`, the last prompt
   `asked`, Claude's last text `replied`) when even the latest one stopped working
   over an hour ago, i.e. the user comes back to their work rather than after a crash.
   `--summary` or `--no-summary` forces it either way, when the user asks.

2. If the list is empty, retry with `--all` (every interrupted session of the last 24
   hours; not with names, which already look through the whole window), `--since 72
   --all` (further back), then `--scan` (sessions started before cc-ghostty was
   installed, found from their transcripts), then `--closed --all`: when
   Ghostty kept running, what went away was closed, not crashed (a closed window looks
   like a crash to the user). With `--closed`, an empty list sends you the other way:
   sessions started before cc-ghostty recorded their Ghostty count as interrupted, so
   retry without it. Say which one found them.

3. Show the list in a short table (time, name or title, directory); with the
   summaries, add a column saying in a few words where each session stopped and what
   was next, from `asked` and `replied`. When the user
   asked to bring everything back, go on; otherwise ask before reopening.

4. Reopen them, with the same options as the list that found them:

   ```
   cc-ghostty restore $ARGUMENTS
   ```

   Each comes back in its window, in its tab's place, resumed where it stopped (same
   conversation, directory and Claude account). Their windows are new ones, except
   when this session's window holds no other tab (one opened after a reboot to ask
   for the restore): that window takes the first window's tabs. `--target
   current-window` puts them all in the current window, `--target new-window` all in
   new windows: pass one only when the user asks.

5. Report in one line how many came back and where, as the command prints it.
   Sessions whose directory is gone are skipped (the command says so): mention them.
