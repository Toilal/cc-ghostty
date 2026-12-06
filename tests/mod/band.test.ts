import type { RenderElement } from 'claude-code'
import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

/** What `$.state.get` answers for a value never written. */
const UNWRITTEN = { value: undefined, version: 0 }

const BAND = {
  plugin: 'ghostty',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 20,
    bodyColumns: 100,
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

/** The dots of a band or footer, as drawn: one Text each, their colors. */
async function dots(ui: { findAll: (q: { type: 'Text'; text: RegExp }) => Promise<{ text?: string; props: { color?: string } }[]> }) {
  const found = await ui.findAll({ type: 'Text', text: /^[○●◌⭘]$/ })
  return { text: found.map(d => d.text).join(''), colors: found.map(d => d.props.color) }
}

const ANNOUNCED = { toName: 'web', kind: 'waiting', seconds: 4, frame: 0 }

test('the countdown runs right of the button it switches to, on every surface', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['', 'web'], index: 0, movedAt: 0 }
  on('state.get', (_, e) => ({
    value: e.key === 'announced' ? { value: ANNOUNCED, version: 1 } : e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN,
  }))

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, bodyColumns: 160 }, surface })

    expect((await ui.find({ type: 'Text', text: /\[ghostty\]/ }))?.text).toBe('[ghostty] ')
    expect(await ui.find({ type: 'Button', key: 'forward' })).toBeTruthy()
    expect((await ui.find({ type: 'Text', text: /4s/ }))?.text).toBe(' ⠋ 4s')
    expect((await ui.find({ type: 'Text', text: /web ▶ \(Ctrl →\)/ }))?.props.color).toBe('#DB7758')
    expect((await ui.find({ type: 'Text', text: /any key stays/ }))?.text).toBe(
      'web waits for your answer · any key stays',
    )
    await ui.unmount()
  }
})

test('a return counts down right of Back', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], index: 1, movedAt: 1 }
  const announced = { toName: 'api', kind: 'return', seconds: 2, frame: 3 }
  on('state.get', (_, e) => ({
    value: e.key === 'announced' ? { value: announced, version: 1 } : e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN,
  }))

  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, bodyColumns: 160 }, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /2s/ }))?.text).toBe(' ⠸ 2s')
  expect((await ui.find({ type: 'Text', text: /back to/ }))?.text).toContain('nothing done here: back to api')
  await ui.unmount()
})

test('the band walks the round back and forth', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 1, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })

    expect((await dots(ui)).text).toBe('○●○')
    expect(await ui.find({ type: 'Button', key: 'back' })).toBeTruthy()
    expect(await ui.find({ type: 'Button', key: 'forward' })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /empty prompt/ })).toBeFalsy()
    expect((await ui.find({ type: 'Text', text: /auto_switch in/ }))?.text).toBe('auto_switch in /plugin, ghostty options')
    await ui.unmount()
  }
})

test('the band goes round: Back from the first session takes to the last', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 0, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect((await ui.find({ type: 'Button', key: 'back' }))?.props.label).toBe('(Ctrl ←) ◀ docs')
  await ui.unmount()
})

test('no band while this session is the only one', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api'], index: 0, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Text', text: /Back|Next|api/ })).toBeFalsy()
  await ui.unmount()
})

test('no band while nothing is announced', { options: { band: 'above' } }, async ($, on) => {
  on('state.get', () => ({ value: UNWRITTEN }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return h(Text, {}, 'engine') as RenderElement
  })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()
})

test('the band yields to a survey, which answers digits too', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], index: 0, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return h(Text, {}, 'survey') as RenderElement
  })

  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, hasSurvey: true }, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /survey/ }))?.text).toBe('survey')
  expect(await ui.find({ type: 'Button', key: 'forward' })).toBeFalsy()
  await ui.unmount()
})

test('the band keeps its buttons and shortens its note to fit one row', { options: { band: 'above', keyboard: 'pad' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 1, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))
  const mount = (bodyColumns: number) =>
    $.ui.mount({ ...BAND, props: { ...BAND.props, bodyColumns }, surface: 'terminal' })

  let ui = await mount(160)
  expect((await ui.find({ type: 'Text', text: /empty prompt/ }))?.text).toContain('auto_switch in /plugin')
  await ui.unmount()

  ui = await mount(85)
  expect((await ui.find({ type: 'Text', text: /empty prompt/ }))?.text).toBe('in an empty prompt')
  await ui.unmount()

  ui = await mount(40)
  expect(await ui.find({ type: 'Text', text: /empty prompt/ })).toBeFalsy()
  expect(await ui.find({ type: 'Button', key: 'forward' })).toBeTruthy()
  await ui.unmount()
})

