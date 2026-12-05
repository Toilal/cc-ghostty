import { atom, read, update } from 'claude-code'
import type { Register, RenderElement } from 'claude-code'
import { withDescriptions } from './ask'
import { atWork, dotTexts, hintParts, neighbour, offer, position, QUESTION_COLOR, reason, SPINNER } from './band-model'
import type { Announced, Walked } from './band-model'
import { insideGhostty } from './cli'
import {
  asksHandOver,
  handedOverDenial,
  noteTaskSender,
  registerHandOverTool,
  registerReportTool,
  rememberHandedOverBy,
  REPORT_TOOL,
  serveHandOver,
  serveReportBack,
  TOOL,
} from './hand-over'
import type { GuardedCall, HandOverInput, ReportInput } from './hand-over'
import { backKeys, layout, nextKeys, resumeKeys, WALK_DIGITS, walkStep } from './keys'
import { nameAfterRepository } from './naming'
import { BANDS, DEFAULT_AUTO_SWITCH_DELAY, HAND_OVER_MODES, KEYBOARDS, ORDERS, RUN_TARGETS, SETTINGS } from './options'
import type { Options } from './options'
import { bashInTerminal, commandVerdict, registerRunTool, RUN_TOOL, serveRunInTerminal } from './run'
import type { RunInput } from './run'
import { newSession } from './session'
import { attentionOf, signal } from './signal'
import { bandTakes, cancelAnnounced, noteKeystroke, pick, resumeAutoSwitch, startWatching, walkTrail } from './watcher'

// Named here as in watcher.ts: the engine's scan wants the state a file reads named
// in that file.
const ANNOUNCED = atom({ plugin: 'ghostty', key: 'announced' } as const, null as Announced | null)
const TRAIL = atom({ plugin: 'ghostty', key: 'trail' } as const, null as Walked | null)

/** The orange of the plugin's icon, the band's tag and its marked button. */
const ACCENT = '#DB7758'
const TAG = '[ghostty]'
const TAG_WIDTH = `${TAG} `.length
const NOTE_GAP = 2

const entries = (value: unknown): string[] =>
  (Array.isArray(value) ? value : [value]).filter((v): v is string => typeof v === 'string' && v.trim() !== '')

/** The options as the plugin's configuration gives them, a value out of place taken
 * for its default. */
function optionsOf(options: unknown): Options {
  const settings = (options ?? {}) as Record<string, unknown>
  const delay = Number(settings.auto_switch_delay)
  const band = BANDS.find(b => b === settings.band) ?? 'hint'
  return {
    runTarget: RUN_TARGETS.find(t => t === settings.run_commands) ?? 'ask',
    runRules: { also: entries(settings.run_commands_also), never: entries(settings.run_commands_never) },
    handOver: HAND_OVER_MODES.find(m => m === settings.hand_over) ?? 'ask',
    autoName: settings.auto_name !== false,
    notify: SETTINGS.find(n => n === settings.notify) ?? 'all',
    autoSwitch: SETTINGS.find(n => n === settings.auto_switch) ?? 'off',
    autoSwitchDelay: Number.isFinite(delay) && delay >= 1 ? delay : DEFAULT_AUTO_SWITCH_DELAY,
    order: ORDERS.find(o => o === settings.order) ?? 'tabs',
    bandAlways: band !== 'switches',
    bandInHint: band === 'hint',
    keyboard: KEYBOARDS.find(k => k === settings.keyboard) ?? 'ctrl-arrow',
  }
}

