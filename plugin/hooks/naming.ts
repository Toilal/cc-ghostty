/* A new session named after its repository (`cc-tty auto-name`), through
 * `/rename`. */

import type { EngineInterface } from 'claude-code'
import { cli } from './cli'
import type { Session } from './session'

const RENAME_RETRY_MS = 250
const RENAME_ATTEMPTS = 40

/** The name this session should take (its repository's), empty to keep its own. */
async function suggestedName($: EngineInterface): Promise<string> {
  return (await cli($, ['auto-name'])).trim()
}

/** Whether the session's start told it resumed or forked a conversation. */
function resumed(s: Session): boolean {
  return s.startSource !== undefined && s.startSource !== 'startup'
}

/** Runs `/rename` as soon as the session takes commands (not while it starts). */
async function rename($: EngineInterface, s: Session, naming: Promise<string>, attempt = 0): Promise<void> {
  const name = await naming
  if (!name || resumed(s)) return
  try {
    s.autoRenames.add(name)
    await $.command.run({ command: 'rename', args: name })
  } catch {
    if (attempt < RENAME_ATTEMPTS) {
      $.clock.after(RENAME_RETRY_MS, () => void rename($, s, naming, attempt + 1))
    }
  }
}

/** Names the session as early as possible: the name is worked out while the session
 * starts, and `/rename` runs the moment the session takes commands. */
function nameAfterRepository($: EngineInterface, s: Session): void {
  $.clock.after(0, () => {
    if (resumed(s)) return
    void rename($, s, suggestedName($).catch(() => ''))
  })
}

/** Names an interactive session after its repository as it starts, unless it
 * resumed or forked a conversation, whose name (or lack of one) is the user's.
 * `classic.SessionStart` tells which when it arrives first; an organization's
 * plugin may keep it from this one, and `auto-name` then reads it from the
 * session's record (the `SessionStart` command hook's). */
export function noteStart($: EngineInterface, s: Session, heard: { interactive?: boolean; source?: string }): void {
  if (heard.interactive !== undefined) s.startedInteractive = heard.interactive
  if (heard.source !== undefined) s.startSource = heard.source
  if (s.namingDecided || s.startedInteractive === undefined) return
  s.namingDecided = true
  if (s.startedInteractive && !resumed(s)) nameAfterRepository($, s)
}
