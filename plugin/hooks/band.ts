/* The band of the sessions drawn from its model: on a line of its own above the
 * prompt, with buttons, or at the right end of the hint line under it. */

import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'
import { fitNames, fitQuestions, QUESTION_COLOR } from './band-model'
import type { BandModel, BandStep, Dot } from './band-model'
import type { WalkStep } from './keys'
import type { Options } from './options'
import type { Session } from './session'
import { walk } from './watcher'

/** The orange of the plugin's icon, the band's tag and its marked button. */
const ACCENT = '#DB7758'
const TAG = '[ghostty]'
const TAG_WIDTH = `${TAG} `.length
const NOTE_GAP = 2

/** A dot's Text props: in its state's color, dim without one. */
const dotProps = (d: Dot) => (d.color ? { color: d.color } : { dimColor: true as const })

/** The texts of the band above the prompt, and the columns they take together. */
function aboveRow(m: BandModel) {
  const where = m.alone ? '' : `${m.dots.map(d => d.text).join('')} `
  const here = m.here ? ` ${m.here} ` : ' '
  const counting = m.countdown === null ? '' : `${m.countdown.target === null ? '' : ` → ${m.countdown.target}`} ${m.countdown.text}`
  // Paused by walking, with a session to go to: where the countdown would run, a
  // button to switch again.
  const resume = m.resume === null ? '' : `${m.resume}↻ Auto`
  const answer = m.questions?.[0] ?? ''
  const press = m.questions?.[1] ?? ''
  const working = m.working
  const width =
    where.length +
    m.back.label.length +
    m.forth.label.length +
    here.length +
    counting.length +
    (resume ? resume.length + 1 : 0) +
    (answer ? answer.length + press.length + 3 : 0) +
    (working ? working[0].length + working[1].length + 3 : 0)
  return { where, here, counting, resume, answer, press, working, width }
}

/** The band above the prompt: one row after a blank one, the tag, the dots and the
 * buttons on the left, the longest of the notes that fits on the right. In a row
 * too narrow for them, the names of the questions give way first, then the
 * neighbours'. */
export function drawAbove(
  $: EngineInterface,
  s: Session,
  o: Options,
  e: RenderInput<'AbovePrompt'>,
  model: BandModel,
): RenderElement {
  const { Box, Button, Text } = $.ui.resolve(e)
  const columns = e.props.bodyColumns - TAG_WIDTH
  const rowWidth = (m: BandModel) => aboveRow(m).width
  const m = fitNames(fitQuestions(model, columns, rowWidth), columns, rowWidth)
  const { where, here, counting, resume, answer, press, working, width } = aboveRow(m)
  const band = (notes: string[], ...row: unknown[]) => {
    const room = columns - width
    const note = notes.find(n => n.length + NOTE_GAP <= room)
    return h(
      Box,
      { width: '100%', justifyContent: 'space-between', marginTop: 1 },
      h(Box, {}, h(Text, { color: ACCENT }, `${TAG} `), ...row),
      ...(note === undefined ? [] : [h(Text, { dimColor: true }, note)]),
    ) as RenderElement
  }
  // The terminal draws `[ label ]` around a Button: a plain one, bracketed by hand,
  // is narrower. A desktop keeps its native buttons.
  const terminal = e.surface === 'terminal'
  // A press walks as its key does. The button an announced switch goes to takes
  // the mark's color.
  const pressable = (key: WalkStep, label: string, props: { color: string } | { dimColor: true }) =>
    h(
      Button,
      { key, label, onPress: async () => walk($, s, o, key, true), ...(terminal ? { plain: true as const } : {}) },
      h(Text, props, label),
    )
  const greyed = (label: string) => h(Text, { color: 'subtle' }, label)
  const step = (side: BandStep, key: 'back' | 'forward') =>
    side.name === undefined ? greyed(side.label) : pressable(key, side.label, side.marked ? { color: ACCENT } : { dimColor: true })
  const countdown = m.countdown === null ? [] : [h(Text, { color: ACCENT }, counting)]
  const resuming = resume ? [h(Text, {}, ' '), pressable('resume', resume, { color: ACCENT })] : []
  const answering = answer
    ? [
        h(Text, { dimColor: true }, working ? ' · ' : '  '),
        pressable('question', answer, { color: QUESTION_COLOR }),
        h(Text, { dimColor: true }, ` ${press}`),
      ]
    : []
  const followingWork = working
    ? [h(Text, {}, '  '), pressable('working', working[0], { color: 'error' }), h(Text, { dimColor: true }, ` ${working[1]}`)]
    : []
  const notes =
    resume
      ? ['switches paused for 10 min after a walk · ↻ Auto resumes them', 'switches paused']
      : m.why === null
        ? m.typed
          ? ['in an empty prompt · auto_switch in /plugin, ghostty options', 'in an empty prompt']
          : ['auto_switch in /plugin, ghostty options']
        : [`${m.why} · any key stays`, 'any key stays']
  return band(
    notes,
    ...(m.alone ? [h(Text, {}, where)] : [...m.dots.map(d => h(Text, dotProps(d), d.text)), h(Text, {}, ' ')]),
    step(m.back, 'back'),
    ...(m.back.marked ? countdown : []),
    h(Text, {}, here),
    step(m.forth, 'forward'),
    ...(m.back.marked ? [] : countdown),
    ...resuming,
    ...followingWork,
    ...answering,
  )
}

