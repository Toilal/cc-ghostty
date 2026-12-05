import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderElement, SessionState, Timer } from 'claude-code'
import { bashTargets } from './bash-targets'

type TabSession = {
  session_id: string
  cwd: string
  name: string | null
  account: string | null
  ghostty_surface_id: string | null
}

/** `temporary`: the repository lies in a temporary directory (a scratchpad). */
type Route = { root: string | null; sessions: TabSession[]; temporary: boolean }

const TOOL_NAME = 'hand_over'
const TOOL = 'mcp__ghostty__hand_over'
const REPORT_TOOL_NAME = 'report_back'
const REPORT_TOOL = 'mcp__ghostty__report_back'
const REPORT_STATUSES = ['progress', 'needs-decision', 'done'] as const
const REPORT_HEADINGS: Record<(typeof REPORT_STATUSES)[number], string> = {
  progress: 'Progress on the task handed over',
  'needs-decision': 'A decision is needed on the task handed over',
  done: 'Done: the task handed over',
}
const EXISTING_TAB = 'Send to an open tab'
const NEW_TAB = 'Open a new tab'
const STAY = 'Keep working here'

const RUN_TOOL_NAME = 'run_in_terminal'
const RUN_TOOL = 'mcp__ghostty__run_in_terminal'
const PANE_RIGHT = 'Pane on the right'
const PANE_BELOW = 'Pane below'
const RUN_NEW_TAB = 'New tab'
const RUN_HERE = 'Run it here'

/* What Claude needs to know to use the tools lives in their descriptions, which every
 * session reads: an organization's plugin may keep a person's plugins out of the
 * system prompt (`prompt.compose`). */
const HAND_OVER_DESCRIPTION = [
  'Hand a task about another git repository than the one this session works in over to a Claude session in a Ghostty tab, after asking the user: the Claude tab already open on that repository, a new tab, or keep working here.',
  'When the user asks you to change code or run a task in another repository, call this tool first instead of doing it from this session, and follow its answer. Reading another repository for reference does not need it.',
  'When the user said where the work should go ("in a new tab", "in the api tab"), pass `where`, even if they chose to keep working here before: what they ask now wins. The user still confirms, with that choice first.',
  'The session that takes the task reports back here with messages: at each important step (tell the user in a line), when it needs a decision (bring it to the user), and when it is done (tell the user, then go on with what depended on it).',
].join(' ')

const RUN_DESCRIPTION = [
  'Run, in a Ghostty pane or tab, a command that keeps running (a dev server, a watcher, `tail -f`, logs), that the user will want to watch (a long build, a deploy), or that needs a human (a login, a password, a prompt, an interactive tool).',
  'Call it instead of Bash for such commands. Without `where`, it asks the user whether to run it in a pane on the right, a pane below, a new tab, or here; follow its answer.',
  'Claude Code asks the user before it starts when it would ask before running the same command with Bash, and refuses it when it would refuse it with Bash.',
  "A command run in a pane or tab is the user's: you cannot read its output, so do not wait for it; ask the user when you need its result.",
].join(' ')

/** Commands that keep running, are watched or need a human: offered a pane or a tab
 * when Claude runs them with Bash. */
const WATCHED_COMMAND = new RegExp(
  '(?:^|&&|;|\\|\\||\\|)\\s*(?:\\w+=\\S*\\s+)*(?:' +
    [
      '(?:npm|pnpm|yarn|bun)\\s+(?:run\\s+)?(?:dev|start|serve|watch)\\b',
      '(?:npx\\s+)?(?:vite(?!\\s+build)|nodemon|next\\s+dev|ng\\s+serve)\\b',
      'docker[ -]compose\\s+(?:up(?![^;&|]*\\s(?:-d|--detach)\\b)|logs\\s+(?:-f|--follow))',
      'tail\\s+-[fF]',
      'watch\\s',
      'ssh\\s',
      '(?:gh\\s+auth|npm|docker|gcloud\\s+auth|az|aws\\s+sso)\\s+login\\b',
      '(?:uvicorn|flask\\s+run|rails\\s+s(?:erver)?\\b|python3?\\s+-m\\s+http\\.server)',
    ].join('|') +
    ')',
)

const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? path

/** `path` from `base`, without `.` and `..`: `../api` from a repository is no path
 * inside it. */
function joinPath(base: string, path: string): string {
  const parts: string[] = []
  for (const part of (path.startsWith('/') ? path : `${base}/${path}`).split('/')) {
    if (part === '..') parts.pop()
    else if (part && part !== '.') parts.push(part)
  }
  return `/${parts.join('/')}`
}

/** The paths a tool call writes: none for a command that only reads. */
function toolTargets(e: { tool: string } & Record<string, unknown>): string[] {
  if (e.tool === 'Bash') return typeof e.command === 'string' ? bashTargets(e.command) : []
  for (const key of ['file_path', 'notebook_path']) {
    const path = e[key]
    if (typeof path === 'string') return [path]
  }
  return []
}

function tabLabels(sessions: readonly TabSession[]): string[] {
  const seen = new Map<string, number>()
  return sessions.map(s => {
    const base = `${s.name ?? basename(s.cwd)} (${basename(s.cwd)})`
    const count = (seen.get(base) ?? 0) + 1
    seen.set(base, count)
    return count === 1 ? base : `${base} #${count}`
  })
}

let lastPrompt: string | undefined
/** The command without what its quotes hold: a pattern searched for (`grep 'npm run
 * dev'`) is not a command run. */
const unquoted = (command: string) => command.replace(/'[^']*'|"(?:\\.|[^"\\])*"/g, "''")

/** Commands the user chose to run here: not offered a pane again. */
const runHere = new Set<string>()
let sessionRoot: Promise<string | null> | undefined

const KEPT_HERE = { plugin: 'ghostty', key: 'keptHere' } as const
/** How long "Keep working here" holds for a repository this session leaves alone. */
const KEEP_HERE_MS = 60 * 60 * 1000

/** Whether the user chose to work on `root` from this session and touched it within
 * KEEP_HERE_MS; touching it renews the choice. */
async function keepsHere($: EngineInterface, root: string): Promise<boolean> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  const now = await $.clock.now()
  const touched = value[root]
  if (touched === undefined || now - touched > KEEP_HERE_MS) return false
  await keepHere($, root, now)
  return true
}

async function keepHere($: EngineInterface, root: string, now?: number): Promise<void> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  const at = now ?? (await $.clock.now())
  await $.state.set(KEPT_HERE, { ...value, [root]: at }, { lasts: 'transcript' })
}

async function forgetKeptHere($: EngineInterface, root: string): Promise<void> {
  const { value = {} } = await $.state.get(KEPT_HERE)
  if (!(root in value)) return
  const { [root]: _forgotten, ...others } = value
  await $.state.set(KEPT_HERE, others, { lasts: 'transcript' })
}

const HANDED_OVER_BY = { plugin: 'ghostty', key: 'handedOverBy' } as const
/** Deliveries that may carry a task from another session, its model's or a plugin's
 * send: not a relay's event, whose text a third party may have written. */
const PEER_ORIGINS: ReadonlySet<string> = new Set(['peer', 'peer-send-message'])

/** How a task names the session it came from, for its reports: written at the end
 * of the task, read back from the message carrying it. */
const reportBackTo = (id: string) => `with the ${REPORT_TOOL} tool, session_id "${id}"`
const REPORT_BACK_TO = new RegExp(reportBackTo('([^"]+)'), 'g')

async function rememberHandedOverBy($: EngineInterface, id: string): Promise<void> {
  const { value = {} } = await $.state.get(HANDED_OVER_BY)
  await $.state.set(HANDED_OVER_BY, { ...value, [id]: await $.clock.now() }, { lasts: 'transcript' })
}

/** Whether `id` handed this session a task: in a message it got, or through the tab
 * cc-ghostty opened for it (`CC_GHOSTTY_HANDED_OVER_BY`). */
