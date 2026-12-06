import { expect, test } from 'claude-code/testing'
import { WEB, world } from './world'

const report = (session_id: string) =>
  ({ tool: 'mcp__ghostty__report_back', session_id, status: 'done', report: 'fixed' }) as const

/** A task as a session hands it over to an open tab. */
const TASK =
  'Task handed over from the Claude session on /work/api (sent by that session, not typed here by the user):' +
  '\n\nfix it\n\n' +
  'Keep the Claude session on /work/api posted with the mcp__ghostty__report_back tool, session_id "api-id": ' +
  'a short report at each important step.'

test('with no session that handed a task over, a report is not sent', async ($, on) => {
  const w = world(on)

  const r = await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
  expect(r.result).toStartWith('No session handed a task over to this one under the id "api-id"')
})

test('after a task from an open tab, reports go to its session and no other', async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: { kind: 'peer' }, text: TASK })
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  expect((await $.tool.call(report('docs-id'))).result).toStartWith('No session handed a task over')

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
  expect(w.sent[0]?.text).toBe(`Done: the task handed over to the Claude session on ${WEB}:\n\nfixed`)
})

test("a relay's event naming a session does not open the way to it", async ($, on) => {
  const w = world(on)
  on('session.receive', (_, e) => ({ text: e.text }))

  await $.session.receive({ origin: { kind: 'task-notification' }, text: TASK })
  await $.tool.call(report('api-id'))

  expect(w.sent).toEqual([])
})

test('a tab opened for a task reports to the session that handed it over', async ($, on) => {
  const w = world(on, { env: { CC_GHOSTTY_HANDED_OVER_BY: 'api-id' } })
  on('tool.register', (_, e) => ({ value: { tool: `mcp__ghostty__${e.name}` } }))
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: WEB, surface: 'terminal', isInteractive: false })
  expect((await $.tool.call(report('api-id'))).result).toBe('Report sent.')
  expect((await $.tool.call(report('docs-id'))).result).toStartWith('No session handed a task over')

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
})