test('a long round counts instead of drawing dots', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: Array.from({ length: 25 }, (_, i) => `s${i}`), index: 2, movedAt: 1 }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /3\/25/ }))?.text).toBe('3/25')
  await ui.unmount()
})

test('walked by hand, the band offers to switch again while a session waits', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], index: 0, movedAt: 1, byHand: true }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, bodyColumns: 160 }, surface: 'terminal' })

  expect(await ui.find({ type: 'Button', key: 'resume' })).toBeTruthy()
  expect((await ui.find({ type: 'Text', text: /paused/ }))?.text).toBe('switches paused for 10 min after a walk · ↻ Auto resumes them')
  await ui.unmount()
})

const MODES = { plugin: 'ghostty', component: 'SessionMode', props: { modes: [] } } as const

test('band hint: the round goes at the right end of the prompt footer, the band away', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 1, movedAt: 1, byHand: false }
  const announced = { toName: 'docs', kind: 'waiting', seconds: 3, frame: 0 }
  on('state.get', (_, e) => ({
    value: e.key === 'trail' ? { value: trail, version: 1 } : e.key === 'announced' ? { value: announced, version: 1 } : UNWRITTEN,
  }))
  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect((await dots(footer)).text).toBe('○●○')
  expect((await footer.find({ type: 'Text', text: /◀/ }))?.text).toBe('(Ctrl ←) ◀ api')
  expect((await footer.find({ type: 'Text', text: /^  web  $/ }))?.text).toBe('  web  ')
  expect((await footer.find({ type: 'Text', text: /◀/ }))?.props.dimColor).toBe(true)
  const target = await footer.find({ type: 'Text', text: /▶/ })
  expect(target?.text).toBe('docs ▶ (Ctrl →) ⠋ 3s')
  expect(target?.props.color).toBe('#DB7758')
  expect(await footer.find({ type: 'Text', text: /↻/ })).toBeFalsy()
  await footer.unmount()

  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await band.find({ type: 'Button', key: 'forward' })).toBeFalsy()
  await band.unmount()
})

test('band hint: nothing in the footer while this session is the only one', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api'], index: 0, movedAt: 0, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })

  expect(await footer.find({ type: 'Text', text: /◀|▶/ })).toBeFalsy()
  await footer.unmount()
})

test('each dot takes its state\'s color, a session at work one to go to too', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], states: ['waiting', 'working', 'done'], index: 2, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })

  expect(await dots(footer)).toEqual({ text: '⭘⭘●', colors: ['#FF8C00', 'error', 'success'] })
  expect((await footer.find({ type: 'Text', text: /◀/ }))?.text).toBe('(Ctrl ←) ◀ web')
  await footer.unmount()
})

test('a question elsewhere shows 0 to reach it in the footer', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], states: ['waiting', 'done'], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  const hint = await footer.find({ type: 'Text', text: /^\? / })
  expect(hint?.text).toBe('? api')
  expect(hint?.props.color).toBe('#FF8C00')
  const press = await footer.find({ type: 'Text', text: /^ \(Ctrl/ })
  expect(press?.text).toBe(' (Ctrl ↑)  ')
  expect(press?.props.dimColor).toBe(true)
  await footer.unmount()
})

test('a question elsewhere gets a 0 button on the band', { options: { band: 'above' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], states: ['waiting', 'done'], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await band.find({ type: 'Button', key: 'question' }))?.props.label).toBe('? api')
  await band.unmount()
})

test('0 offers the oldest question first', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], states: ['waiting', 'done', 'waiting'], since: [5, 0, 2], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect((await footer.find({ type: 'Text', text: /^\? / }))?.text).toBe('? docs, api')
  await footer.unmount()
})

test('several questions are named, the oldest first, three at most', { options: { band: 'hint' } }, async ($, on) => {
  const names = ['me', 'a', 'b', 'c', 'd', 'e']
  const trail = { names, states: ['done', ...names.slice(1).map(() => 'waiting')], since: [0, 5, 1, 4, 2, 3], index: 0, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect((await footer.find({ type: 'Text', text: /^\? / }))?.text).toBe('? b, d, e +2')
  await footer.unmount()
})

test('no 0 while the question is the session shown', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], states: ['waiting', 'done'], index: 0, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect(await footer.find({ type: 'Text', text: /^ \(Ctrl/ })).toBeFalsy()
  await footer.unmount()
})