async function handedOverBy($: EngineInterface, id: string): Promise<boolean> {
  const { value = {} } = await $.state.get(HANDED_OVER_BY)
  return id in value || (await $.env.get('CC_GHOSTTY_HANDED_OVER_BY')) === id
}

/** Questions on their way, by repository: tool calls made together ask once. */
const asking = new Map<string, Promise<HandedOver>>()

/** Asks where work on `root` goes, unless the user chose this session for it
 * lately; resolves where it went, if anywhere. `target` gives the route the
 * question offers, its sessions as they are when it is asked. */
function handOverOnce(
  $: EngineInterface,
  root: string,
  prompt: string,
  target: () => Promise<Route & { root: string }>,
): Promise<HandedOver> {
  const pending = asking.get(root)
  if (pending) return pending
  const answer = (async (): Promise<HandedOver> => {
    if (await keepsHere($, root).catch(() => false)) return { unreachable: [] }
    const handed = await handOver($, await target(), prompt)
    if (!handed.went) await keepHere($, root).catch(() => undefined)
    return handed
  })().finally(() => asking.delete(root))
  asking.set(root, answer)
  return answer
}

/** How long a cc-ghostty command may take: a hook waits on it, and the tool call
 * the guard holds with it. Those that drive Ghostty get above the CLI's own worst
 * case (a split waits up to 10 s for its pane and reads the accessibility tree, 15 s
 * at most, twice; `osascript` gets 30 s on macOS); those that read files and
 * processes, far less. */
const DRIVING_GHOSTTY_MS = 60_000
const READING_MS = 10_000
const DRIVING_COMMANDS = new Set(['open-tab', 'split', 'focus'])
const DRIVING_WAITING_MOVES = new Set(['to', 'back', 'forward'])

function cliTimeout(args: readonly string[]): number {
  const [command = '', sub = ''] = args
  const driving = DRIVING_COMMANDS.has(command) || (command === 'waiting' && DRIVING_WAITING_MOVES.has(sub))
  return driving ? DRIVING_GHOSTTY_MS : READING_MS
}

async function cli($: EngineInterface, args: string[]): Promise<string> {
  const ran = await $.process.run(['python3', `${$.plugin.root}/bin/cc-ghostty`, ...args], {
    timeoutMs: cliTimeout(args),
  })
  if (ran.exitCode !== 0) throw new Error(ran.stderr.trim() || `cc-ghostty ${args[0]} failed`)
  return ran.stdout
}

type Attention = 'working' | 'waiting' | 'done'

/** Whether a `notify` or `auto_switch` setting covers a session in `state`. */
const covers = (setting: Setting, state: Attention) =>
  state === 'waiting' ? setting !== 'off' : state === 'done' && setting === 'all'

/** The state to record next, once the `signal` process running ends. */
let unsignalled: Attention | undefined
let signalling = false

/** Records whether the session works or waits for its user (`cc-ghostty ps`,
 * `next`, the band's queue), ringing its tab when it starts waiting as `notify`
 * says. Never awaited: the conversation goes on whatever becomes of it. One
 * `signal` process at a time, each writing the session's record: run together, the
 * last to write would win, not the latest state. A state replaced before its turn
 * is never sent. */
function signal($: EngineInterface, state: Attention): void {
  unsignalled = state
  if (signalling) return
  signalling = true
  void drainSignals($)
}

async function drainSignals($: EngineInterface): Promise<void> {
  try {
    while (unsignalled !== undefined) {
      const state = unsignalled
      unsignalled = undefined
      await sendSignal($, state).catch(() => undefined)
    }
  } finally {
    signalling = false
  }
}

async function sendSignal($: EngineInterface, state: Attention): Promise<void> {
  const id = await $.session.id()
  const bell = covers(notify, state) ? ['--bell'] : []
  const focus = ['--auto-switch', autoSwitch, '--delay', String(autoSwitchDelay), '--order', order]
  await cli($, ['signal', state, '--session', id, ...bell, ...focus])
}

/** What Claude Code's state means for the user: `idle` is a finished turn only
 * after work or a question, not a session that just started. */
function attentionOf(state: SessionState, last: Attention | undefined): Attention | undefined {
  if (state.status === 'busy') return 'working'
  if (state.status === 'waiting') return 'waiting'
  return last === undefined ? undefined : 'done'
}

/** A switch the watcher announced away from this session, as the band shows it:
 * where to, why, the whole seconds left and the spinner's frame. */
type Announced = { toName: string; kind: string; seconds: number; frame: number }

/** The orange of the plugin's icon, the band's tag and its marked button. */
const ACCENT = '#DB7758'
const TAG = '[ghostty]'
const TAG_WIDTH = `${TAG} `.length
const NOTE_GAP = 2
const SPINNER = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
const SPINNER_MS = 100
/** Turns the spinner while a switch is announced. */
let spinning: Timer | undefined
const ANNOUNCED_POLL_MS = 500
/** How often the watcher's files are looked at when nothing moves: with other
 * sessions on the band, and alone. */
const FOLLOW_MS = 1000
const FOLLOW_ALONE_MS = 3000
/** How often at most a keystroke is noted for the watcher. */
const KEYSTROKE_NOTE_MS = 500

let waitingDir: string | undefined
let keystrokeNotedAt = 0

/** Notes for the watcher that a key was pressed here (`<dir>/keyboard`): unlike the
 * mouse, a key always means the user is at work. */
async function noteKeystroke($: EngineInterface): Promise<void> {
  if (autoSwitch === 'off') return
  const now = await $.clock.now()
  if (!waitingDir || now - keystrokeNotedAt < KEYSTROKE_NOTE_MS) return
  keystrokeNotedAt = now
  await $.fs.write(`${waitingDir}/keyboard`, String(now / 1000))
}

const ANNOUNCED = atom({ plugin: 'ghostty', key: 'announced' } as const, null as Announced | null)

/** The band's list, as this session shows it: every session in Ghostty, its state
 * (`waiting`, `done`, `working`, or empty when unknown), this session's place, when
 * the user last walked it, and whether walking it paused the switches. */
type Walked = { sessions: string[]; names: string[]; states: string[]; since?: number[]; index: number; movedAt: number; byHand: boolean }

/** Where Back (-1) or Next (1) goes: the session before or after in the list. */
function neighbour(t: Walked, step: -1 | 1): number | undefined {
  const n = t.names.length
  return n > 1 ? (t.index + step + n) % n : undefined
}

const TRAIL = atom({ plugin: 'ghostty', key: 'trail' } as const, null as Walked | null)

type PendingFile = {
  from_session: string
  to_name: string
  kind: string
  announced_at: number
  deadline: number
}
type TrailFile = { sessions: string[]; names: string[]; index: number; moved_at: number }
type RosterFile = { session: string; name: string; state: string; since?: number; queued: boolean }[]

/** How long the trail's band stays in a session the round brought the user to. */
const TRAIL_BAND_MS = 30_000

/** The trail band this session showed when the user typed here: put away for good. */
let dismissedTrail: number | undefined
/** The trail band shown, as the `ui.key` hook reads it: a key cannot wait on state. */
let shownTrail: Walked | null = null
/** When the trail band went away by itself: a walking key typed as it did is dropped. */
let trailGoneAt = -Infinity
/** A key's hooks must answer within 50 ms, or the key goes on into the prompt box:
 * held down, a walking key repeats faster than awaiting anything allows. What the
 * decision needs is kept here instead: when the band was last followed, whether the
 * prompt box is empty (each edit, each poll), whether a walk is under way. */
let polledAt = 0
let draftEmpty = true
let walking = false

/** The session the walking keys picked, not gone to yet: held down, they move the
 * band's pick in place (the tab switch would stop the key's repeat), and the switch
 * happens once they rest for SETTLE_MS, longer than a key takes to start repeating. */
let picked: string | null = null
/** Whether the pick is the question 0 went to: answered, the watcher brings the
 * user back. */
let pickedToAnswer = false
let settling: Timer | undefined
const SETTLE_MS = 600

