/* "Keep working here": the repositories the user chose to work on from this session,
 * kept with the transcript. */

import type { EngineInterface } from 'claude-code'

const KEPT_HERE = { plugin: 'ghostty', key: 'keptHere' } as const

/** How long "Keep working here" holds for a repository this session leaves alone. */
const KEEP_HERE_MS = 60 * 60 * 1000

/** Whether the user chose to work on `root` from this session and touched it within
 * KEEP_HERE_MS; touching it renews the choice. */
export async function keepsHere($: EngineInterface, root: string): Promise<boolean> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  const now = await $.clock.now()
  const touched = value[root]
  if (touched === undefined || now - touched > KEEP_HERE_MS) return false
  await keepHere($, root, now)
  return true
}

export async function keepHere($: EngineInterface, root: string, now?: number): Promise<void> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  const at = now ?? (await $.clock.now())
  await $.state.set(KEPT_HERE, { ...value, [root]: at }, { lasts: 'transcript' })
}

export async function forgetKeptHere($: EngineInterface, root: string): Promise<void> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  if (!(root in value)) return
  const { [root]: _forgotten, ...others } = value
  await $.state.set(KEPT_HERE, others, { lasts: 'transcript' })
}
