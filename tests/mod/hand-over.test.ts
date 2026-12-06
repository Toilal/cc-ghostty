import { expect, test } from 'claude-code/testing'
import { API, opened, tab, world } from './world'

const HAND_OVER = 'mcp__ghostty__hand_over'
const TASK = 'fix the login test'
const GONE = { isDelivered: false, reason: 'gone' } as const
const HEADING = 'Task handed over from the Claude session on /work/web (sent by that session, not typed here by the user):'
const EDIT = { tool: 'Edit', file_path: `${API}/a.py`, old_string: 'a', new_string: 'b' } as const
const IN_WORDS = 'No, do not touch that repository'
const MINUTE = 60_000

const handOver = (where?: 'new-tab' | 'open-tab', prompt = TASK) => ({
  tool: HAND_OVER,
  repo_path: API,
  prompt,
  ...(where ? { where } : {}),
}) as const

test('to a new tab, open-tab runs once with the task as one argument', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab'] })

  const r = await $.tool.call(handOver())

  expect(r.result).toBe(
    `Handed over to a new Ghostty tab on ${API}. Do not do that work here: that session reports back here as it goes.`,
  )
  expect(w.asked.map(q => q.options)).toEqual([['Keep working here', 'Open a new tab']])
  expect(opened(w)).toHaveLength(1)
  const [command] = opened(w)
  expect(command).toHaveLength(4)
  expect(command?.slice(0, 2)).toEqual(['open-tab', API])
  expect(command?.[2]).toStartWith(`--prompt=${HEADING}\n\n${TASK}\n\nKeep the Claude session on /work/web posted`)
  expect(command?.[2]).toContain('mcp__ghostty__report_back tool, session_id "web-id"')
  expect(command?.[2]).toContain('Without that tool, send the reports with SendMessage to that session.')
  expect(command?.[3]).toBe('--handed-over-by=web-id')
})

test('to a new tab on a bare repository, open-tab runs in the worktree the route names', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab'], directory: '/work/api-feature' })

  await $.tool.call(handOver())

  expect(opened(w)[0]?.slice(0, 2)).toEqual(['open-tab', '/work/api-feature'])
})

test('a task starting with a dash stays one --prompt= argument', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab'] })

  await $.tool.call(handOver('new-tab', '--name=api do it'))

  expect(w.asked).toHaveLength(1)
  expect(opened(w)[0]?.[2]).toStartWith(`--prompt=${HEADING}\n\n--name=api do it\n\n`)
})

test('to an open tab, the task is sent to its session, whose tab comes to the front', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab'] })

  const r = await $.tool.call(handOver())

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
  expect(w.sent[0]?.text).toStartWith(`${HEADING}\n\n${TASK}\n\nKeep the Claude session on /work/web posted`)
  expect(opened(w)).toEqual([['focus', 'api-id']])
  expect(r.result).toBe(
    `Handed over to the open Claude tab "api (api)" on ${API}. Do not do that work here: that session reports back here as it goes.`,
  )
})

test('a failing open-tab denies the call with the failure', async ($, on) => {
  world(on, { answers: ['Open a new tab'], failing: ['open-tab'] })

  const r = await $.tool.call(handOver())

  expect(r).toEqual({
    deny:
      `cc-ghostty: the hand-over failed: the user chose a new Ghostty tab for the work on ${API}, which could not ` +
      'be opened (cc-ghostty: open-tab failed). Do not do that work from this session: ask the user how to proceed.',
  })
})

test('through the guard, a new tab that fails to open denies the edit, and nothing is kept here', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab', 'Keep working here'], failingOnce: ['open-tab'] })

  const r = await $.tool.call(EDIT)

  expect(r.deny).toStartWith(`cc-ghostty: the hand-over failed: the user chose a new Ghostty tab for the work on ${API}`)
  expect(r.deny).toEndWith('ask the user how to proceed.')
  expect(w.passed).toEqual([])

  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')
  expect(w.asked).toHaveLength(2)
})

test('through the guard, a new tab that never opens denies the edit once its time is up', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab'], hanging: ['open-tab'] })

  let denied: string | undefined
  const call = $.tool.call(EDIT).then(r => {
    denied = r.deny
  })
  await w.clock.settle()
  await w.clock.advance(MINUTE)
  await call

  expect(denied).toStartWith('cc-ghostty: the hand-over failed')
  expect(w.passed).toEqual([])
})

