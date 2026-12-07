import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'
import { API, WEB, routes, world } from './world'
import type { Setup, World } from './world'

const EDIT = { tool: 'Edit', file_path: `${API}/a.py`, old_string: 'a', new_string: 'b' } as const
const IN_GHOSTTY = { GHOSTTY_SURFACE_ID: '0x2a' }

/** A session starting in /work/web: the tools it registers, the commands it runs. */
async function started(
  $: Engine,
  on: On,
  setup: Setup & { source?: 'startup' | 'resume' | null } = {},
): Promise<World & { tools: string[] }> {
  const w = world(on, { answers: ['Keep working here'], ...setup })
  const tools: string[] = []
  on('tool.register', (_, e) => {
    tools.push(e.name)
    return { value: { tool: `mcp__cc-tty__${e.name}` } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('classic.SessionStart', () => ({}))
  await $.session.start({ cwd: WEB, surface: 'terminal', isInteractive: true })
  // null: another plugin keeps the event from this one.
  if (setup.source !== null) await $.classic.SessionStart({ source: setup.source ?? 'startup' })
  await w.clock.advance(1000)
  return { ...w, tools }
}

test('by default, hand_over is registered and an edit in another repository asks', async ($, on) => {
  const w = await started($, on)

  expect(w.tools).toContain('hand_over')
  await $.tool.call(EDIT)
  expect(w.asked).toHaveLength(1)
})

test('hand_over here: no tool, no question, no route', { options: { hand_over: 'here' } }, async ($, on) => {
  const w = await started($, on)

  expect(w.tools).not.toContain('hand_over')
  expect(w.tools).toContain('report_back')
  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')
  expect(w.asked).toEqual([])
  expect(routes(w)).toEqual([])
})

test('hand_over terminal, outside a supported terminal: as here', { options: { hand_over: 'terminal' } }, async ($, on) => {
  const w = await started($, on)

  expect(w.tools).not.toContain('hand_over')
  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')
  expect(w.asked).toEqual([])
  expect(routes(w)).toEqual([])
})

test('hand_over terminal, in Ghostty: as ask', { options: { hand_over: 'terminal' } }, async ($, on) => {
  const w = await started($, on, { env: IN_GHOSTTY })

  expect(w.tools).toContain('hand_over')
  await $.tool.call(EDIT)
  expect(w.asked).toHaveLength(1)
})

test('an unknown hand_over value asks, as the default', { options: { hand_over: 'never' } }, async ($, on) => {
  const w = await started($, on)

  expect(w.tools).toContain('hand_over')
  await $.tool.call(EDIT)
  expect(w.asked).toHaveLength(1)
})

test('by default, a new session is named after its repository', async ($, on) => {
  const w = await started($, on)

  expect(w.ran.map(args => args[0])).toContain('auto-name')
  expect(w.commands).toEqual(['rename'])
})

test('a resumed session keeps its name: no auto-name process, no /rename', async ($, on) => {
  const w = await started($, on, { source: 'resume' })

  expect(w.ran.map(args => args[0])).not.toContain('auto-name')
  expect(w.commands).toEqual([])
})

test('a new session is named even when another plugin keeps classic.SessionStart from this one', async ($, on) => {
  const w = await started($, on, { source: null })

  expect(w.ran.map(args => args[0])).toContain('auto-name')
  expect(w.commands).toEqual(['rename'])
})

test('auto_name off: no auto-name process, no /rename', { options: { auto_name: false } }, async ($, on) => {
  const w = await started($, on)

  expect(w.ran.map(args => args[0])).not.toContain('auto-name')
  expect(w.commands).toEqual([])
})