/** When this session's mod started, and whether it asked for its reload: a reload
 * asked for after (`cc-ghostty waiting reload`) reloads it. */
let startedAt = Infinity
let reloading = false

/** The band's place shown: the session picked, else this one. */
function pickedIndex(t: Walked): number {
  const i = picked === null ? -1 : t.sessions.indexOf(picked)
  return i >= 0 ? i : t.index
}

/** Moves the pick by `step`, round the list, to its first or last session, to the
 * oldest question, or on to the next session at work, round the list: what the user
 * follows once nothing waits for them. */
function pick($: EngineInterface, step: -1 | 1 | 'first' | 'last' | 'question' | 'working'): void {
  const t = shownTrail
  if (t === null) return
  const n = t.names.length
  const i =
    step === 'first' ? 0
    : step === 'last' ? n - 1
    : step === 'question' ? askingIndex(t)
    : step === 'working' ? nextWorking(t)
    : (pickedIndex(t) + step + n) % n
  if (i < 0 || i >= n || i === pickedIndex(t)) return
  picked = t.sessions[i] ?? null
  pickedToAnswer = step === 'question'
  void update($, TRAIL, () => ({ ...t, index: i })).catch(() => undefined)
  settling?.cancel()
  settling = $.clock.after(SETTLE_MS, () => void settle($).catch(() => undefined))
}

async function settle($: EngineInterface): Promise<void> {
  settling = undefined
  const target = picked
  const t = shownTrail
  const toAnswer = pickedToAnswer
  picked = null
  pickedToAnswer = false
  if (target === null || t === null || target === t.sessions[t.index] || walking) {
    if (t !== null) await update($, TRAIL, () => t)
    return
  }
  walking = true
  try {
    const pause = bandAlways && autoSwitch !== 'off'
    const answer = toAnswer ? ['--answer'] : []
    await cli($, ['waiting', 'to', target, '--from', await $.session.id(), ...(pause ? ['--pause'] : []), ...answer])
  } finally {
    walking = false
  }
}

/** At the prompt they walk the round: ← → ↑ ↓ Home End with one modifier, a draft
 * in the box or not (they no longer move its cursor), or the numeric keypad's keys,
 * in the empty box only (with a draft, they type). Ctrl+Alt with the arrows never
 * comes: Ghostty moves between panes with it, GNOME between workspaces. */
type WalkStep = 'back' | 'forward' | 'first' | 'last' | 'question' | 'working' | 'resume'
/** The numeric keypad's: 4 and 6 its arrows, 7 its Home, 9 its PgUp for the end,
 * 0 the oldest question, 1 the next session at work, 5 the switches again. */