test('without a band, 4 and 6 type as ever', { options: { band: 'above' } }, async ($, on) => {
  on('prompt.edit', (_, e) => ({
    text: e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end),
    cursor: e.start + e.inputText.length,
  }))

  // The engine's $ raises `prompt.edit`, though its type leaves it out.
  const prompt = $.prompt as unknown as { edit: (e: object) => Promise<{ text: string }> }
  const edited = await prompt.edit({ text: '', cursor: 0, start: 0, end: 0, inputText: '6', key: { key: '6' } })

  expect(edited.text).toBe('6')
})

const ASKED = { names: ['api', 'web', 'docs'], states: ['waiting', 'done', 'done'], since: [1, 0, 0], index: 1, movedAt: 1, byHand: false }

async function footerKeys($: Engine) {
  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  const found = [
    (await footer.find({ type: 'Text', text: /◀/ }))?.text,
    (await footer.find({ type: 'Text', text: /▶/ }))?.text,
    (await footer.find({ type: 'Text', text: /^ \(/ }))?.text,
  ]
  await footer.unmount()
  return found
}

test('keyboard pad names the keypad keys only', { options: { band: 'hint', keyboard: 'pad' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: ASKED, version: 1 } : UNWRITTEN }))

  expect(await footerKeys($)).toEqual(['(4) ◀ api', 'docs ▶ (6)', ' (0)  '])
})

test('keyboard ctrl-arrow names the arrows only', { options: { band: 'hint', keyboard: 'ctrl-arrow' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: ASKED, version: 1 } : UNWRITTEN }))

  expect(await footerKeys($)).toEqual(['(Ctrl ←) ◀ api', 'docs ▶ (Ctrl →)', ' (Ctrl ↑)  '])
})

test('keyboard alt-arrow names Alt', { options: { band: 'hint', keyboard: 'alt-arrow' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: ASKED, version: 1 } : UNWRITTEN }))

  expect(await footerKeys($)).toEqual(['(Alt ←) ◀ api', 'docs ▶ (Alt →)', ' (Alt ↑)  '])
})

test('keyboard shift-arrow names Shift', { options: { band: 'hint', keyboard: 'shift-arrow' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: ASKED, version: 1 } : UNWRITTEN }))

  expect(await footerKeys($)).toEqual(['(Shift ←) ◀ api', 'docs ▶ (Shift →)', ' (Shift ↑)  '])
})

test('keyboard ctrl-pad names Ctrl with the keypad keys', { options: { band: 'hint', keyboard: 'ctrl-pad' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: ASKED, version: 1 } : UNWRITTEN }))

  expect(await footerKeys($)).toEqual(['(Ctrl 4) ◀ api', 'docs ▶ (Ctrl 6)', ' (Ctrl 0)  '])
})

const BUSY = { names: ['api', 'web', 'docs', 'ops'], states: ['working', 'done', 'working', 'working'], index: 2, movedAt: 1, byHand: false }

test('the sessions at work are counted, with the key that cycles through them', { options: { band: 'hint' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: BUSY, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  const count = await footer.find({ type: 'Text', text: /working$/ })
  expect(count?.text).toBe('3 sessions working')
  expect(count?.props.color).toBe('error')
  expect((await footer.find({ type: 'Text', text: /↓/ }))?.text).toBe(' (Ctrl ↓)  ')
  await footer.unmount()
})

test('with the keypad, 1 cycles through the sessions at work', { options: { band: 'above', keyboard: 'pad' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: BUSY, version: 1 } : UNWRITTEN }))

  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await band.find({ type: 'Button', key: 'working' }))?.props.label).toBe('3 sessions working')
  expect((await band.find({ type: 'Text', text: /^ \(1\)$/ }))?.text).toBe(' (1)')
  await band.unmount()
})

test('the sessions at work come before the questions, a dot between', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], states: ['working', 'done', 'waiting'], since: [0, 0, 1], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  const texts = (await footer.findAll({ type: 'Text' })).map(n => n.text)
  const at = texts.indexOf('2 sessions working')
  expect(texts.slice(at, at + 3)).toEqual(['2 sessions working', ' (Ctrl ↓) · ', '? docs'])
  await footer.unmount()
})

test('one session at work elsewhere is offered too', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], states: ['working', 'done'], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect((await footer.find({ type: 'Text', text: /working$/ }))?.text).toBe('1 session working')
  await footer.unmount()
})

test('no count when only the session shown is at work', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web'], states: ['working', 'done'], index: 0, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect(await footer.find({ type: 'Text', text: /working$/ })).toBeFalsy()
  await footer.unmount()
})

