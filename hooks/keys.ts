/* The keys that walk the band, as the `keyboard` option picks them, and how the band
 * names them. */

import type { Keyboard } from './options'

/** At the prompt they walk the round: ← → ↑ ↓ Home End with one modifier, a draft
 * in the box or not (they no longer move its cursor), or the numeric keypad's keys,
 * in the empty box only (with a draft, they type). Ctrl+Alt with the arrows never
 * comes: Ghostty moves between panes with it, GNOME between workspaces. */
export type WalkStep = 'back' | 'forward' | 'first' | 'last' | 'question' | 'working' | 'resume'

/** The numeric keypad's: 4 and 6 its arrows, 7 its Home, 9 its PgUp for the end,
 * 0 the oldest question, 1 the next session at work, 5 the switches again. */
export const WALK_DIGITS: Record<string, WalkStep> = {
  '4': 'back',
  '5': 'resume',
  '6': 'forward',
  '7': 'first',
  '9': 'last',
  '0': 'question',
  '1': 'working',
}

const WALK_ARROWS: Record<string, WalkStep> = { left: 'back', right: 'forward', up: 'question', down: 'working', home: 'first', end: 'last' }

/** With Ctrl walking, Alt ← → reach the ends, Home and End being far on a laptop. */
const WALK_ALT_ENDS: Record<string, WalkStep> = { left: 'first', right: 'last' }

export const WALK_KEY_GRACE_MS = 1500

type Modifier = 'ctrl' | 'shift' | 'meta'

const MODIFIER_NAMES: Record<Modifier, string> = { ctrl: 'Ctrl', shift: 'Shift', meta: 'Alt' }

const MODIFIER_OF: Record<string, Modifier> = { ctrl: 'ctrl', shift: 'shift', alt: 'meta' }

/** The `keyboard` option's modifier, if any, and whether its keys are the keypad's. */
export function layout(keyboard: Keyboard): { modifier?: Modifier; pad: boolean } {
  const [held, keys] = keyboard.includes('-') ? keyboard.split('-') : [undefined, keyboard]
  return { modifier: held === undefined ? undefined : MODIFIER_OF[held], pad: keys === 'pad' }
}

export function walkStep(keyboard: Keyboard, e: { key: string; ctrl?: true; shift?: true; meta?: true }): WalkStep | undefined {
  const held = (['ctrl', 'shift', 'meta'] as const).filter(m => e[m])
  const { modifier, pad } = layout(keyboard)
  const keys = pad ? WALK_DIGITS : WALK_ARROWS
  if (held.length === 0) return modifier === undefined ? keys[e.key] : undefined
  if (held.length > 1 || modifier === undefined) return undefined
  if (held[0] === modifier) return keys[e.key]
  return keyboard === 'ctrl-arrow' && held[0] === 'meta' ? WALK_ALT_ENDS[e.key] : undefined
}

/** A key as the band names it, for the `keyboard` option: `Ctrl ←`, `Ctrl 4`, `4`. */
export function keyName(keyboard: Keyboard, digit: string, arrow: string): string {
  const { modifier, pad } = layout(keyboard)
  const key = pad ? digit : arrow
  return modifier === undefined ? key : `${MODIFIER_NAMES[modifier]} ${key}`
}

export const pressZero = (keyboard: Keyboard) => `(${keyName(keyboard, '0', '↑')})`

export const backKeys = (keyboard: Keyboard) => `(${keyName(keyboard, '4', '←')})`

export const nextKeys = (keyboard: Keyboard) => `(${keyName(keyboard, '6', '→')})`

/** The keypad's 5 resumes the switches; with the arrows, only the band's button. */
export const resumeKeys = (keyboard: Keyboard) => (layout(keyboard).pad ? `(${keyName(keyboard, '5', '')}) ` : '')