const WALK_DIGITS: Record<string, WalkStep> = {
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
const WALK_KEY_GRACE_MS = 1500

/** Which keys walk the band (the `keyboard` option): the arrows or the keypad's
 * keys, with Ctrl, Shift or Alt, or the keypad's alone. */
const KEYBOARDS = ['ctrl-arrow', 'shift-arrow', 'alt-arrow', 'pad', 'ctrl-pad', 'shift-pad', 'alt-pad'] as const
let keyboard: (typeof KEYBOARDS)[number] = 'ctrl-arrow'
type Modifier = 'ctrl' | 'shift' | 'meta'
const MODIFIER_NAMES: Record<Modifier, string> = { ctrl: 'Ctrl', shift: 'Shift', meta: 'Alt' }

const MODIFIER_OF: Record<string, Modifier> = { ctrl: 'ctrl', shift: 'shift', alt: 'meta' }

/** The `keyboard` option's modifier, if any, and whether its keys are the keypad's. */
function layout(): { modifier?: Modifier; pad: boolean } {
  const [held, keys] = keyboard.includes('-') ? keyboard.split('-') : [undefined, keyboard]
  return { modifier: held === undefined ? undefined : MODIFIER_OF[held], pad: keys === 'pad' }
}
const padKeys = () => keyboard === 'pad'

function walkStep(e: { key: string; ctrl?: true; shift?: true; meta?: true }): WalkStep | undefined {
  const held = (['ctrl', 'shift', 'meta'] as const).filter(m => e[m])
  const { modifier, pad } = layout()
  const keys = pad ? WALK_DIGITS : WALK_ARROWS
  if (held.length === 0) return modifier === undefined ? keys[e.key] : undefined
  if (held.length > 1 || modifier === undefined) return undefined
  if (held[0] === modifier) return keys[e.key]
  return keyboard === 'ctrl-arrow' && held[0] === 'meta' ? WALK_ALT_ENDS[e.key] : undefined
}

/** A key as the band names it, for the `keyboard` option: `Ctrl ←`, `Ctrl 4`, `4`. */
function keyName(digit: string, arrow: string): string {
  const { modifier, pad } = layout()
  const key = pad ? digit : arrow
  return modifier === undefined ? key : `${MODIFIER_NAMES[modifier]} ${key}`
}

/** The watcher's files as last read, by name, with the size and time they had. */
const watched = new Map<string, { mtimeMs: number; size: number; value: unknown }>()

/** A file of the watcher's, read again only when it changed (`files`: the
 * directory's listing); null when absent. */
async function readWatched<T>(
  $: EngineInterface,
  dir: string,
  files: Map<string, { mtimeMs: number; size: number }>,
  name: string,
): Promise<T | null> {
  const entry = files.get(name)
  if (!entry) {
    watched.delete(name)
    return null
  }
  const known = watched.get(name)
  if (known && known.mtimeMs === entry.mtimeMs && known.size === entry.size) return known.value as T
  const value = JSON.parse(await $.fs.read(`${dir}/${name}`)) as T
  watched.set(name, { mtimeMs: entry.mtimeMs, size: entry.size, value })
  return value
}

/** Follows what the watcher writes in `dir`, for the band: the countdown of a switch
 * away from this session (`pending.json`), else the round's trail (`trail.json`)
 * followed by the rest of the queue (`queue.json`) when this session is on it,
 * shown in each of its sessions so that walking it finds the band already drawn. A draft in the prompt box calls a switch
 * off: the user was writing. One listing of `dir` a look, its files read again only
 * once changed; returns the sessions listed and when to look again. */
async function followWatcher(
  $: EngineInterface,
  dir: string,
  sessionId: string,
): Promise<{ listed: string[]; nextMs: number }> {
  const now = await $.clock.now()
  polledAt = now
  const files = new Map((await $.fs.list(dir)).map(f => [f.name, f]))
  let announced: Announced | null = null
  const pending = await readWatched<PendingFile>($, dir, files, 'pending.json')
  if (pending?.from_session === sessionId) {
    if ((await $.prompt.read()).text.trim()) {
      await cancelAnnounced($, 'a draft in the prompt box')
      return { listed: [], nextMs: ANNOUNCED_POLL_MS }
    }
    const left = Math.max(0, pending.deadline - now / 1000)
    const frame = (await read($, ANNOUNCED))?.frame ?? 0
    announced = { toName: pending.to_name, kind: pending.kind, seconds: Math.ceil(left), frame }
  }
  let trail: Walked | null = null
  const roster = (await readWatched<RosterFile>($, dir, files, 'sessions.json')) ?? []
  const file = await readWatched<TrailFile>($, dir, files, 'trail.json')
  const walkedHere =
    file !== null &&
    file.sessions.includes(sessionId) &&
    now - file.moved_at * 1000 < TRAIL_BAND_MS &&
    dismissedTrail !== file.moved_at
  // Walking by hand pauses the switches: the band then offers to resume them while a
  // session waits, which needs it on screen.
  const byHand = autoSwitch !== 'off' && files.has('by-hand')
  const resumable = byHand && roster.some(r => r.queued && r.session !== sessionId)
  if (bandAlways || walkedHere || announced || resumable) {
    const mine = roster.findIndex(r => r.session === sessionId)
    const listed = mine >= 0 ? roster : [{ session: sessionId, name: '', state: '', queued: false }, ...roster]
    trail = {
      sessions: listed.map(r => r.session),
      names: listed.map(r => r.name),
      states: listed.map(r => r.state),
      since: listed.map(r => r.since ?? 0),
      index: Math.max(mine, 0),
      movedAt: file?.moved_at ?? 0,
      byHand,
    }
  }
  if (JSON.stringify(await read($, ANNOUNCED)) !== JSON.stringify(announced)) {
    await update($, ANNOUNCED, () => announced)
  }
  if (announced && !spinning) {
    spinning = $.clock.every(SPINNER_MS, () => {
      void update($, ANNOUNCED, a => a && { ...a, frame: (a.frame + 1) % SPINNER.length }).catch(() => undefined)
    })
  } else if (!announced && spinning) {
    spinning.cancel()
    spinning = undefined
  }
  if (shownTrail !== null && trail === null) trailGoneAt = now
  shownTrail = trail
  const shown = trail && { ...trail, index: pickedIndex(trail) }
  if (JSON.stringify(await read($, TRAIL)) !== JSON.stringify(shown)) await update($, TRAIL, () => shown)
  const reload = await readWatched<number>($, dir, files, 'reload')
  if (reload !== null && reload * 1000 > startedAt && !reloading) {
    reloading = true
    await $.command.run({ command: 'reload-plugins' })
  }
  const listed = roster.map(r => r.session)
  const moving = pending !== null || walkedHere
  return { listed, nextMs: moving ? ANNOUNCED_POLL_MS : listed.length > 1 ? FOLLOW_MS : FOLLOW_ALONE_MS }
}

const TAB_SESSION_REFRESH_MS = 10_000

/** Past this many sessions, the round's dots give way to a count. */
const MAX_DOTS = 20

const QUESTION_COLOR = '#FF8C00'
const pressZero = () => `(${keyName('0', '↑')})`
const backKeys = () => `(${keyName('4', '←')})`
const nextKeys = () => `(${keyName('6', '→')})`
/** The keypad's 5 resumes the switches; with the arrows, only the band's button. */
const resumeKeys = () => (layout().pad ? `(${keyName('5', '')}) ` : '')

/** What the band offers in orange, the questions waiting, and its grey key hint. */
function offer(t: Walked): [string, string] | null {
  const label = questionsLabel(t)
  return label ? [label, pressZero()] : null
}

/** A state's color in the dots: a question orange, a finished turn green, a session
 * at work red (busy). */
const STATE_COLORS: Record<string, string> = { waiting: QUESTION_COLOR, done: 'success', working: 'error' }

/** Where the user stands in the list: a dot per session in its state's color, the
 * full one theirs, a dotted one for a finished turn (nothing going on there), a heavy
 * one for a question or a session at work; a count past MAX_DOTS. */
function position(t: Walked): { text: string; color?: string }[] {
  if (t.names.length > MAX_DOTS) return [{ text: `${t.index + 1}/${t.names.length}` }]
  return t.names.map((_, i) => {
    const state = t.states?.[i] ?? ''
    return { text: i === t.index ? '●' : state === 'done' ? '◌' : state === 'working' || state === 'waiting' ? '⭘' : '○', color: STATE_COLORS[state] }
  })
}

/** The dots as Text props and text, uncolored ones dim. */
function dotTexts(t: Walked): [{ color?: string; dimColor?: true }, string][] {
  return position(t).map(d => [d.color ? { color: d.color } : { dimColor: true }, d.text])
}

/** The sessions asking a question, other than the one shown, the oldest question
 * first: 0 goes to the first. */
function askingIndexes(t: Walked): number[] {
  const asking = (t.states ?? []).flatMap((s, j) => (s === 'waiting' && j !== t.index ? [j] : []))
  return asking.sort((a, b) => (t.since?.[a] ?? 0) - (t.since?.[b] ?? 0))
}

function askingIndex(t: Walked): number {
  return askingIndexes(t)[0] ?? -1
}

/** A session busy with its task: at work, or asking a question about it. */
const busy = (state: string | undefined) => state === 'working' || state === 'waiting'

/** The next busy session after the one picked, round the list; -1 for none. */
function nextWorking(t: Walked): number {
  const n = t.names.length
  const from = pickedIndex(t)
  for (let k = 1; k < n; k++) {
    const i = (from + k) % n
    if (busy(t.states?.[i])) return i
  }
  return -1
}

/** `3 sessions working` and the key that goes through them: every busy session, the
 * one shown too; a single one only when at work elsewhere (a question has its own
 * key); null when there is nowhere to go. */
function atWork(t: Walked): [string, string] | null {
  const states = t.states ?? []
  const n = states.filter(busy).length
  const from = pickedIndex(t)
  const elsewhere = states.some((s, i) => s === 'working' && i !== from)
  if (nextWorking(t) < 0 || (n < 2 && !elsewhere)) return null
  return [`${n} ${n === 1 ? 'session' : 'sessions'} working`, `(${keyName('1', '↓')})`]
}

const MAX_QUESTIONS_NAMED = 3

/** `? api, web, docs +2`: the questions waiting, the oldest first; '' for none. */
function questionsLabel(t: Walked): string {
  const names = askingIndexes(t).map(i => t.names[i])
  if (names.length === 0) return ''
  const more = names.length - MAX_QUESTIONS_NAMED
  return `? ${names.slice(0, MAX_QUESTIONS_NAMED).join(', ')}${more > 0 ? ` +${more}` : ''}`
}


/** `plain` dim as the footer, `greyed` fainter still, `marked` the band's color,
 * `here` the session shown, a dot in its state's `color`. */
type HintPart = { text: string; look: 'plain' | 'greyed' | 'marked' | 'here'; color?: string }

/** The band's buttons as styled text, for the right end of the line under the
 * prompt (its dots go on the row below): no buttons there, the keys walk it. None
 * while this session is the only one, with nowhere to go. */
function hintParts(trail: Walked | null, announced: Announced | null): HintPart[] | null {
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
    step(previous, `${backKeys()} ◀ ${previous}`, `${backKeys()} ◀ Back`, toBack),
    { text: t.names[t.index] ? `  ${t.names[t.index]}  ` : '  ', look: 'here' },
    step(following, `${following} ▶ ${nextKeys()}`, `Next ▶ ${nextKeys()}`, toForth),
    ...(announced !== null && !toBack && !toForth
      ? [{ text: `  → ${announced.toName}${counting}`, look: 'marked' as const }]
      : []),
    ...(t.byHand && following !== undefined && layout().pad ? [{ text: `  ${resumeKeys()}Auto`, look: 'marked' as const }] : []),
  ]
}

async function tabSessionOf($: EngineInterface, own: string): Promise<string> {
  return (await cli($, ['waiting', 'id', own]).catch(() => own)).trim() || own
}

async function cancelAnnounced($: EngineInterface, why: string): Promise<void> {
  await update($, ANNOUNCED, () => null)
  await cli($, ['waiting', 'cancel', why])
}

/** Walking a band shown all the time takes over from the automatic switches; a band that
 * comes with the switches leaves it on. */
async function walkTrail($: EngineInterface, step: 'back' | 'forward'): Promise<void> {
  if (walking) return
  walking = true
  try {
    const pause = bandAlways && autoSwitch !== 'off'
    await cli($, ['waiting', step, await $.session.id(), ...(pause ? ['--pause'] : [])])
  } finally {
    walking = false
  }
}

/** Whether a walking key belongs to the band now: shown, or gone a moment ago, and
 * held with its modifier or typed in the empty prompt box. */
function bandTakes(trail: Walked | null): boolean {
  const typed = layout().modifier === undefined
  return (draftEmpty || !typed) && (trail !== null || polledAt - trailGoneAt < WALK_KEY_GRACE_MS)
}

async function resumeAutoSwitch($: EngineInterface): Promise<void> {
  await update($, TRAIL, t => t && { ...t, byHand: false })
  await cli($, ['waiting', 'resume'])
}