/** `plain` dim as the footer, `greyed` fainter still, `marked` the band's color,
 * `here` the session shown. */
type HintPart = { text: string; look: 'plain' | 'greyed' | 'marked' | 'here' }

const HINT_LOOKS = { plain: { dimColor: true }, greyed: { color: 'subtle' }, marked: { color: ACCENT }, here: {} } as const

/** The band's buttons as styled text, for the hint line: no buttons there, the keys
 * walk it. Walked by hand, it says the switches are paused, with the key that
 * resumes them when the layout has one; `short`: in fewer words. */
function hintParts(m: BandModel, short: boolean): HintPart[] {
  const counting = m.countdown === null ? '' : ` ${m.countdown.text}`
  const step = (side: BandStep): HintPart =>
    side.name === undefined
      ? { text: side.label, look: 'greyed' }
      : { text: `${side.label}${side.marked ? counting : ''}`, look: side.marked ? 'marked' : 'plain' }
  const resume = m.resume ? `${m.resume}↻ Auto` : ''
  const paused = short ? resume || 'paused' : `switches paused${resume && ` · ${resume}`}`
  return [
    step(m.back),
    { text: m.here ? `  ${m.here}  ` : '  ', look: 'here' },
    step(m.forth),
    ...(m.countdown !== null && m.countdown.target !== null
      ? [{ text: `  → ${m.countdown.target}${counting}`, look: 'marked' as const }]
      : []),
    ...(m.resume !== null ? [{ text: `  ${paused}`, look: 'marked' as const }] : []),
  ]
}

const width = (parts: { text: string }[]) => parts.reduce((columns, p) => columns + p.text.length, 0)

/** The columns Claude Code's own hint is left at the start of the footer's line. */
const FOOTER_HINT_COLUMNS = 20
const MODES_GAP = ' · '

/** The session at work and the questions waiting, before the dots. */
function belowParts(m: BandModel): { text: string; props: { color: string } | { dimColor: true } }[] {
  const { working, questions } = m
  return [
    ...(working
      ? [
          { text: working[0], props: { color: 'error' } },
          { text: ` ${working[1]}${questions ? ' · ' : '  '}`, props: { dimColor: true as const } },
        ]
      : []),
    ...(questions
      ? [
          { text: questions[0], props: { color: QUESTION_COLOR } },
          { text: ` ${questions[1]}  `, props: { dimColor: true as const } },
        ]
      : []),
    ...m.dots.map(d => ({ text: d.text, props: dotProps(d) })),
  ]
}

/** The band at the right end of the hint line, before Claude Code's mode labels
 * (`modes`, when it shows some), its dots on the row below: the names around the
 * buttons change from one session to the next, the dots stay put. The sessions at
 * work and the questions waiting come before the dots. Both rows fit the width the
 * surface measured, less the room of Claude Code's own hint: the pause said in
 * fewer words, then the names cut. */
export function drawHint(
  $: EngineInterface,
  e: RenderInput<'SessionMode'>,
  model: BandModel,
  modes: RenderElement | null,
): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const labels = modes === null ? [] : [h(Text, { dimColor: true }, MODES_GAP), modes]
  const labelled = modes === null ? 0 : MODES_GAP.length + e.props.modes.join(' & ').length
  const columns = e.viewport === undefined ? Infinity : e.viewport.columns - FOOTER_HINT_COLUMNS
  const short = width(hintParts(model, false)) + labelled > columns
  const m = fitNames(model, columns, c => width(hintParts(c, short)) + labelled)
  const drawn = hintParts(m, short).map(p => h(Text, HINT_LOOKS[p.look], p.text))
  const below = belowParts(fitQuestions(m, columns, c => width(belowParts(c))))
  const dots = m.alone ? [] : [h(Box, { flexDirection: 'row' }, ...below.map(p => h(Text, p.props, p.text)))]
  return h(
    Box,
    { flexDirection: 'column', alignItems: 'flex-end' },
    h(Box, { flexDirection: 'row' }, h(Box, { flexDirection: 'row' }, ...drawn), ...labels),
    ...dots,
  ) as RenderElement
}