test('a task of three lines shows whole in the question', async ($, on) => {
  const w = world(on, { answers: ['Keep working here'] })
  const task = 'Fix the login test.\nRun the suite.\nOpen a pull request.'

  await $.tool.call(handOver(undefined, task))

  expect(w.asked[0]?.question).toBe(`This is work on api, outside web, with this task:\n\n${task}\n\nWhere should it be done?`)
})

test('a long task shows its beginning, how much of it that is, and that the rest is sent', async ($, on) => {
  const w = world(on, { answers: ['Open a new tab'] })
  const task = `Fix the login test. ${'x'.repeat(1000)} Then delete the old fixtures.`

  await $.tool.call(handOver(undefined, task))

  const question = w.asked[0]?.question ?? ''
  expect(question).toStartWith(
    `This is work on api, outside web, with a task whose first 600 characters of ${task.length} follow (the rest is sent too):\n\nFix the login test. xxx`,
  )
  expect(question).toEndWith('x…\n\nWhere should it be done?')
  expect(question).not.toContain('Then delete the old fixtures.')
  expect(opened(w)[0]?.[2]).toContain('Then delete the old fixtures.')
})

test('a task of many short lines shows its first twelve', async ($, on) => {
  const w = world(on, { answers: ['Keep working here'] })
  const lines = Array.from({ length: 30 }, (_, i) => `step ${i + 1}`)

  await $.tool.call(handOver(undefined, lines.join('\n')))

  expect(w.asked[0]?.question).toContain('step 12…')
  expect(w.asked[0]?.question).not.toContain('step 13')
})

test('an answer in the user\'s own words denies the hand-over with them, and keeps nothing here', async ($, on) => {
  const w = world(on, { answers: [IN_WORDS, 'Keep working here'] })

  const r = await $.tool.call(handOver())

  expect(r.deny).toContain(`answered in their own words: "${IN_WORDS}"`)
  expect(opened(w)).toEqual([])

  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')
  expect(w.asked).toHaveLength(2)
})

test('through the guard, an answer in the user\'s own words denies the edit, and the next one asks again', async ($, on) => {
  const w = world(on, { answers: [IN_WORDS, IN_WORDS] })

  expect((await $.tool.call(EDIT)).deny).toContain(`"${IN_WORDS}"`)
  expect((await $.tool.call(EDIT)).deny).toContain(`"${IN_WORDS}"`)

  expect(w.asked).toHaveLength(2)
  expect(w.passed).toEqual([])
  expect(opened(w)).toEqual([])
})

test('an answer in the user\'s own words to which tab gets the task sends nothing', async ($, on) => {
  const w = world(on, { sessions: [tab('api'), tab('api2')], answers: ['Send to an open tab', 'the one I use for reviews'] })

  const r = await $.tool.call(handOver())

  expect(r.deny).toContain('"the one I use for reviews"')
  expect(w.sent).toEqual([])
})

test('a dismissed question keeps the work here for the hour, as "Keep working here" does', async ($, on) => {
  const w = world(on, { answers: [undefined] })

  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')
  expect((await $.tool.call(EDIT)).result).toBe('Edit ran')

  expect(w.asked).toHaveLength(1)
})

test('undelivered: no focus, and the user is asked again, told which tab and why', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Keep working here'], send: () => GONE })

  const r = await $.tool.call(handOver())

  expect(opened(w)).toEqual([])
  expect(w.asked[1]).toEqual({
    question: 'api (api) could not be reached (gone). Where should the work on api be done?',
    options: ['Keep working here', 'Open a new tab'],
  })
  expect(r.result).toBe(
    'The user wants this done here, in this session. Go ahead with it. ' +
      'The task could not be delivered to the open Claude tab "api (api)" (gone).',
  )
})

test('undelivered, then a new tab: open-tab runs with the task', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Open a new tab'], send: () => GONE })

  const r = await $.tool.call(handOver())

  expect(opened(w).map(c => c.slice(0, 2))).toEqual([['open-tab', API]])
  expect(opened(w)[0]?.[2]).toStartWith(`--prompt=${HEADING}\n\n${TASK}`)
  expect(r.result).toStartWith(
    `Handed over to a new Ghostty tab on ${API}. The task could not be delivered to the open Claude tab "api (api)" (gone).`,
  )
})

test('a send that rejects is asked again too, not a failed hand-over', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Keep working here'], send: () => 'reject' })

  const r = await $.tool.call(handOver())

  expect(w.asked).toHaveLength(2)
  expect(w.asked[1]?.question).toStartWith('api (api) could not be reached (')
  expect(opened(w)).toEqual([])
  expect(r.result).toStartWith('The user wants this done here, in this session. Go ahead with it.')
})

