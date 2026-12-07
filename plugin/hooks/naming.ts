/* A new session named after its repository (`cc-ghostty auto-name`), through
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

/** Runs `/rename` as soon as the session takes commands (not while it starts). */
async function rename($: EngineInterface, s: Session, naming: Promise<string>, attempt = 0): Promise<void> {
  const name = await naming
  if (!name) return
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
  const naming = suggestedName($).catch(() => '')
  $.clock.after(0, () => void rename($, s, naming))
}

/** Notes what the session's start told; once both halves are in, names an
 * interactive session started afresh after its repository. One resumed or forked
 * starts with a conversation, whose name (or lack of one) is the user's. */
export function noteStart($: EngineInterface, s: Session, heard: { interactive?: boolean; source?: string }): void {
  if (heard.interactive !== undefined) s.startedInteractive = heard.interactive
  if (heard.source !== undefined) s.startSource = heard.source
  if (s.namingDecided || s.startedInteractive === undefined || s.startSource === undefined) return
  s.namingDecided = true
  if (s.startedInteractive && s.startSource === 'startup') nameAfterRepository($, s)
}