test('by default, the round goes in the prompt footer, with no band of its own', async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 1, movedAt: 1, byHand: false }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  const footer = await $.ui.mount({ ...MODES, surface: 'terminal' })
  expect((await footer.find({ type: 'Text', text: /◀/ }))?.text).toBe('(Ctrl ←) ◀ api')
  await footer.unmount()
  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await band.find({ type: 'Button', key: 'forward' })).toBeFalsy()
  await band.unmount()
})

const LONG = ['a', 'b', 'c'].map(letter => letter.repeat(40))

const NAMED_LONG = { names: LONG, states: ['waiting', 'done', 'waiting'], since: [1, 0, 2], index: 1, movedAt: 1, byHand: false }

/** The two rows of the band in the footer of a terminal `columns` wide: the
 * sessions around this one, then the dots. */
async function footerRows($: Engine, columns: number, modes: string[] = []) {
  const footer = await $.ui.mount({ ...MODES, props: { modes }, surface: 'terminal', viewport: { columns, rows: 24 } })
  const [, , band, below] = (await footer.findAll({ type: 'Box' })).map(box => box.text)
  await footer.unmount()
  return { band: band ?? '', below: below ?? '' }
}

/** The columns the band leaves to Claude Code's own hint. */
const HINT = 20

test('band hint: three 40-character names at 80 columns fit the width left to the band', { options: { band: 'hint' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: NAMED_LONG, version: 1 } : UNWRITTEN }))

  const rows = await footerRows($, 80)

  expect(rows.band).toBe(`(Ctrl ←) ◀  ${'b'.repeat(35)}…  ▶ (Ctrl →)`)
  expect(rows.band.length).toBe(80 - HINT)
  expect(rows.below).toBe('2 sessions working (Ctrl ↓) · ? aaaaa…, ccccc… (Ctrl ↑)  ⭘●⭘')
  expect(rows.below.length).toBe(80 - HINT)
})

test('band hint: at 200 columns the names show in full', { options: { band: 'hint' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: NAMED_LONG, version: 1 } : UNWRITTEN }))

  const rows = await footerRows($, 200)

  expect(rows.band).toBe(`(Ctrl ←) ◀ ${LONG[0]}  ${LONG[1]}  ${LONG[2]} ▶ (Ctrl →)`)
  expect(rows.below).toBe(`2 sessions working (Ctrl ↓) · ? ${LONG[0]}, ${LONG[2]} (Ctrl ↑)  ⭘●⭘`)
})

test('band hint: the session shown keeps its name while its neighbours’ are cut', { options: { band: 'hint' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: NAMED_LONG, version: 1 } : UNWRITTEN }))

  const rows = await footerRows($, 120)

  expect(rows.band).toBe(`(Ctrl ←) ◀ ${'a'.repeat(16)}…  ${LONG[1]}  ${'c'.repeat(16)}… ▶ (Ctrl →)`)
  expect(rows.band.length).toBe(120 - HINT)
})

test('band hint: Claude Code’s mode labels take their columns of the row', { options: { band: 'hint' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: NAMED_LONG, version: 1 } : UNWRITTEN }))

  const rows = await footerRows($, 120, ['focus', 'memory paused'])

  expect(rows.band.length).toBeLessThanOrEqual(120 - HINT - ' · focus & memory paused'.length)
  expect(rows.band).toContain(LONG[1])
})

test('band hint: in a narrow footer the pause is said in fewer words before a name is cut', { options: { band: 'hint' } }, async ($, on) => {
  const trail = { names: ['api', 'web', 'docs'], index: 1, movedAt: 1, byHand: true }
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: trail, version: 1 } : UNWRITTEN }))

  expect((await footerRows($, 80)).band).toBe('(Ctrl ←) ◀ api  web  docs ▶ (Ctrl →)  switches paused')
  expect((await footerRows($, 70)).band).toBe('(Ctrl ←) ◀ api  web  docs ▶ (Ctrl →)  paused')
})

test('the band above the prompt cuts the names that its row cannot hold', { options: { band: 'above' } }, async ($, on) => {
  on('state.get', (_, e) => ({ value: e.key === 'trail' ? { value: NAMED_LONG, version: 1 } : UNWRITTEN }))
  const labels = async (bodyColumns: number) => {
    const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, bodyColumns }, surface: 'terminal' })
    const found = await Promise.all(['back', 'forward', 'question'].map(async key => (await ui.find({ type: 'Button', key }))?.props.label))
    await ui.unmount()
    return found
  }

  expect(await labels(300)).toEqual([`(Ctrl ←) ◀ ${LONG[0]}`, `${LONG[2]} ▶ (Ctrl →)`, `? ${LONG[0]}, ${LONG[2]}`])
  expect(await labels(120)).toEqual(['(Ctrl ←) ◀', '▶ (Ctrl →)', '? 2'])
})