test('a dismissed second question keeps the work here', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', undefined], send: () => GONE })

  const r = await $.tool.call(handOver())

  expect(w.asked).toHaveLength(2)
  expect(r.result).toStartWith('The user wants this done here, in this session. Go ahead with it.')
})

test('where open-tab is offered first, and asked again after a failure', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Keep working here'], send: () => GONE })

  const r = await $.tool.call(handOver('open-tab'))

  expect(w.sent).toHaveLength(1)
  expect(w.asked[0]?.options[0]).toBe('Send to an open tab')
  expect(w.asked.map(q => q.question).slice(1)).toEqual([
    'api (api) could not be reached (gone). Where should the work on api be done?',
  ])
  expect(r.result).toContain('(gone)')
})

test('an unreachable tab leaves the others to pick from', async ($, on) => {
  const w = world(on, {
    sessions: [tab('api'), tab('api2')],
    answers: ['Send to an open tab', 'api (api)', 'Send to an open tab'],
    send: to => (to === 'api-id' ? GONE : { isDelivered: true }),
  })

  const r = await $.tool.call(handOver())

  expect(w.sent.map(s => s.to)).toEqual(['api-id', 'api2-id'])
  expect(w.asked.map(q => q.options)).toEqual([
    ['Keep working here', 'Send to an open tab', 'Open a new tab'],
    ['api (api)', 'api2 (api)'],
    ['Keep working here', 'Send to an open tab', 'Open a new tab'],
  ])
  expect(opened(w)).toEqual([['focus', 'api2-id']])
  expect(r.result).toStartWith(
    `Handed over to the open Claude tab "api2 (api)" on ${API}. The task could not be delivered to the open Claude tab "api (api)" (gone).`,
  )
})

test('through the guard, undelivered then kept here: the edit goes through, and is remembered', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Keep working here'], send: () => GONE })
  const edit = { tool: 'Edit', file_path: `${API}/a.py`, old_string: 'a', new_string: 'b' } as const

  expect((await $.tool.call(edit)).result).toBe('Edit ran')
  expect((await $.tool.call(edit)).result).toBe('Edit ran')

  expect(opened(w)).toEqual([])
  expect(w.asked).toHaveLength(2)
  expect(w.passed).toEqual(['Edit', 'Edit'])
})

test('through the guard, undelivered then a new tab: the edit is denied, naming the tab', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Open a new tab'], send: () => GONE })

  const r = await $.tool.call({ tool: 'Write', file_path: `${API}/a.py`, content: '' })

  expect(r.deny).toStartWith(
    `cc-ghostty: the user handed the work on ${API} over to a new Ghostty tab on ${API}, with their last prompt. ` +
      'The task could not be delivered to the open Claude tab "api (api)" (gone). ',
  )
  expect(opened(w).map(c => c[0])).toEqual(['open-tab'])
  expect(w.passed).toEqual([])
})

const SOCKET = 'uds:/run/user/1000/cc-socks/42.sock'
/** A session of another Claude account: Claude Code reaches it at its socket only. */
const otherAccount = (to: string) => (to === SOCKET ? { isDelivered: true as const } : GONE)

test('a tab Claude Code cannot reach by its id gets the task at its socket', async ($, on) => {
  const w = world(on, {
    sessions: [tab('api')],
    answers: ['Send to an open tab'],
    send: otherAccount,
    addresses: { 'api-id': SOCKET },
  })

  const r = await $.tool.call(handOver())

  expect(w.sent.map(s => s.to)).toEqual(['api-id', SOCKET])
  expect(w.ran).toContainEqual(['address', 'api-id'])
  expect(w.asked).toHaveLength(1)
  expect(r.result).toStartWith(`Handed over to the open Claude tab "api (api)" on ${API}.`)
})

test('a tab reached by its id is not looked up by its socket', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab'], addresses: { 'api-id': SOCKET } })

  await $.tool.call(handOver())

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
  expect(w.ran.filter(args => args[0] === 'address')).toEqual([])
})

test('with no socket either, the tab is unreachable for the reason its id gave', async ($, on) => {
  const w = world(on, { sessions: [tab('api')], answers: ['Send to an open tab', 'Keep working here'], send: () => GONE })

  const r = await $.tool.call(handOver())

  expect(w.sent.map(s => s.to)).toEqual(['api-id'])
  expect(r.result).toContain('"api (api)" (gone)')
})
