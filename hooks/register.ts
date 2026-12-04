import type { EngineInterface, Register, RenderElement } from 'claude-code'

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
  'When the user said where the work should go ("in a new tab", "in the api tab"), pass `where`, even if they chose to keep working here before: what they ask now wins.',
  'The session that takes the task reports back here with messages: at each important step (tell the user in a line), when it needs a decision (bring it to the user), and when it is done (tell the user, then go on with what depended on it).',
].join(' ')

const RUN_DESCRIPTION = [
  'Run, in a Ghostty pane or tab, a command that keeps running (a dev server, a watcher, `tail -f`, logs), that the user will want to watch (a long build, a deploy), or that needs a human (a login, a password, a prompt, an interactive tool).',
  'Call it instead of Bash for such commands. Without `where`, it asks the user whether to run it in a pane on the right, a pane below, a new tab, or here; follow its answer.',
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

const joinPath = (base: string, path: string) =>
  path.startsWith('/') ? path : `${base.replace(/\/+$/, '')}/${path}`

const unquote = (word: string) => word.replace(/^(['"])(.*)\1$/, '$2')

/** Commands that change a repository: reading one (`cd`, `git log`, `grep`, a script
 * that reads) is no work to hand over. */
const MODIFYING_COMMAND = new RegExp(
  [
    '\\bgit\\s+(?:-[Cc]\\s+\\S+\\s+)*(?:commit|push|pull|merge|rebase|reset|checkout|switch|restore|add|rm|mv|stash|cherry-pick|revert|tag|apply|am|clean|init|worktree|submodule|branch\\s+-[dDmMcC])\\b',
    '(?:^|[;&|(]|\\$\\()\\s*(?:sudo\\s+)?(?:rm|mv|cp|mkdir|rmdir|touch|chmod|chown|ln|truncate|patch)\\s',
    '\\bsed\\s+(?:-\\S+\\s+)*-[a-zA-Z]*i',
    '\\bperl\\s+-[a-zA-Z]*i',
    '(?:^|[^<>&0-9])>{1,2}\\s*(?!&|/dev/null\\b)[^\\s|;&]',
    '\\btee\\b',
    '\\b(?:npm|pnpm|yarn|bun)\\s+(?:install|i|ci|add|remove|rm|uninstall|update|upgrade|version|publish)\\b',
    '\\buv\\s+(?:add|remove|lock|sync|version)\\b',
    '\\bpip3?\\s+install\\b',
    '\\bpoetry\\s+(?:add|remove|lock|install|update)\\b',
    '\\bcargo\\s+(?:add|remove|update|fix)\\b',
    '\\bgo\\s+(?:get|mod\\s+tidy)\\b',
    '\\bruff\\s+format\\b',
    '\\bblack\\s',
    '--fix\\b',
    '--write\\b',
    '\\bgh\\s+(?:pr|release)\\s+(?:create|merge)\\b',
  ].join('|'),
)

const BASH_TARGET = /(?:^|&&|;|\|\||\()\s*(?:cd\s+|git\s+-C\s+|pushd\s+)(\S+)/

function bashTarget(command: string): string | undefined {
  const word = BASH_TARGET.exec(command)?.[1]
  return word ? unquote(word) : undefined
}

function toolTarget(e: { tool: string } & Record<string, unknown>): string | undefined {
  if (e.tool === 'Bash' && typeof e.command === 'string') {
    return MODIFYING_COMMAND.test(unquoted(e.command)) ? bashTarget(e.command) : undefined
  }
  for (const key of ['file_path', 'notebook_path']) {
    if (typeof e[key] === 'string') return e[key]
  }
  return undefined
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

/** Questions on their way, by repository: tool calls made together ask once. */
const asking = new Map<string, Promise<string | undefined>>()

/** Asks where work on `target` goes, unless the user chose this session for it
 * lately; resolves where it went, or undefined to do it here. */
function handOverOnce(
  $: EngineInterface,
  target: Route & { root: string },
  prompt: string,
): Promise<string | undefined> {
  const pending = asking.get(target.root)
  if (pending) return pending
  const answer = (async () => {
    if (await keepsHere($, target.root).catch(() => false)) return undefined
    const went = await handOver($, target, prompt)
    if (!went) await keepHere($, target.root).catch(() => undefined)
    return went
  })().finally(() => asking.delete(target.root))
  asking.set(target.root, answer)
  return answer
}

async function cli($: EngineInterface, args: string[]): Promise<string> {
  const ran = await $.process.run(['python3', `${$.plugin.root}/bin/cc-ghostty`, ...args], {
    // Above the CLI's own worst case: a split waits up to 10 s for its pane, and reads
    // the accessibility tree (15 s at most) twice.
    timeoutMs: 60_000,
  })
  if (ran.exitCode !== 0) throw new Error(ran.stderr.trim() || `cc-ghostty ${args[0]} failed`)
  return ran.stdout
}

/** Records whether the session works or waits for its user (`cc-ghostty ps`,
 * `cc-ghostty next`), ringing its tab when it starts waiting. Never awaited: the
 * conversation goes on whatever becomes of it. */
function signal($: EngineInterface, state: 'working' | 'waiting'): void {
  void $.session
    .id()
    .then(id => {
      const bell = state === 'waiting' && notify !== 'off' ? ['--bell'] : []
      return cli($, ['signal', state, '--session', id, ...bell])
    })
    .catch(() => undefined)
}

async function route($: EngineInterface, path: string): Promise<Route> {
  return JSON.parse(await cli($, ['route', path])) as Route
}

async function findRoot($: EngineInterface): Promise<string | null> {
  const root = await $.session.root()
  return (await route($, root)).root ?? root
}

function currentRoot($: EngineInterface): Promise<string | null> {
  sessionRoot ??= findRoot($)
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

/** Asks where the task goes, unless the user said (`where`); resolves where it went,
 * or undefined to keep it here. */
async function handOver(
  $: EngineInterface,
  target: Route & { root: string },
  prompt: string,
  where?: HandOverWhere,
): Promise<string | undefined> {
  const here = await currentRoot($)
  const repo = basename(target.root)
  const sessions = target.sessions.slice(0, 4)
  const labels = tabLabels(sessions)
  const options: Choice[] = [
    {
      label: STAY,
      description: `Claude makes the change from this session, as it would without cc-ghostty.`,
    },
  ]
  if (sessions.length) {
    options.push({
      label: EXISTING_TAB,
      description:
        sessions.length === 1
          ? `The Claude session open on ${repo} (${labels[0]}) gets the task, and its tab comes to the front.`
          : `Pick one of the ${sessions.length} Claude sessions open on ${repo}: it gets the task, and its tab comes to the front.`,
    })
  }
  options.push({
    label: NEW_TAB,
    description: `A new Claude session on ${repo}, named after it, starts in a Ghostty tab with the task as its first prompt.`,
  })
  // An open tab asked for when none is open: the question says what can be done.
  const said =
    where === 'new-tab' ? NEW_TAB : where === 'open-tab' && sessions.length ? EXISTING_TAB : undefined
  const choice =
    said ??
    (await choose(
      $,
      `This is work on ${repo}, outside ${basename(here ?? '')}. Where should it be done?`,
      'Hand-over',
      options,
    ))
  const task = prompt + (await reportBackNote($))
  if (choice === NEW_TAB) {
    await cli($, ['open-tab', target.root, '--prompt', task])
    return `a new Ghostty tab on ${target.root}`
  }
  if (choice !== EXISTING_TAB) return undefined

  const picked =
    sessions.length === 1
      ? sessions[0]
      : sessions[
          labels.indexOf(
            (await choose(
              $,
              `Which Claude session on ${repo} should get the task?`,
              'Tab',
              sessions.map((s, i) => ({
                label: labels[i] ?? s.session_id,
                description: `${s.account ?? 'default account'}, in ${s.cwd}`,
              })),
            )) ?? '',
          )
        ]
  if (!picked) return undefined

  const from = here ? ` from the Claude session on ${here}` : ''
  await $.session.send({
    to: { sessionId: picked.session_id },
    text: `Task handed over${from}:\n\n${task}`,
  })
  if (picked.ghostty_surface_id) {
    await cli($, ['focus', picked.session_id]).catch(() => undefined)
  }
  return `the open Claude tab "${labels[sessions.indexOf(picked)]}" on ${target.root}`
}

/** What a handed-over task ends with: how to keep the session handing it over posted. */
async function reportBackNote($: EngineInterface): Promise<string> {
  const here = await currentRoot($)
  const from = here ? `the Claude session on ${here}` : 'the Claude session that handed this over'
  return (
    `\n\nKeep ${from} posted with the ${REPORT_TOOL} tool, session_id "${await $.session.id()}": ` +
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

/** Which states ring a session's tab, as the `notify` option says. */
type Notify = 'all' | 'questions' | 'off'

const NOTIFY_CHOICES: readonly Notify[] = ['all', 'questions', 'off']

let notify: Notify = 'all'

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
            '(then run it with Bash). It overrides the setting and skips the question.',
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
  const notifyOption = (options as Record<string, unknown> | undefined)?.notify
  notify = NOTIFY_CHOICES.find(n => n === notifyOption) ?? 'all'

  on('session.start', async ($, e, next) => {
    // Named as early as possible: the name is worked out while the session starts,
    // and `/rename` runs the moment the session takes commands.
    if (e.isInteractive) {
      const naming = startsAfresh($)
        .then(fresh => (fresh ? suggestedName($) : ''))
        .catch(() => '')
      $.clock.after(0, () => void rename($, naming))
    }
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
              'open on that repository. It skips the question.',
          },
        },
        required: ['repo_path', 'prompt'],
      },
      isDeferred: false,
    })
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
    if (runTarget !== 'here' && (await insideGhostty($).catch(() => false))) await registerRunTool($)
    return next(e)
  })

  // The automatic `/rename` is no business of the conversation: its answer is not
  // drawn (its echo line is the engine's, which no hook reaches; a `/rename` the
  // person types keeps its answer).
  on('ui.render', { component: 'CommandOutput' }, ($, e, next) => {
    if (e.props.command !== 'rename' || !autoRenames.has(e.props.args)) return next(e)
    const { Box } = $.ui.resolve(e)
    return h(Box, {}) as RenderElement
  })

  on('prompt.submit', ($, e, next) => {
    if (!e.command && !e.isMeta) {
      lastPrompt = e.text
      signal($, 'working')
    }
    return next(e)
   }).catch(($, e, next) => next(e))

  // Claude's questions and the plugin's own (`$.ui.ask`) both come this way.
  on('tool.call', { tool: 'AskUserQuestion' }, async ($, e, next) => {
    signal($, 'waiting')
    try {
      return await next(withDescriptions(e))
    } finally {
      signal($, 'working')
    }
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: TOOL }, async ($, e) => {
    const input = e as unknown as { repo_path: string; prompt: string; where?: unknown }
    const target = await route($, await resolvePath($, input.repo_path))
    if (!target.root) return { result: `${input.repo_path} is not inside a git repository.` }
    const where = HAND_OVER_WHERE.find(w => w === input.where)
    // What the user asks for wins over a "Keep working here" they gave before.
    if (where) await forgetKeptHere($, target.root).catch(() => undefined)
    const went = where
      ? await handOver($, { ...target, root: target.root }, input.prompt, where)
      : await handOverOnce($, { ...target, root: target.root }, input.prompt)
    if (!went) {
      return { result: 'The user wants this done here, in this session. Go ahead with it.' }
    }
    return { result: `Handed over to ${went}. Do not do that work here: that session reports back here as it goes.` }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'cc-ghostty: the hand-over failed; ask the user how to proceed.' },
  )

  on('tool.call', { tool: REPORT_TOOL }, async ($, e) => {
    const input = e as unknown as { session_id: string; status?: unknown; report: string }
    const status = REPORT_STATUSES.find(s => s === input.status) ?? 'progress'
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

  on('tool.call', { tool: RUN_TOOL }, async ($, e) => {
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

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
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
    if (!(await insideGhostty($))) return next(e)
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
    if (e.agentId !== undefined) return next(e)
    const raw = toolTarget(e as unknown as { tool: string } & Record<string, unknown>)
    if (!raw) return next(e)
    const path = await resolvePath($, raw)
    const here = await currentRoot($)
    if (here && (path === here || path.startsWith(`${here}/`))) return next(e)

    const target = await route($, path)
    // A clone in a scratchpad is read or tried out, not a project to hand over.
    if (!target.root || target.root === here || target.temporary) return next(e)

    const prompt = lastPrompt ?? `Continue this in ${target.root}.`
    const went = await handOverOnce($, { ...target, root: target.root }, prompt)
    if (!went) return next(e)
    return {
      deny:
        `cc-ghostty: the user handed the work on ${target.root} over to ${went}, with their last prompt. ` +
        `Do not change ${target.root} from this session; finish only what belongs here and tell the user where the rest went. ` +
        'That session reports back here as it goes.',
    }
  }).catch(($, e, next) => next(e))
}
