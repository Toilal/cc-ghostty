import { expect, test } from 'claude-code/testing'
import { askingIndexes, bandModel, nextWorking, position, questionsLabel, reason } from '../../hooks/band-model'
import type { Walked } from '../../hooks/band-model'

const trail = (states: string[], index = 0, extra: Partial<Walked> = {}): Walked => ({
  sessions: states.map((_, i) => `s${i}`),
  names: states.map((_, i) => `n${i}`),
  states,
  index,
  movedAt: 0,
  byHand: false,
  ...extra,
})

test('position: the full dot is the session shown, the others in their state', () => {
  expect(position(trail(['', 'done', 'working', 'waiting'])).map(d => d.text).join('')).toBe('●◌⭘⭘')
  expect(position(trail(['', 'waiting'])).map(d => d.color)).toEqual([undefined, '#FF8C00'])
  expect(position(trail(Array(21).fill(''), 4))).toEqual([{ text: '5/21' }])
})

test('the questions waiting elsewhere, the oldest first', () => {
  const t = trail(['waiting', 'waiting', 'done', 'waiting', 'waiting', 'waiting'], 0, { since: [1, 30, 0, 10, 20, 40] })
  expect(askingIndexes(t)).toEqual([3, 4, 1, 5])
  expect(questionsLabel(t)).toBe('? n3, n4, n1 +1')
  expect(questionsLabel(trail(['', 'done']))).toBe('')
})

test('nextWorking goes round from the session picked', () => {
  const t = trail(['', 'working', 'done', 'waiting'])
  expect(nextWorking(t, null)).toBe(1)
  expect(nextWorking(t, 's1')).toBe(3)
  expect(nextWorking(t, 's3')).toBe(1)
  expect(nextWorking(trail(['', 'done']), null)).toBe(-1)
})

test('reason says why a switch is announced', () => {
  expect(reason({ toName: 'api', kind: 'waiting', seconds: 3, frame: 0 })).toBe('api waits for your answer')
  expect(reason({ toName: 'api', kind: 'done', seconds: 3, frame: 0 })).toBe('api finished its turn')
})

test('no band while this session is alone and nothing is announced', () => {
  expect(bandModel(null, null, 'ctrl-arrow', null)).toBeNull()
  expect(bandModel(trail(['']), null, 'ctrl-arrow', null)).toBeNull()
})

test('the sessions around this one, with their keys', () => {
  const m = bandModel(trail(['', 'done', 'working'], 1), null, 'ctrl-arrow', null)
  expect(m?.back).toEqual({ name: 'n0', label: '(Ctrl ←) ◀ n0', marked: false })
  expect(m?.forth).toEqual({ name: 'n2', label: 'n2 ▶ (Ctrl →)', marked: false })
  expect(m?.here).toBe('n1')
  expect(m?.working).toEqual(['1 session working', '(Ctrl ↓)'])
  expect(m?.countdown).toBeNull()
  expect(m?.typed).toBe(false)
})

test('an announced switch counts down at its button, or names a target elsewhere', () => {
  const t = trail(['', 'waiting', 'done', 'done'], 0)
  const next = bandModel(t, { toName: 'n1', kind: 'waiting', seconds: 4, frame: 0 }, 'pad', null)
  expect(next?.forth.marked).toBe(true)
  expect(next?.countdown).toEqual({ target: null, text: '⠋ 4s' })
  expect(next?.why).toBe('n1 waits for your answer')
  const back = bandModel(t, { toName: 'n3', kind: 'return', seconds: 2, frame: 1 }, 'pad', null)
  expect(back?.back.marked).toBe(true)
  const elsewhere = bandModel(t, { toName: 'n2', kind: 'done', seconds: 2, frame: 0 }, 'pad', null)
  expect(elsewhere?.countdown?.target).toBe('n2')
  expect(elsewhere?.back.marked || elsewhere?.forth.marked).toBe(false)
})

test('walked by hand, the band offers to resume the switches', () => {
  expect(bandModel(trail(['', 'waiting'], 0, { byHand: true }), null, 'pad', null)?.resume).toBe('(5) ')
  expect(bandModel(trail(['', 'waiting'], 0, { byHand: true }), null, 'ctrl-arrow', null)?.resume).toBe('')
  expect(bandModel(trail(['', 'waiting']), null, 'pad', null)?.resume).toBeNull()
})