/** Why the band counts down to a switch, for its note. */
function reason(a: Announced): string {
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

async function route($: EngineInterface, path: string): Promise<Route> {
  return JSON.parse(await cli($, ['route', path])) as Route
}

/** The repository a directory the guard met lies in, without the sessions a
 * question asks for afresh. One in no repository is looked at again after
 * UNROUTED_MS: a clone or a `git init` since. */
type Routed = { root: string | null; temporary: boolean; at: number }
const routed = new Map<string, Routed>()
const UNROUTED_MS = 60_000
const MAX_ROUTED = 200

/** The repository `dir` lies in, from what the guard met or a `route` process;
 * `fresh`: the route, when one ran. */
async function routeOf($: EngineInterface, dir: string): Promise<Routed & { fresh?: Route }> {
  const now = await $.clock.now()
  const known = routed.get(dir)
  if (known && (known.root !== null || now - known.at < UNROUTED_MS)) return known
  const fresh = await route($, dir)
  routed.delete(dir)
  const oldest = routed.keys().next()
  if (routed.size >= MAX_ROUTED && !oldest.done) routed.delete(oldest.value)
  const found = { root: fresh.root, temporary: fresh.temporary, at: now }
  routed.set(dir, found)
  return { ...found, fresh }
}

const dirname = (path: string) => path.slice(0, path.lastIndexOf('/')) || '/'

async function findRoot($: EngineInterface): Promise<string | null> {
  const root = await $.session.root()
  return (await route($, root)).root ?? root
}

/** The session's repository, found once; a failure is tried again on the next call. */
function currentRoot($: EngineInterface): Promise<string | null> {
  sessionRoot ??= findRoot($).catch((error: unknown) => {
    sessionRoot = undefined
    throw error
  })
  return sessionRoot
}

async function resolvePath($: EngineInterface, raw: string): Promise<string> {
  const path =
    raw === '~' || raw.startsWith('~/') ? `${(await $.env.get('HOME')) ?? ''}${raw.slice(1)}` : raw
  return joinPath(await $.session.cwd(), path)
}

const RENAME_RETRY_MS = 250
const RENAME_ATTEMPTS = 40
/** The names `/rename` was run with by this mod, whose answer it hides. */
const autoRenames = new Set<string>()

/** The name this session should take (its repository's), empty to keep its own. */
async function suggestedName($: EngineInterface): Promise<string> {
  return (await cli($, ['auto-name'])).trim()
}

/** Whether the session starts with no conversation: not a resumed one, whose name
 * (or lack of one) is the user's. */
async function startsAfresh($: EngineInterface): Promise<boolean> {
  const messages = await $.session.messages({ last: 1 })
  return !('deny' in messages) && messages.length === 0
}

/** Runs `/rename` as soon as the session takes commands (not while it starts). */
async function rename($: EngineInterface, naming: Promise<string>, attempt = 0): Promise<void> {
  const name = await naming
  if (!name) return
  try {
    autoRenames.add(name)
    await $.command.run({ command: 'rename', args: name })
  } catch {
    if (attempt < RENAME_ATTEMPTS) {
      $.clock.after(RENAME_RETRY_MS, () => void rename($, naming, attempt + 1))
    }
  }
}

type Choice = { label: string; description: string }

// $.ui.ask takes labels only: its AskUserQuestion call gets their descriptions here.
const described = new Map<string, Choice[]>()

/** Asks in Claude Code's own question dialog, each option saying what it leads to;
 * resolves the label picked, or undefined when nobody answered. */
async function choose(
  $: EngineInterface,
  question: string,
  header: string,
  options: Choice[],
): Promise<string | undefined> {
  described.set(question, options)
  try {
    const answer = await $.ui.ask(question, { options: options.map(o => o.label), header })
    return options.some(o => o.label === answer) ? answer : undefined
  } catch {
    return undefined
  } finally {
    described.delete(question)
  }
}

/** An AskUserQuestion call with the descriptions of the plugin's own choices, which
 * `$.ui.ask` cannot carry. */
function withDescriptions<T>(e: T): T {
  const asked = e as unknown as { questions?: { question: string; options?: { label: string }[] }[] }
  if (!asked.questions?.some(q => described.has(q.question))) return e
  const questions = asked.questions.map(q => {
    const choices = described.get(q.question)
    if (!choices) return q
    return {
      ...q,
      options: (q.options ?? []).map(o => ({
        ...o,
        description: choices.find(c => c.label === o.label)?.description ?? '',
      })),
    }
  })
  return { ...e, questions }
}

/** Where the user said a task goes, as the hand_over tool takes it. */
type HandOverWhere = 'new-tab' | 'open-tab'

const HAND_OVER_WHERE: readonly HandOverWhere[] = ['new-tab', 'open-tab']

/** Where a hand-over went (nowhere: the work stays here), and the open tabs the task
 * could not be delivered to on the way, each with why. */
type HandedOver = { went?: string; unreachable: string[] }

type OpenTab = { session: TabSession; label: string }

function handOverChoices(repo: string, open: readonly OpenTab[]): Choice[] {
  const options: Choice[] = [
    {
      label: STAY,
      description: `Claude makes the change from this session, as it would without cc-ghostty.`,
    },
  ]
  if (open.length) {
    options.push({
      label: EXISTING_TAB,
      description:
        open.length === 1
          ? `The Claude session open on ${repo} (${open[0]?.label}) gets the task, and its tab comes to the front.`
          : `Pick one of the ${open.length} Claude sessions open on ${repo}: it gets the task, and its tab comes to the front.`,
    })
  }
  options.push({
    label: NEW_TAB,
    description: `A new Claude session on ${repo}, named after it, starts in a Ghostty tab with the task as its first prompt.`,
  })
  return options
}

async function pickTab($: EngineInterface, repo: string, open: readonly OpenTab[]): Promise<OpenTab | undefined> {
  if (open.length === 1) return open[0]
  const label = await choose(
    $,
    `Which Claude session on ${repo} should get the task?`,
    'Tab',
    open.map(o => ({ label: o.label, description: `${o.session.account ?? 'default account'}, in ${o.session.cwd}` })),
  )
  return open.find(o => o.label === label)
}

/** Asks where the task goes, offering first what the user said (`where`). An open
 * tab the task cannot be delivered to is dropped from the choices, and the user asked again. */
async function handOver(
  $: EngineInterface,
  target: Route & { root: string },
  prompt: string,
  where?: HandOverWhere,
): Promise<HandedOver> {
  const here = await currentRoot($)
  const repo = basename(target.root)
  const listed = target.sessions.slice(0, 4)
  const labels = tabLabels(listed)
  let open: OpenTab[] = listed.map((session, i) => ({ session, label: labels[i] ?? session.session_id }))
  const unreachable: string[] = []
  const task = prompt + (await reportBackNote($))
  const from = here ? ` from the Claude session on ${here}` : ''
  // What the user said goes first; the question is asked all the same, since `where`
  // is the model's word: a new tab starts a session on the model's text.
  const named = where === 'new-tab' ? NEW_TAB : where === 'open-tab' ? EXISTING_TAB : undefined
  let question = `This is work on ${repo}, outside ${basename(here ?? '')}: "${firstLine(prompt)}". Where should it be done?`
  for (;;) {
    const choices = handOverChoices(repo, open)
    const said = choices.find(o => o.label === named)
    const choice = await choose($, question, 'Hand-over', said ? [said, ...choices.filter(o => o !== said)] : choices)
    if (choice === NEW_TAB) {
      // One argument: a task starting with a dash is no option to cc-ghostty's parser.
      await cli($, ['open-tab', target.root, `--prompt=${task}`, `--handed-over-by=${await $.session.id()}`])
      return { went: `a new Ghostty tab on ${target.root}`, unreachable }
    }
    if (choice !== EXISTING_TAB) return { unreachable }
    const picked = await pickTab($, repo, open)
    if (!picked) return { unreachable }
    const sent = await $.session
      .send({ to: { sessionId: picked.session.session_id }, text: `Task handed over${from}:\n\n${task}` })
      .catch((error: unknown) => ({
        isDelivered: false as const,
        reason: error instanceof Error ? error.message : String(error),
      }))
    if (sent.isDelivered) {
      if (picked.session.ghostty_surface_id) {
        await cli($, ['focus', picked.session.session_id]).catch(() => undefined)
      }
      return { went: `the open Claude tab "${picked.label}" on ${target.root}`, unreachable }
    }
    unreachable.push(`"${picked.label}" (${sent.reason})`)
    open = open.filter(o => o !== picked)
    question = `${picked.label} could not be reached (${sent.reason}). Where should the work on ${repo} be done?`
  }
}

/** What Claude is told of the open tabs a task could not be delivered to. */
function unreachableNote(unreachable: readonly string[]): string {
  if (!unreachable.length) return ''
  const tabs = unreachable.length === 1 ? 'tab' : 'tabs'
  return ` The task could not be delivered to the open Claude ${tabs} ${unreachable.join(', ')}.`
}

function firstLine(text: string, max = 80): string {
  const line = text.trim().split('\n')[0] ?? ''
  return line.length > max ? `${line.slice(0, max - 1)}…` : line
}

/** What a handed-over task ends with: how to keep the session handing it over posted. */
async function reportBackNote($: EngineInterface): Promise<string> {
  const here = await currentRoot($)
  const from = here ? `the Claude session on ${here}` : 'the Claude session that handed this over'
  return (
    `\n\nKeep ${from} posted ${reportBackTo(await $.session.id())}: ` +
    'a short report at each important step (status `progress`), when it needs a decision there ' +
    '(`needs-decision`), and once the task is done (`done`: what was done, what is left). ' +
    'Without that tool, send the reports with SendMessage to that session.'
  )
}

async function insideGhostty($: EngineInterface): Promise<boolean> {
  return Boolean(await $.env.get('GHOSTTY_SURFACE_ID'))
}

/** Where `run_commands` (the plugin option) sends a command to watch or answer. */
type RunTarget = 'ask' | 'here' | 'tab' | `pane-${'right' | 'down' | 'left' | 'up'}`

const RUN_TARGETS: readonly RunTarget[] = ['ask', 'here', 'tab', 'pane-right', 'pane-down', 'pane-left', 'pane-up']

const PANE_SIDES = { right: 'on the right', down: 'below', left: 'on the left', up: 'above' }

let runTarget: RunTarget = 'ask'

/** Whether the cross-repository question is asked (the `hand_over` option): always,
 * in Ghostty only, or never. */
const HAND_OVER_MODES = ['ask', 'ghostty', 'here'] as const
let handOverMode: (typeof HAND_OVER_MODES)[number] = 'ask'
/** The `auto_name` option: new sessions named after their repository. */
let autoName = true

async function asksHandOver($: EngineInterface): Promise<boolean> {
  return handOverMode === 'ask' || (handOverMode === 'ghostty' && (await insideGhostty($)))
}

/** Which states ring a session's tab, as the `notify` option says. */
type Setting = 'all' | 'questions' | 'off'

const SETTINGS: readonly Setting[] = ['all', 'questions', 'off']

let notify: Setting = 'all'
let autoSwitch: Setting = 'off'
const DEFAULT_AUTO_SWITCH_DELAY = 3
let autoSwitchDelay = DEFAULT_AUTO_SWITCH_DELAY
/** How the band lists the sessions (`cc-ghostty waiting`'s `order`). */
const ORDERS = ['tabs', 'waiting', 'oldest', 'newest'] as const
let order: string = 'tabs'
const BANDS = ['hint', 'above', 'switches'] as const
/** The `band` option: the band in every session, all the time. */
let bandAlways = true
/** `band` set to `hint`: the band as text at the end of the hint line under the prompt. */
let bandInHint = true

/** Where the command runs: the option's choice, else the user's. */
async function pickRunTarget($: EngineInterface, command: string): Promise<RunTarget> {
  if (runTarget !== 'ask') return runTarget
  const choice = await choose($, `Where should \`${command}\` run?`, 'Command', [
    {
      label: RUN_HERE,
      description: 'Claude runs it in this session, as usual: it reads the output, and keeps a long-running command in the background.',
    },
    {
      label: PANE_RIGHT,
      description: 'A Ghostty pane beside this session runs it: you watch it and answer it there, and Claude goes on without its output.',
    },
    {
      label: PANE_BELOW,
      description: 'The same, in a Ghostty pane under this session.',
    },
    {
      label: RUN_NEW_TAB,
      description: 'A Ghostty tab of its own, named after the command, runs it. Like the panes, it comes back after a crash.',
    },
  ])
  if (choice === PANE_RIGHT) return 'pane-right'
  if (choice === PANE_BELOW) return 'pane-down'
  if (choice === RUN_NEW_TAB) return 'tab'
  return 'here'
}

type Verdict = Awaited<ReturnType<EngineInterface['tool']['check']>>

async function sandboxed($: EngineInterface): Promise<boolean> {
  const sandbox = (await $.settings.read({ key: 'sandbox' })) as { enabled?: unknown } | undefined
  return sandbox?.enabled === true
}

/** What Claude Code decides for a command a pane or a tab would run: the same as for
 * that command run with Bash. `where` and `run_commands` pick the place, never
 * whether it runs. A Bash allow that may rest on the sandbox is no allow here: a pane
 * runs outside it. */
async function commandVerdict($: EngineInterface, command: string): Promise<Verdict> {
  const bash = await $.tool.check({ tool: 'Bash', input: { command } })
  if (bash.decision === 'deny') {
    return {
      decision: 'deny',
      reason: `cc-ghostty: Claude Code refuses \`${command}\` as a Bash call${bash.reason ? `: ${bash.reason}` : '.'}`,
    }
  }
  if (bash.decision === 'allow' && (bash.rule || !(await sandboxed($)))) return { decision: 'allow' }
  return {
    decision: 'ask',
    reason: `Run \`${command}\` in a Ghostty pane or tab? Claude Code would ask before running it with Bash.`,
  }
}

/** Runs the command where the option or the user says; resolves where it went, or
 * undefined to run it here. */
async function runInTerminal(
  $: EngineInterface,
  command: string,
  name?: string,
  directory?: string,
  where?: RunTarget,
): Promise<string | undefined> {
  const target = where && where !== 'ask' ? where : await pickRunTarget($, command)
  if (target === 'here' || target === 'ask') return undefined
  const dir = directory ? await resolvePath($, directory) : await $.session.cwd()
  const named = name ? ['--name', name] : []
  if (target === 'tab') {
    await cli($, ['open-tab', dir, '--run', command, ...named])
    return 'a new Ghostty tab'
  }
  const side = target.slice('pane-'.length) as keyof typeof PANE_SIDES
  await cli($, ['split', side, dir, '--run', command, ...named])
  return `a Ghostty pane ${PANE_SIDES[side]}`
}

async function registerHandOverTool($: EngineInterface): Promise<void> {
  await $.tool.register({
    name: TOOL_NAME,
    description: HAND_OVER_DESCRIPTION,
    inputSchema: {
      type: 'object',
      properties: {
        repo_path: { type: 'string', description: 'Absolute path inside the target repository.' },
        prompt: {
          type: 'string',
          description: 'Self-contained instructions for the session that will do the work.',
        },
        where: {
          type: 'string',
          enum: [...HAND_OVER_WHERE],
          description:
            'Only when the user said where the work should go: a new tab, or the Claude tab already ' +
            'open on that repository. The user confirms it, offered first.',
        },
      },
      required: ['repo_path', 'prompt'],
    },
    isDeferred: false,
  })
}

async function registerRunTool($: EngineInterface): Promise<void> {
  await $.tool.register({
    name: RUN_TOOL_NAME,
    description: RUN_DESCRIPTION,
    inputSchema: {
      type: 'object',
      properties: {
        command: { type: 'string', description: 'The shell command to run.' },
        name: { type: 'string', description: 'A short name for its tab or pane (default: the command).' },
        directory: { type: 'string', description: 'Where it runs (default: the current directory).' },
        where: {
          type: 'string',
          enum: [...RUN_TARGETS.filter(t => t !== 'ask')],
          description:
            'Only when the user said where it should run: a pane on that side, a new tab, or here ' +
            '(then run it with Bash). It overrides the setting and skips the question of where; ' +
            'whether it runs still follows Claude Code\'s permissions for that command.',
        },
      },
      required: ['command'],
    },
    isDeferred: false,
  })
}

export const register: Register = (on, options) => {
  const configured = (options as Record<string, unknown> | undefined)?.run_commands
  runTarget = RUN_TARGETS.find(t => t === configured) ?? 'ask'
  const settings = (options ?? {}) as Record<string, unknown>
  notify = SETTINGS.find(n => n === settings.notify) ?? 'all'
  autoSwitch = SETTINGS.find(n => n === settings.auto_switch) ?? 'off'
  const delay = Number(settings.auto_switch_delay)
  autoSwitchDelay = Number.isFinite(delay) && delay >= 1 ? delay : DEFAULT_AUTO_SWITCH_DELAY
  order = ORDERS.find(o => o === settings.order) ?? 'tabs'
  keyboard = KEYBOARDS.find(k => k === settings.keyboard) ?? 'ctrl-arrow'
  const band = BANDS.find(b => b === settings.band) ?? 'hint'
  bandAlways = band !== 'switches'
  bandInHint = band === 'hint'
  handOverMode = HAND_OVER_MODES.find(m => m === settings.hand_over) ?? 'ask'
  autoName = settings.auto_name !== false
  let lastAttention: Attention | undefined

  on('session.state', ($, e, next) => {
    const now = attentionOf(e, lastAttention)
    if (now !== undefined && now !== lastAttention) {
      lastAttention = now
      signal($, now)
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('session.start', async ($, e, next) => {
    // Named as early as possible: the name is worked out while the session starts,
    // and `/rename` runs the moment the session takes commands.
    if (e.isInteractive && autoName) {
      const naming = startsAfresh($)
        .then(fresh => (fresh ? suggestedName($) : ''))
        .catch(() => '')
      $.clock.after(0, () => void rename($, naming))
    }
    if (await asksHandOver($).catch(() => true)) await registerHandOverTool($)
    await $.tool.register({
      name: REPORT_TOOL_NAME,
      description:
        'Report on a task another Claude session handed over to this one, back to that session: ' +
        'at each important step, when it needs a decision there, and once done. Call it when the task says so.',
      inputSchema: {
        type: 'object',
        properties: {
          session_id: { type: 'string', description: 'The id of the session that handed the task over, as the task gives it.' },
          status: {
            type: 'string',
            enum: [...REPORT_STATUSES],
            description: 'progress: an important step; needs-decision: a question for that session; done: the task is over.',
          },
          report: { type: 'string', description: 'What was done, what is left or what needs deciding.' },
        },
        required: ['session_id', 'status', 'report'],
      },
      isDeferred: false,
    })
    const handedBy = await $.env.get('CC_GHOSTTY_HANDED_OVER_BY').catch(() => undefined)
    if (handedBy) await rememberHandedOverBy($, handedBy).catch(() => undefined)
    const inGhostty = await insideGhostty($).catch(() => false)
    if (runTarget !== 'here' && inGhostty) await registerRunTool($)
    if (e.isInteractive && inGhostty && (autoSwitch !== 'off' || bandAlways)) {
      startedAt = await $.clock.now()
      const dir = (await cli($, ['waiting', 'where']).catch(() => '')).trim()
      if (!dir) return next(e)
      waitingDir = dir
      void cli($, ['waiting', 'start', '--order', order]).catch(() => undefined)
      const own = await $.session.id()
      // The watcher knows the session by its tab's id, which a conversation Claude
      // moves to the background no longer runs under: asked again only while the
      // band does not list the id this session goes by.
      let tabSession = own
      let tabAskedAt = -Infinity
      const follow = async (): Promise<number> => {
        const { listed, nextMs } = await followWatcher($, dir, tabSession)
        const now = await $.clock.now()
        if (listed.length > 0 && !listed.includes(tabSession) && now - tabAskedAt >= TAB_SESSION_REFRESH_MS) {
          tabAskedAt = now
          void tabSessionOf($, own).then(id => (tabSession = id))
        }
        return nextMs
      }
      const again = (): void => {
        void follow()
          .catch(() => FOLLOW_MS)
          .then(ms => {
            $.clock.after(ms, again)
          })
      }
      again()
    }
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // Claude Code's survey answers digits too: the band yields to it.
    if (e.props.hasSurvey || (bandInHint && e.surface === 'terminal')) return next(e)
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
    const back = `${backKeys()} ◀ ${previous ?? 'Back'}`
    const here = t.names[t.index] ? ` ${t.names[t.index]} ` : ' '
    const forth = `${following ?? 'Next'} ▶ ${nextKeys()}`
    // An announced switch counts down right of the button it goes to: Next mostly,
    // Back for a return; one to elsewhere names its target.
    const toForth = announced !== null && following !== undefined && announced.toName === following
    const toBack = announced !== null && !toForth && previous !== undefined && announced.toName === previous
    const target = announced !== null && !toBack && !toForth ? ` → ${announced.toName}` : ''
    const counting = announced === null ? '' : `${target} ${SPINNER[announced.frame]} ${announced.seconds}s`
    const countdown = announced === null ? [] : [h(Text, { color: ACCENT }, counting)]
    // Paused by walking, with a session waiting: where the countdown would run, a
    // button to switch again.
    const resume = t.byHand && following !== undefined ? `${resumeKeys()}↻ Auto` : ''
    const resuming = resume ? [h(Text, {}, ' '), pressable('resume', resume, () => resumeAutoSwitch($), true)] : []
    const offered = offer(t)
    const answer = offered?.[0] ?? ''
    const press = offered?.[1] ?? ''
    const working = atWork(t)
    const answering = answer
      ? [
          h(Text, { dimColor: true }, working ? ' · ' : '  '),
          h(
            Button,
            { key: 'question', label: answer, onPress: async () => pick($, 'question'), ...(terminal ? { plain: true as const } : {}) },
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
            { key: 'working', label: working[0], onPress: async () => pick($, 'working'), ...(terminal ? { plain: true as const } : {}) },
            h(Text, { color: 'error' }, working[0]),
          ),
          h(Text, { dimColor: true }, ` ${working[1]}`),
        ]
      : []
    const notes =
      resume
        ? ['switches paused while you walk · ↻ Auto resumes them', 'switches paused']
        : announced === null
          ? layout().modifier === undefined
            ? ['in an empty prompt · auto_switch in /plugin, ghostty options', 'in an empty prompt']
            : ['auto_switch in /plugin, ghostty options']
          : [`${reason(announced)} · any key stays`, 'any key stays']
    return band(
      where.length + back.length + forth.length + here.length + counting.length + (resume ? resume.length + 1 : 0) + (answer ? answer.length + press.length + 3 : 0) + (working ? working[0].length + working[1].length + 3 : 0),
      notes,
      ...(alone ? [h(Text, {}, where)] : [...dotTexts(t).map(([props, text]) => h(Text, props, text)), h(Text, {}, ' ')]),
      previous === undefined ? greyed(back) : pressable('back', back, () => walkTrail($, 'back'), toBack),
      ...(toBack ? countdown : []),
      h(Text, {}, here),
      following === undefined ? greyed(forth) : pressable('forward', forth, () => walkTrail($, 'forward'), toForth),
      ...(toBack ? [] : countdown),
      ...resuming,
      ...followingWork,
      ...answering,
    )
  }).catch(($, e, next) => next(e))

  // The mode labels sit at the right end of the prompt's footer: the round goes there,
  // before them, taking no row of its own.
  on('ui.render', { component: 'SessionMode' }, async ($, e, next) => {
    if (!bandInHint || e.surface !== 'terminal') return next(e)
    const trail = await read($, TRAIL)
    const parts = hintParts(trail, await read($, ANNOUNCED))
    if (parts === null) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const drawn = parts.map(p =>
      h(Text, p.color ? { color: p.color } : p.look === 'greyed' ? { color: 'subtle' } : p.look === 'marked' ? { color: ACCENT } : p.look === 'here' ? {} : { dimColor: true }, p.text),
    )
    const modes = e.props.modes.length > 0 ? [h(Text, { dimColor: true }, ' · '), await next(e)] : []
    // The dots on the row below the buttons, at its right end: the names around them
    // change from one session to the next, the dots stay put. The question 0 goes to
    // comes before them.
    const offered = trail ? offer(trail) : null
    const working = trail ? atWork(trail) : null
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
    const trail = shownTrail
    const step = walkStep(e)
    if (step && e.component === 'Prompt') {
      if (bandTakes(trail)) {
        void noteKeystroke($).catch(() => undefined)
        if (step === 'resume') {
          if (trail?.byHand) void resumeAutoSwitch($).catch(() => undefined)
          return {}
        }
        pick($, step === 'back' ? -1 : step === 'forward' ? 1 : step)
        return {}
      }
    }
    const passed = next(e)
    void noteKeystroke($).catch(() => undefined)
    if (trail && !bandAlways) {
      dismissedTrail = trail.movedAt
      shownTrail = null
      void update($, TRAIL, () => null).catch(() => undefined)
    }
    return passed
  }).catch(($, e, next) => next(e))

  on('prompt.edit', async ($, e, next) => {
    // A walking digit that slipped past `ui.key` still never lands in the empty box.
    if (e.key && !e.key.ctrl && !e.key.meta && padKeys() && WALK_DIGITS[e.key.key] && !e.text && bandTakes(shownTrail)) {
      return { text: e.text, cursor: e.cursor }
    }
    if ((await read($, ANNOUNCED)) !== null) void cancelAnnounced($, 'prompt edited').catch(() => undefined)
    const edited = await next(e)
    draftEmpty = !edited.text
    return edited
  }).catch(($, e, next) => next(e))

  // The automatic `/rename` is no business of the conversation: its answer is not
  // drawn (its echo line is the engine's, which no hook reaches; a `/rename` the
  // person types keeps its answer).
  on('ui.render', { component: 'CommandOutput' }, ($, e, next) => {
    if (e.props.command !== 'rename' || !autoRenames.has(e.props.args)) return next(e)
    const { Box } = $.ui.resolve(e)
    return h(Box, {}) as RenderElement
  })

  on('prompt.submit', ($, e, next) => {
    if (!e.command && !e.isMeta) lastPrompt = e.text
    draftEmpty = true
    return next(e)
   }).catch(($, e, next) => next(e))

  // A task handed over by an open tab arrives as a message: the session it names is
  // remembered, for report_back to deliver to.
  on('session.receive', async ($, e, next) => {
    const id = [...e.text.matchAll(REPORT_BACK_TO)].pop()?.[1]
    if (id && e.agentId === undefined && PEER_ORIGINS.has(e.origin.kind)) await rememberHandedOverBy($, id)
    return next(e)
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: 'AskUserQuestion' }, ($, e, next) => next(withDescriptions(e))).catch(
    ($, e, next) => next(e),
  )

  on('tool.call', { tool: TOOL }, async ($, e) => {
    const input = e as unknown as { repo_path: string; prompt: string; where?: unknown }
    const target = await route($, await resolvePath($, input.repo_path))
    if (!target.root) return { result: `${input.repo_path} is not inside a git repository.` }
    const where = HAND_OVER_WHERE.find(w => w === input.where)
    // What the user asks for wins over a "Keep working here" they gave before.
    if (where) await forgetKeptHere($, target.root).catch(() => undefined)
    const root = target.root
    const { went, unreachable } = where
      ? await handOver($, { ...target, root }, input.prompt, where)
      : await handOverOnce($, root, input.prompt, async () => ({ ...target, root }))
    const failed = unreachableNote(unreachable)
    if (!went) {
      return { result: `The user wants this done here, in this session. Go ahead with it.${failed}` }
    }
    return {
      result: `Handed over to ${went}.${failed} Do not do that work here: that session reports back here as it goes.`,
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'cc-ghostty: the hand-over failed; ask the user how to proceed.' },
  )

  on('tool.call', { tool: REPORT_TOOL }, async ($, e) => {
    const input = e as unknown as { session_id: string; status?: unknown; report: string }
    const status = REPORT_STATUSES.find(s => s === input.status) ?? 'progress'
    if (!(await handedOverBy($, input.session_id))) {
      return {
        result:
          `No session handed a task over to this one under the id "${input.session_id}": the report was not sent. ` +
          'Report only to the session_id the task handed over gives.',
      }
    }
    const here = await currentRoot($)
    const to = here ? ` to the Claude session on ${here}` : ''
    const sent = await $.session.send({
      to: { sessionId: input.session_id },
      text: `${REPORT_HEADINGS[status]}${to}:\n\n${input.report}`,
    })
    return { result: sent.isDelivered ? 'Report sent.' : `The report was not delivered: ${sent.reason}` }
  }).catch(($, e, next) =>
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
  on('tool.run', { tool: RUN_TOOL }, async ($, e) => {
    const input = e as unknown as { command: string; name?: string; directory?: string; where?: unknown }
    const where = RUN_TARGETS.find(t => t === input.where)
    if (!(await insideGhostty($))) {
      return { result: 'This session does not run in Ghostty: run the command with Bash.' }
    }
    const went = await runInTerminal($, input.command, input.name, input.directory, where)
    if (!went) {
      runHere.add(input.command)
      return { result: 'The user wants it run here, in this session: run it with Bash.' }
    }
    return {
      result: `Started in ${went}; the user watches it there. Do not run it again here, and do not wait for it.`,
    }
  }).catch(($, e, next) =>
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
    const command = (e as unknown as { command?: unknown }).command
    if (
      runTarget === 'here' ||
      typeof command !== 'string' ||
      runHere.has(command) ||
      !WATCHED_COMMAND.test(unquoted(command))
    ) {
      return next(e)
    }
    if (!(await insideGhostty($)) || (await sandboxed($))) return next(e)
    const went = await runInTerminal($, command)
    if (!went) {
      runHere.add(command)
      return next(e)
    }
    return {
      deny: `cc-ghostty: the user started this command in ${went} and watches it there. Do not run it here, and do not wait for it.`,
    }
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: ['Edit', 'Write', 'NotebookEdit', 'Bash'] }, async ($, e, next) => {
    if (e.agentId !== undefined || !(await asksHandOver($))) return next(e)
    const targets = toolTargets(e as unknown as { tool: string } & Record<string, unknown>)
    if (!targets.length) return next(e)
    const here = await currentRoot($)
    for (const raw of targets) {
      const path = await resolvePath($, raw)
      if (here && (path === here || path.startsWith(`${here}/`))) continue
      const dir = e.tool === 'Bash' ? path : dirname(path)
      const found = await routeOf($, dir)
      // A clone in a scratchpad is read or tried out, not a project to hand over.
      if (!found.root || found.root === here || found.temporary) continue

      const root = found.root
      const prompt = lastPrompt ?? `Continue this in ${root}.`
      const { went, unreachable } = await handOverOnce($, root, prompt, async () => ({
        ...(found.fresh ?? (await route($, dir))),
        root,
      }))
      if (!went) return next(e)
      return {
        deny:
          `cc-ghostty: the user handed the work on ${root} over to ${went}, with their last prompt.${unreachableNote(unreachable)} ` +
          `Do not change ${root} from this session; finish only what belongs here and tell the user where the rest went. ` +
          'That session reports back here as it goes.',
      }
    }
    return next(e)
  }).catch(($, e, next) => next(e))
}
