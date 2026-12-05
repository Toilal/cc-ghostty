/* What the band of the sessions shows, worked out from the watcher's list and the
 * switch it announced: the dots, the sessions around this one, the questions waiting,
 * the sessions at work. */

import { backKeys, keyName, layout, nextKeys, pressZero, resumeKeys } from './keys'
import type { Keyboard } from './options'

/** A switch the watcher announced away from this session, as the band shows it:
 * where to, why, the whole seconds left and the spinner's frame. */
export type Announced = { toName: string; kind: string; seconds: number; frame: number }

/** The band's list, as this session shows it: every session in Ghostty, its state
 * (`waiting`, `done`, `working`, or empty when unknown), this session's place, when
 * the user last walked it, and whether walking it paused the switches. */
export type Walked = { sessions: string[]; names: string[]; states: string[]; since?: number[]; index: number; movedAt: number; byHand: boolean }

/** Where Back (-1) or Next (1) goes: the session before or after in the list. */
export function neighbour(t: Walked, step: -1 | 1): number | undefined {
  const n = t.names.length
  return n > 1 ? (t.index + step + n) % n : undefined
}

export const SPINNER = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'

/** The band's place shown: the session picked, else this one. */
export function pickedIndex(t: Walked, picked: string | null): number {
  const i = picked === null ? -1 : t.sessions.indexOf(picked)
  return i >= 0 ? i : t.index
}

/** Past this many sessions, the round's dots give way to a count. */
const MAX_DOTS = 20

export const QUESTION_COLOR = '#FF8C00'

/** What the band offers in orange, the questions waiting, and its grey key hint. */
export function offer(t: Walked, keyboard: Keyboard): [string, string] | null {
  const label = questionsLabel(t)
  return label ? [label, pressZero(keyboard)] : null
}

/** A state's color in the dots: a question orange, a finished turn green, a session
 * at work red (busy). */
const STATE_COLORS: Record<string, string> = { waiting: QUESTION_COLOR, done: 'success', working: 'error' }

/** Where the user stands in the list: a dot per session in its state's color, the
 * full one theirs, a dotted one for a finished turn (nothing going on there), a heavy
 * one for a question or a session at work; a count past MAX_DOTS. */
export function position(t: Walked): { text: string; color?: string }[] {
  if (t.names.length > MAX_DOTS) return [{ text: `${t.index + 1}/${t.names.length}` }]
  return t.names.map((_, i) => {
    const state = t.states?.[i] ?? ''
    return { text: i === t.index ? '●' : state === 'done' ? '◌' : state === 'working' || state === 'waiting' ? '⭘' : '○', color: STATE_COLORS[state] }
  })
}

/** The dots as Text props and text, uncolored ones dim. */
export function dotTexts(t: Walked): [{ color?: string; dimColor?: true }, string][] {
  return position(t).map(d => [d.color ? { color: d.color } : { dimColor: true }, d.text])
}

/** The sessions asking a question, other than the one shown, the oldest question
 * first: 0 goes to the first. */
export function askingIndexes(t: Walked): number[] {
  const asking = (t.states ?? []).flatMap((s, j) => (s === 'waiting' && j !== t.index ? [j] : []))
  return asking.sort((a, b) => (t.since?.[a] ?? 0) - (t.since?.[b] ?? 0))
}

export function askingIndex(t: Walked): number {
  return askingIndexes(t)[0] ?? -1
}

/** A session busy with its task: at work, or asking a question about it. */
const busy = (state: string | undefined) => state === 'working' || state === 'waiting'

/** The next busy session after the one picked, round the list; -1 for none. */
export function nextWorking(t: Walked, picked: string | null): number {
  const n = t.names.length
  const from = pickedIndex(t, picked)
  for (let k = 1; k < n; k++) {
    const i = (from + k) % n
    if (busy(t.states?.[i])) return i
  }
  return -1
}

/** `3 sessions working` and the key that goes through them: every busy session, the
 * one shown too; a single one only when at work elsewhere (a question has its own
 * key); null when there is nowhere to go. */
export function atWork(t: Walked, keyboard: Keyboard, picked: string | null): [string, string] | null {
  const states = t.states ?? []
  const n = states.filter(busy).length
  const from = pickedIndex(t, picked)
  const elsewhere = states.some((s, i) => s === 'working' && i !== from)
  if (nextWorking(t, picked) < 0 || (n < 2 && !elsewhere)) return null
  return [`${n} ${n === 1 ? 'session' : 'sessions'} working`, `(${keyName(keyboard, '1', '↓')})`]
}

const MAX_QUESTIONS_NAMED = 3

/** `? api, web, docs +2`: the questions waiting, the oldest first; '' for none. */
export function questionsLabel(t: Walked): string {
  const names = askingIndexes(t).map(i => t.names[i])
  if (names.length === 0) return ''
  const more = names.length - MAX_QUESTIONS_NAMED
  return `? ${names.slice(0, MAX_QUESTIONS_NAMED).join(', ')}${more > 0 ? ` +${more}` : ''}`
}

/** `plain` dim as the footer, `greyed` fainter still, `marked` the band's color,
 * `here` the session shown, a dot in its state's `color`. */
export type HintPart = { text: string; look: 'plain' | 'greyed' | 'marked' | 'here'; color?: string }

/** The band's buttons as styled text, for the right end of the line under the
 * prompt (its dots go on the row below): no buttons there, the keys walk it. None
 * while this session is the only one, with nowhere to go. */
export function hintParts(trail: Walked | null, announced: Announced | null, keyboard: Keyboard): HintPart[] | null {
  if (announced === null && (trail === null || trail.names.length <= 1)) return null
  const t = trail ?? { sessions: [''], names: [''], states: [''], index: 0, movedAt: 0, byHand: false }
  const back = neighbour(t, -1)
  const forth = neighbour(t, 1)
  const previous = back === undefined ? undefined : t.names[back]
  const following = forth === undefined ? undefined : t.names[forth]
  const counting = announced === null ? '' : ` ${SPINNER[announced.frame]} ${announced.seconds}s`
  const toForth = announced !== null && following !== undefined && announced.toName === following
  const toBack = announced !== null && !toForth && previous !== undefined && announced.toName === previous
  const step = (name: string | undefined, label: string, spare: string, marked: boolean): HintPart =>
    name === undefined
      ? { text: spare, look: 'greyed' }
      : { text: `${label}${marked ? counting : ''}`, look: marked ? 'marked' : 'plain' }
  return [
    step(previous, `${backKeys(keyboard)} ◀ ${previous}`, `${backKeys(keyboard)} ◀ Back`, toBack),
    { text: t.names[t.index] ? `  ${t.names[t.index]}  ` : '  ', look: 'here' },
    step(following, `${following} ▶ ${nextKeys(keyboard)}`, `Next ▶ ${nextKeys(keyboard)}`, toForth),
    ...(announced !== null && !toBack && !toForth
      ? [{ text: `  → ${announced.toName}${counting}`, look: 'marked' as const }]
      : []),
    ...(t.byHand && following !== undefined && layout(keyboard).pad ? [{ text: `  ${resumeKeys(keyboard)}Auto`, look: 'marked' as const }] : []),
  ]
}

/** Why the band counts down to a switch, for its note. */
export function reason(a: Announced): string {
  switch (a.kind) {
    case 'waiting':
      return `${a.toName} waits for your answer`
    case 'home':
      return `back to ${a.toName}, where the round started`
    case 'return':
      return `nothing done here: back to ${a.toName}`
    default:
      return `${a.toName} finished its turn`
  }
}