export const register: Register = (on, options) => {
  const o = optionsOf(options)
  const s = newSession()

  on('session.state', ($, e, next) => {
    const now = attentionOf(e, s.lastAttention)
    if (now !== undefined && now !== s.lastAttention) {
      s.lastAttention = now
      signal($, s, o, now)
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('session.start', async ($, e, next) => {
    if (e.isInteractive && o.autoName) nameAfterRepository($, s)
    if (await asksHandOver($, o).catch(() => true)) await registerHandOverTool($)
    await registerReportTool($)
    const handedBy = await $.env.get('CC_GHOSTTY_HANDED_OVER_BY').catch(() => undefined)
    if (handedBy) await rememberHandedOverBy($, handedBy).catch(() => undefined)
    const inGhostty = await insideGhostty($).catch(() => false)
    if (o.runTarget !== 'here' && inGhostty) await registerRunTool($)
    if (e.isInteractive && inGhostty && (o.autoSwitch !== 'off' || o.bandAlways)) await startWatching($, s, o)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // Claude Code's survey answers digits too: the band yields to it.
    if (e.props.hasSurvey || (o.bandInHint && e.surface === 'terminal')) return next(e)
    const announced = await read($, ANNOUNCED)
    const trail = await read($, TRAIL)
    if (announced === null && (trail === null || trail.names.length <= 1)) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    // One row after a blank one: the mark and the row on the left, the longest of the
    // notes that fits on the right.
    const band = (rowWidth: number, notes: string[], ...row: unknown[]) => {
      const room = e.props.bodyColumns - rowWidth - TAG_WIDTH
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
    // The button an announced switch goes to takes the mark's color.
    const pressable = (key: string, label: string, onPress: () => Promise<void>, marked = false) =>
      h(
        Button,
        { key, label, onPress, ...(terminal ? { plain: true as const } : {}) },
        h(Text, marked ? { color: ACCENT } : { dimColor: true }, label),
      )
    const greyed = (label: string) => h(Text, { color: 'subtle' }, label)
    const t = trail ?? { sessions: [''], names: [''], states: [''], index: 0, movedAt: 0, byHand: false }
    const backIndex = neighbour(t, -1)
    const forthIndex = neighbour(t, 1)
    const previous = backIndex === undefined ? undefined : t.names[backIndex]
    const following = forthIndex === undefined ? undefined : t.names[forthIndex]
    const alone = t.names.length <= 1
    const where = alone ? '' : `${position(t).map(d => d.text).join('')} `
    const back = `${backKeys(o.keyboard)} ◀ ${previous ?? 'Back'}`
    const here = t.names[t.index] ? ` ${t.names[t.index]} ` : ' '
    const forth = `${following ?? 'Next'} ▶ ${nextKeys(o.keyboard)}`
    // An announced switch counts down right of the button it goes to: Next mostly,
    // Back for a return; one to elsewhere names its target.
    const toForth = announced !== null && following !== undefined && announced.toName === following
    const toBack = announced !== null && !toForth && previous !== undefined && announced.toName === previous
    const target = announced !== null && !toBack && !toForth ? ` → ${announced.toName}` : ''
    const counting = announced === null ? '' : `${target} ${SPINNER[announced.frame]} ${announced.seconds}s`
    const countdown = announced === null ? [] : [h(Text, { color: ACCENT }, counting)]
    // Paused by walking, with a session waiting: where the countdown would run, a
    // button to switch again.
    const resume = t.byHand && following !== undefined ? `${resumeKeys(o.keyboard)}↻ Auto` : ''
    const resuming = resume ? [h(Text, {}, ' '), pressable('resume', resume, () => resumeAutoSwitch($), true)] : []
    const offered = offer(t, o.keyboard)
    const answer = offered?.[0] ?? ''
    const press = offered?.[1] ?? ''
    const working = atWork(t, o.keyboard, s.picked)
    const answering = answer
      ? [
          h(Text, { dimColor: true }, working ? ' · ' : '  '),
          h(
            Button,
            { key: 'question', label: answer, onPress: async () => pick($, s, o, 'question'), ...(terminal ? { plain: true as const } : {}) },
            h(Text, { color: QUESTION_COLOR }, answer),
          ),
          h(Text, { dimColor: true }, ` ${press}`),
        ]
      : []
    const followingWork = working
      ? [
          h(Text, {}, '  '),
          h(
            Button,
            { key: 'working', label: working[0], onPress: async () => pick($, s, o, 'working'), ...(terminal ? { plain: true as const } : {}) },
            h(Text, { color: 'error' }, working[0]),
          ),
          h(Text, { dimColor: true }, ` ${working[1]}`),
        ]
      : []
    const notes =
      resume
        ? ['switches paused while you walk · ↻ Auto resumes them', 'switches paused']
        : announced === null
          ? layout(o.keyboard).modifier === undefined
            ? ['in an empty prompt · auto_switch in /plugin, ghostty options', 'in an empty prompt']
            : ['auto_switch in /plugin, ghostty options']
          : [`${reason(announced)} · any key stays`, 'any key stays']
    return band(
      where.length + back.length + forth.length + here.length + counting.length + (resume ? resume.length + 1 : 0) + (answer ? answer.length + press.length + 3 : 0) + (working ? working[0].length + working[1].length + 3 : 0),
      notes,
      ...(alone ? [h(Text, {}, where)] : [...dotTexts(t).map(([props, text]) => h(Text, props, text)), h(Text, {}, ' ')]),
      previous === undefined ? greyed(back) : pressable('back', back, () => walkTrail($, s, o, 'back'), toBack),
      ...(toBack ? countdown : []),
      h(Text, {}, here),
      following === undefined ? greyed(forth) : pressable('forward', forth, () => walkTrail($, s, o, 'forward'), toForth),
      ...(toBack ? [] : countdown),
      ...resuming,
      ...followingWork,
      ...answering,
    )
  }).catch(($, e, next) => next(e))

  // The mode labels sit at the right end of the prompt's footer: the round goes there,
  // before them, taking no row of its own.
  on('ui.render', { component: 'SessionMode' }, async ($, e, next) => {
    if (!o.bandInHint || e.surface !== 'terminal') return next(e)
    const trail = await read($, TRAIL)
    const parts = hintParts(trail, await read($, ANNOUNCED), o.keyboard)
    if (parts === null) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const drawn = parts.map(p =>
      h(Text, p.color ? { color: p.color } : p.look === 'greyed' ? { color: 'subtle' } : p.look === 'marked' ? { color: ACCENT } : p.look === 'here' ? {} : { dimColor: true }, p.text),
    )
    const modes = e.props.modes.length > 0 ? [h(Text, { dimColor: true }, ' · '), await next(e)] : []
    // The dots on the row below the buttons, at its right end: the names around them
    // change from one session to the next, the dots stay put. The question 0 goes to
    // comes before them.
    const offered = trail ? offer(trail, o.keyboard) : null
    const working = trail ? atWork(trail, o.keyboard, s.picked) : null
    const dots =
      trail !== null && trail.names.length > 1
        ? [
            h(
              Box,
              { flexDirection: 'row' },
              ...(working ? [h(Text, { color: 'error' }, working[0]), h(Text, { dimColor: true }, ` ${working[1]}${offered ? ' · ' : '  '}`)] : []),
              ...(offered
                ? [h(Text, { color: QUESTION_COLOR }, offered[0]), h(Text, { dimColor: true }, ` ${offered[1]}  `)]
                : []),
              ...dotTexts(trail).map(([props, text]) => h(Text, props, text)),
            ),
          ]
        : []
    return h(
      Box,
      { flexDirection: 'column', alignItems: 'flex-end' },
      h(Box, { flexDirection: 'row' }, h(Box, { flexDirection: 'row' }, ...drawn), ...modes),
      ...dots,
    ) as RenderElement
  }).catch(($, e, next) => next(e))

  on('ui.key', ($, e, next) => {
    const trail = s.shownTrail
    const step = walkStep(o.keyboard, e)
    if (step && e.component === 'Prompt') {
      if (bandTakes(s, trail, o.keyboard)) {
        void noteKeystroke($, s, o).catch(() => undefined)
        if (step === 'resume') {
          if (trail?.byHand) void resumeAutoSwitch($).catch(() => undefined)
          return {}
        }
        pick($, s, o, step === 'back' ? -1 : step === 'forward' ? 1 : step)
        return {}
      }
    }
    const passed = next(e)
    void noteKeystroke($, s, o).catch(() => undefined)
    if (trail && !o.bandAlways) {
      s.dismissedTrail = trail.movedAt
      s.shownTrail = null
      void update($, TRAIL, () => null).catch(() => undefined)
    }
    return passed
  }).catch(($, e, next) => next(e))

  on('prompt.edit', async ($, e, next) => {
    // A walking digit that slipped past `ui.key` still never lands in the empty box.
    if (e.key && !e.key.ctrl && !e.key.meta && o.keyboard === 'pad' && WALK_DIGITS[e.key.key] && !e.text && bandTakes(s, s.shownTrail, o.keyboard)) {
      return { text: e.text, cursor: e.cursor }
    }
    if ((await read($, ANNOUNCED)) !== null) void cancelAnnounced($, 'prompt edited').catch(() => undefined)
    const edited = await next(e)
    s.draftEmpty = !edited.text
    return edited
  }).catch(($, e, next) => next(e))

  // The automatic `/rename` is no business of the conversation: its answer is not
  // drawn (its echo line is the engine's, which no hook reaches; a `/rename` the
  // person types keeps its answer).
  on('ui.render', { component: 'CommandOutput' }, ($, e, next) => {
    if (e.props.command !== 'rename' || !s.autoRenames.has(e.props.args)) return next(e)
    const { Box } = $.ui.resolve(e)
    return h(Box, {}) as RenderElement
  })

  on('prompt.submit', ($, e, next) => {
    if (!e.command && !e.isMeta) s.lastPrompt = e.text
    s.draftEmpty = true
    return next(e)
   }).catch(($, e, next) => next(e))

  // A task handed over by an open tab arrives as a message: the session it names is
  // remembered, for report_back to deliver to.
  on('session.receive', async ($, e, next) => {
    await noteTaskSender($, e)
    return next(e)
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: 'AskUserQuestion' }, ($, e, next) => next(withDescriptions(s, e))).catch(
    ($, e, next) => next(e),
  )

  on('tool.call', { tool: TOOL }, async ($, e) => ({
    result: await serveHandOver($, s, e as unknown as HandOverInput),
  })).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'cc-ghostty: the hand-over failed; ask the user how to proceed.' },
  )

  on('tool.call', { tool: REPORT_TOOL }, async ($, e) => ({
    result: await serveReportBack($, s, e as unknown as ReportInput),
  })).catch(($, e, next) =>
    next.called ? next(e) : { result: 'cc-ghostty: the report could not be sent; tell the user.' },
  )

  on('tool.check', { tool: RUN_TOOL }, async ($, e, next) => {
    const own = await next(e)
    if (own.decision === 'deny' || (own.rule && own.decision === 'ask')) return own
    const command = (e.input as { command?: unknown } | undefined)?.command
    if (typeof command !== 'string') return { decision: 'deny' as const, reason: 'cc-ghostty: no command given.' }
    return commandVerdict($, command)
  }).catch(() => ({
    decision: 'ask' as const,
    reason: 'cc-ghostty could not ask Claude Code about this command: run it in a Ghostty pane or tab?',
  }))

  // Served once allowed: the command meets Claude Code's permissions first.
  on('tool.run', { tool: RUN_TOOL }, async ($, e) => ({
    result: await serveRunInTerminal($, s, o, e as unknown as RunInput),
  })).catch(($, e, next) =>
    next.called
      ? next(e)
      : {
          deny:
            `cc-ghostty: could not open a pane or tab (${next.error.message ?? next.error.kind}); ` +
            'ask the user how to proceed.',
        },
  )

  // Once Bash's own permission check let the command run: a pane runs it as allowed.
  on('tool.run', { tool: 'Bash' }, async ($, e, next) => {
    if (e.agentId !== undefined) return next(e)
    const deny = await bashInTerminal($, s, o, (e as unknown as { command?: unknown }).command)
    return deny === undefined ? next(e) : { deny }
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: ['Edit', 'Write', 'NotebookEdit', 'Bash'] }, async ($, e, next) => {
    const deny = await handedOverDenial($, s, o, e as unknown as GuardedCall)
    return deny === undefined ? next(e) : { deny }
  }).catch(($, e, next) => next(e))
}
