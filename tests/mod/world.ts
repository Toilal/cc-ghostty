import type { On, SessionSendResult } from 'claude-code'
import { mock } from 'claude-code/testing'
import type { MockClock } from 'claude-code/testing'

export type TabSession = {
  session_id: string
  cwd: string
  name: string | null
  account: string | null
  ghostty_surface_id: string | null
}

export const API = '/work/api'
export const WEB = '/work/web'

export const tab = (name: string, surface: string | null = '0x1'): TabSession => ({
  session_id: `${name}-id`,
  cwd: API,
  name,
  account: null,
  ghostty_surface_id: surface,
})

type Answer = string | undefined

/** The machine beneath the mod: what it asks of cc-ghostty, the user's answers, the
 * sessions it sends to. */
export type Setup = {
  /** The Claude sessions open on the other repository. */
  sessions?: TabSession[]
  /** Repositories in a temporary directory. */
  temporary?: boolean
  /** cc-ghostty commands exiting 1. */
  failing?: string[]
  /** The answers to the questions, in turn; undefined dismisses one. */
  answers?: Answer[]
  /** How a send to a session ends, delivered unless said otherwise; `reject` leaves
   * it unanswered, which rejects the mod's call. */
  send?: (to: string) => SessionSendResult | 'reject'
  env?: Record<string, string>
}

export type World = {
  /** The cc-ghostty commands run, without `python3 <root>/bin/cc-ghostty`. */
  ran: string[][]
  /** The questions asked, with their options. */
  asked: { question: string; options: string[] }[]
  sent: { to: string; text: string }[]
  /** The tool calls the mod let through. */
  passed: string[]
  clock: MockClock
}

/** `/work/<name>`: the repository holding a path under /work. */
const rootOf = (path: string) => (path.startsWith('/work/') ? path.split('/').slice(0, 3).join('/') : null)

/** A session in /work/web, its tool calls answered once the mod lets them through. */
export function world(on: On, setup: Setup = {}): World {
  const ran: string[][] = []
  const asked: World['asked'] = []
  const sent: World['sent'] = []
  const passed: string[] = []
  const answers = [...(setup.answers ?? [])]
  const clock = mock.clock(on, { now: 1_000_000 })
  mock.env(on, setup.env ?? {})
  on('session.cwd', () => ({ value: WEB }))
  on('session.root', () => ({ value: WEB }))
  on('session.id', () => ({ value: 'web-id' }))
  on('process.run', (_, e) => {
    const args = e.argv.slice(2)
    ran.push(args)
    const fails = setup.failing?.includes(args[0] ?? '') ?? false
    const root = args[0] === 'route' ? rootOf(args[1] ?? '') : null
    const route = {
      root,
      sessions: root === API ? (setup.sessions ?? []) : [],
      temporary: setup.temporary ?? false,
    }
    return {
      value: {
        exitCode: fails ? 1 : 0,
        stdout: args[0] === 'route' ? JSON.stringify(route) : '',
        stderr: fails ? `cc-ghostty: ${args[0]} failed` : '',
        isStdoutTruncated: false,
        isStderrTruncated: false,
      },
    }
  })
  on('tool.call', { tool: 'AskUserQuestion' }, (_, e) => {
    const { question, options = [] } = (e as unknown as { questions: { question: string; options?: { label: string }[] }[] })
      .questions[0] ?? { question: '' }
    asked.push({ question, options: options.map(o => o.label) })
    const answer = answers.shift()
    return answer === undefined ? { deny: 'dismissed' } : { result: { answers: { [question]: answer } } }
  })
  on('session.send', (_, e, next) => {
    sent.push({ to: e.to, text: e.text })
    const result = setup.send?.(e.to) ?? { isDelivered: true }
    return result === 'reject' ? next(e) : result
  })
  on('tool.call', (_, e) => {
    passed.push(e.tool)
    return { result: `${e.tool} ran` }
  })
  return { ran, asked, sent, passed, clock }
}

/** The cc-ghostty commands run but the routes asked. */
export const opened = (w: World) => w.ran.filter(args => args[0] !== 'route')
