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

/** Whether the session starts with no conversation: not a resumed one, whose name
 * (or lack of one) is the user's. */
async function startsAfresh($: EngineInterface): Promise<boolean> {
  const messages = await $.session.messages({ last: 1 })
  return !('deny' in messages) && messages.length === 0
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
export function nameAfterRepository($: EngineInterface, s: Session): void {
  const naming = startsAfresh($)
    .then(fresh => (fresh ? suggestedName($) : ''))
    .catch(() => '')
  $.clock.after(0, () => void rename($, s, naming))
}
