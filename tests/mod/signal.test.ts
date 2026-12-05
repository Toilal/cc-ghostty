import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'

/** A `signal` process the test ends, by hand: the state it records, and how it ends. */
type Held = { state: string; end: (outcome: 'exits' | 'fails') => void }

const RAN = { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }

/** Holds each `signal` process the mod starts until the test ends it. */
function holdSignals(on: On): { held: Held[]; clock: ReturnType<typeof mock.clock> } {
  const held: Held[] = []
  const clock = mock.clock(on, { now: 1_000_000 })
  on('session.id', () => ({ value: 'web-id' }))
  on('session.state', (_, e) => ({ status: e.status }))
  on('process.run', (_, e) => {
    const [, , command, state = ''] = e.argv
    if (command !== 'signal') return { value: RAN }
    return new Promise(resolve => {
      held.push({ state, end: outcome => resolve(outcome === 'exits' ? { value: RAN } : { deny: 'timed out' }) })
    })
  })
  return { held, clock }
}

const WAITING = { status: 'waiting', waitingFor: 'permission prompt' } as const
const BUSY = { status: 'busy' } as const
const IDLE = { status: 'idle' } as const

test('one signal at a time: the changes raised meanwhile send the latest, once the first ended', async ($, on) => {
  const { held, clock } = holdSignals(on)

  await $.session.state(WAITING)
  await $.session.state(BUSY)
  await $.session.state(IDLE)
  await clock.settle()
  expect(held.map(h => h.state)).toEqual(['waiting'])

  held[0]?.end('exits')
  await clock.settle()
  expect(held.map(h => h.state)).toEqual(['waiting', 'done'])

  held[1]?.end('exits')
  await clock.settle()
  expect(held).toHaveLength(2)
})

test('waiting, busy, waiting: a second question signals waiting again', async ($, on) => {
  const { held, clock } = holdSignals(on)

  await $.session.state(WAITING)
  await $.session.state(BUSY)
  await $.session.state(WAITING)
  await clock.settle()
  held[0]?.end('exits')
  await clock.settle()

  expect(held.map(h => h.state)).toEqual(['waiting', 'waiting'])
})

test('a signal that fails does not stop the next one', async ($, on) => {
  const { held, clock } = holdSignals(on)

  await $.session.state(BUSY)
  await clock.settle()
  held[0]?.end('fails')
  await clock.settle()
  await $.session.state(WAITING)
  await clock.settle()

  expect(held.map(h => h.state)).toEqual(['working', 'waiting'])
})

test('the state hook answers before its signal process ends', async ($, on) => {
  const { held } = holdSignals(on)

  expect(await $.session.state(BUSY)).toEqual({ status: 'busy' })
  expect(held).toHaveLength(1)
})
