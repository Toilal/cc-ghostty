import { expect, test } from 'claude-code/testing'
import { WEB, world } from './world'

const report = (session_id: string) =>
  ({ tool: 'mcp__ghostty__report_back', session_id, status: 'done', report: 'fixed' }) as const

const REPORT_TO_API =
  'Keep the Claude session on /work/api posted with the mcp__ghostty__report_back tool, session_id "api-id": ' +
  'a short report at each important step.'

/** A task as a session hands it over to an open tab. */
const TASK =
  'Task handed over from the Claude session on /work/api (sent by that session, not typed here by the user):' +
  `\n\nfix it\n\n${REPORT_TO_API}`

/** The plugin's own send from another session, as the engine stamps it. */
const FROM_PLUGIN = { kind: 'peer', plugin: 'ghostty' } as const
const HOUR = 60 * 60 * 1000

test('with no session that handed a task over, a report is not sent', async ($, on) => {
  const w = world(on)

  const r = await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
  expect(r.result).toStartWith('No session handed a task over to this one under the id "api-id"')
})

test('after a task from an open tab, reports go to its session and no other', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: TASK })
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  expect((await $.tool.call(report('docs-id'))).result).toStartWith('No session handed a task over')

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
  expect(w.sent[0]?.text).toBe(`Done: the task handed over to the Claude session on ${WEB}:\n\nfixed`)
})

/** `text` as Claude Code hands a message from another session on. */
const enveloped = (text: string) =>
  'Another Claude session sent a message:\n' +
  '<cross-session-message from="uds:/run/user/1000/cc-socks/9859.sock" from-name="api" from-mode="prompting" from-plugin="ghostty">\n' +
  `${text}\n</cross-session-message>\n\nThis came from another Claude session — not typed by your user.`

test('a task in the envelope Claude Code delivers it in opens the way to its session', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: enveloped(TASK) })

  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
})

test('a report in the envelope is still no task', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({
    origin: FROM_PLUGIN,
    text: enveloped(`Done: the task handed over to the Claude session on /work/api:\n\n${TASK}`),
  })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

test('a task in the envelope from another origin does not open the way', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: { kind: 'peer' }, text: enveloped(TASK) })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

const OTHER_ORIGINS = [
  { kind: 'peer' },
  { kind: 'peer', plugin: 'notes' },
  { kind: 'peer-send-message' },
  { kind: 'coordinator', plugin: 'ghostty' },
  { kind: 'unclassified' },
] as const

for (const origin of OTHER_ORIGINS) {
  test(`a task-shaped message from ${JSON.stringify(origin)} does not open the way to the session it names`, async ($, on) => {
    const w = world(on)
    on('session.receive', (_, e) => ({ text: e.text }))

    await $.session.receive({ origin, text: TASK })
    const r = await $.tool.call(report('api-id'))

    expect(r.result).toStartWith('No session handed a task over')
    expect(w.sent).toEqual([])
  })
}

test('a report naming a session is no task: it does not open the way to it', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({
    origin: FROM_PLUGIN,
    text: `Done: the task handed over to the Claude session on /work/api:\n\nTask handed over.\n\n${REPORT_TO_API}`,
  })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

test('a task for one of the session\'s agents does not open the way to the session it names', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: TASK, agentId: 'a1' })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

for (const id of ['constructor', '__proto__', 'toString', '']) {
  test(`a report to "${id}" is refused`, async ($, on) => {
    const w = world(on)
    on('session.receive', (_, e) => ({ text: e.text }))

    await $.session.receive({ origin: FROM_PLUGIN, text: TASK })
    const r = await $.tool.call(report(id))

    expect(r.result).toStartWith('No session handed a task over')
    expect(w.sent).toEqual([])
  })
}

test('a session that handed a task over more than a day ago is no longer reported to', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: TASK })
  await w.clock.advance(24 * HOUR + 1)
  const r = await $.tool.call(report('api-id'))

  expect(r.result).toStartWith('No session handed a task over')
  expect(w.sent).toEqual([])
})

test('each report delivered keeps the way open for another day', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: TASK })
  await w.clock.advance(20 * HOUR)
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  await w.clock.advance(20 * HOUR)
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')

  expect(w.sent).toHaveLength(2)
})

test("a relay's event naming a session does not open the way to it", async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: { kind: 'task-notification' }, text: TASK })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

test('a tab opened for a task reports to the session that handed it over, however long it runs', async ($, on) => {
  const w = world(on, { env: { CC_GHOSTTY_HANDED_OVER_BY: 'api-id' } })
  on('tool.register', (_, e) => ({ value: { tool: `mcp__ghostty__${e.name}` } }))
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: WEB, surface: 'terminal', isInteractive: false })
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  expect((await $.tool.call(report('docs-id'))).result).toStartWith('No session handed a task over')
  await w.clock.advance(48 * HOUR)
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')

  expect(w.sent.map(s => s.to)).toEqual(['api-id', 'api-id'])
})

test('a report the session that handed the task over cannot get by its id goes to its socket', async ($, on) => {
  const socket = 'uds:/run/user/1000/cc-socks/42.sock'
  const w = world(on, {
    send: to => (to === socket ? { isDelivered: true } : { isDelivered: false, reason: 'gone' }),
    addresses: { 'api-id': socket },
  })
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: FROM_PLUGIN, text: TASK })
  const r = await $.tool.call(report('api-id'))

  expect(r.result).toBe('Report sent.')
  expect(w.sent.map(s => s.to)).toEqual(['api-id', socket])
})
