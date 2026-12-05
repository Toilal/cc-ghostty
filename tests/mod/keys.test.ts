import { expect, test } from 'claude-code/testing'
import { keyName, layout, walkStep } from '../../hooks/keys'

test('layout: the modifier the keyboard option holds, and whether its keys are the keypad’s', () => {
  expect(layout('ctrl-arrow')).toEqual({ modifier: 'ctrl', pad: false })
  expect(layout('alt-pad')).toEqual({ modifier: 'meta', pad: true })
  expect(layout('pad')).toEqual({ modifier: undefined, pad: true })
})

test('the arrows walk with their modifier only', () => {
  expect(walkStep('ctrl-arrow', { key: 'left', ctrl: true })).toBe('back')
  expect(walkStep('ctrl-arrow', { key: 'down', ctrl: true })).toBe('working')
  expect(walkStep('ctrl-arrow', { key: 'left' })).toBeUndefined()
  expect(walkStep('ctrl-arrow', { key: 'left', ctrl: true, shift: true })).toBeUndefined()
  expect(walkStep('shift-arrow', { key: 'home', shift: true })).toBe('first')
  expect(walkStep('shift-arrow', { key: 'left', ctrl: true })).toBeUndefined()
})

test('with ctrl-arrow, Alt ← → reach the ends', () => {
  expect(walkStep('ctrl-arrow', { key: 'left', meta: true })).toBe('first')
  expect(walkStep('ctrl-arrow', { key: 'right', meta: true })).toBe('last')
  expect(walkStep('shift-arrow', { key: 'right', meta: true })).toBeUndefined()
})

test('the keypad’s digits walk alone or with their modifier', () => {
  expect(walkStep('pad', { key: '4' })).toBe('back')
  expect(walkStep('pad', { key: '5' })).toBe('resume')
  expect(walkStep('pad', { key: '4', ctrl: true })).toBeUndefined()
  expect(walkStep('ctrl-pad', { key: '0', ctrl: true })).toBe('question')
  expect(walkStep('ctrl-pad', { key: 'left', ctrl: true })).toBeUndefined()
})

test('keyName names a key as the band shows it', () => {
  expect(keyName('ctrl-arrow', '4', '←')).toBe('Ctrl ←')
  expect(keyName('alt-pad', '4', '←')).toBe('Alt 4')
  expect(keyName('pad', '4', '←')).toBe('4')
})
