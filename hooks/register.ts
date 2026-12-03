import type { EngineInterface, Register, RenderElement } from 'claude-code'

type TabSession = {
  session_id: string
  cwd: string
  name: string | null
  account: string | null
  ghostty_surface_id: string | null
}

type Route = { root: string | null; sessions: TabSession[] }

const TOOL_NAME = 'hand_over'
const TOOL = 'mcp__ghostty__hand_over'
const EXISTING_TAB = 'Send to an open tab'
const NEW_TAB = 'Open a new tab'
const STAY = 'Keep working here'

const RUN_TOOL_NAME = 'run_in_terminal'
const RUN_TOOL = 'mcp__ghostty__run_in_terminal'
const PANE_RIGHT = 'Pane on the right'
const PANE_BELOW = 'Pane below'
const RUN_NEW_TAB = 'New tab'
const RUN_HERE = 'Run it here'

const RUN_GUIDANCE = [
  '# Commands to watch or answer (cc-ghostty)',
  `Before running a command that keeps running (a dev server, a watcher, \`tail -f\`, logs), that the user will want to watch (a long build, a deploy), or that needs a human (a login, a password, a prompt, an interactive tool), call the ${RUN_TOOL} tool with it instead of Bash.`,
  'The tool asks the user whether to run it in a Ghostty pane on the right, a pane below, a new tab, or here; follow its answer.',
  'A command run in a pane or tab is the user\'s: you cannot read its output, so do not wait for it; ask the user when you need its result.',
].join('\n')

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

const GUIDANCE = (root: string) =>
  [
    '# Work in other repositories (cc-ghostty)',
    `This session belongs to ${root}.`,
    `When the user asks you to change code or run a task in another repository, call the ${TOOL} tool with that repository's path and a self-contained prompt for the session that will do it, instead of doing it here.`,
    'The tool asks the user whether to send the task to a Claude tab already open on that repository, open a new tab, or keep working here; follow its answer.',
    'Reading another repository for reference does not need it.',
  ].join('\n')

const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? path

const joinPath = (base: string, path: string) =>
  path.startsWith('/') ? path : `${base.replace(/\/+$/, '')}/${path}`

const unquote = (word: string) => word.replace(/^(['"])(.*)\1$/, '$2')

const BASH_TARGET = /(?:^|&&|;|\|\||\()\s*(?:cd\s+|git\s+-C\s+|pushd\s+)(\S+)/

function bashTarget(command: string): string | undefined {
  const word = BASH_TARGET.exec(command)?.[1]
  return word ? unquote(word) : undefined
}

function toolTarget(e: { tool: string } & Record<string, unknown>): string | undefined {
  if (e.tool === 'Bash' && typeof e.command === 'string') return bashTarget(e.command)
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
const keptHere = new Set<string>()

async function cli($: EngineInterface, args: string[]): Promise<string> {
  const ran = await $.process.run(['python3', `${$.plugin.root}/bin/cc-ghostty`, ...args], {
    timeoutMs: 15_000,
  })
  if (ran.exitCode !== 0) throw new Error(ran.stderr.trim() || `cc-ghostty ${args[0]} failed`)
  return ran.stdout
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

/** Asks where the task goes; resolves where it went, or undefined to keep it here. */
async function handOver(
  $: EngineInterface,
  target: Route & { root: string },
  prompt: string,
): Promise<string | undefined> {
  const here = await currentRoot($)
  const options = target.sessions.length ? [EXISTING_TAB, NEW_TAB, STAY] : [NEW_TAB, STAY]
  const choice = await $.ui.ask(
    `This is work on ${basename(target.root)}, outside ${basename(here ?? '')}. Where should it run?`,
    { options, header: 'cc-ghostty' },
  )
  if (choice === NEW_TAB) {
    await cli($, ['open-tab', target.root, '--prompt', prompt])
    return `a new Ghostty tab on ${target.root}`
  }
  if (choice !== EXISTING_TAB) return undefined

  const sessions = target.sessions.slice(0, 4)
  const labels = tabLabels(sessions)
  const picked =
    sessions.length === 1
      ? sessions[0]
      : sessions[labels.indexOf(await $.ui.ask('Which tab?', { options: labels, header: 'cc-ghostty' }))]
  if (!picked) return undefined

  const from = here ? ` from the Claude session on ${here}` : ''
  await $.session.send({
    to: { sessionId: picked.session_id },
    text: `Task handed over${from}:\n\n${prompt}`,
  })
  if (picked.ghostty_surface_id) {
    await cli($, ['focus', picked.session_id]).catch(() => undefined)
  }
  return `the open Claude tab "${labels[sessions.indexOf(picked)]}" on ${target.root}`
}

async function insideGhostty($: EngineInterface): Promise<boolean> {
  return Boolean(await $.env.get('GHOSTTY_SURFACE_ID'))
}

/** Asks where the command runs; resolves where it went, or undefined to run it here. */
async function runInTerminal(
  $: EngineInterface,
  command: string,
  name?: string,
  directory?: string,
): Promise<string | undefined> {
  const choice = await $.ui.ask(`Where should this command run?\n${command}`, {
    options: [PANE_RIGHT, PANE_BELOW, RUN_NEW_TAB, RUN_HERE],
    header: 'cc-ghostty',
  })
  const dir = directory ? await resolvePath($, directory) : await $.session.cwd()
  const named = name ? ['--name', name] : []
  if (choice === PANE_RIGHT || choice === PANE_BELOW) {
    const side = choice === PANE_RIGHT ? 'right' : 'down'
    await cli($, ['split', side, dir, '--run', command, ...named])
    return `a Ghostty pane ${choice === PANE_RIGHT ? 'on the right' : 'below'}`
  }
  if (choice === RUN_NEW_TAB) {
    await cli($, ['open-tab', dir, '--run', command, ...named])
    return 'a new Ghostty tab'
  }
  return undefined
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    // Named as early as possible: the name is worked out while the session starts,
    // and `/rename` runs the moment the session takes commands.
    if (e.isInteractive) {
      const naming = suggestedName($).catch(() => '')
      $.clock.after(0, () => void rename($, naming))
    }
    await $.tool.register({
      name: TOOL_NAME,
      description:
        'Hand a task about another repository over to a Claude session in a Ghostty tab ' +
        '(an open one on that repository, or a new one), after asking the user. ' +
        'Use it instead of changing another repository from this session.',
      inputSchema: {
        type: 'object',
        properties: {
          repo_path: { type: 'string', description: 'Absolute path inside the target repository.' },
          prompt: {
            type: 'string',
            description: 'Self-contained instructions for the session that will do the work.',
          },
        },
        required: ['repo_path', 'prompt'],
      },
      isDeferred: false,
    })
    await $.tool.register({
      name: RUN_TOOL_NAME,
      description:
        'Run a command that keeps running, that the user will want to watch, or that ' +
        'needs a human (a dev server, logs, a login, an interactive tool) in a Ghostty ' +
        'pane or tab, after asking the user where. Use it instead of Bash for such commands.',
      inputSchema: {
        type: 'object',
        properties: {
          command: { type: 'string', description: 'The shell command to run.' },
          name: { type: 'string', description: 'A short name for its tab or pane (default: the command).' },
          directory: { type: 'string', description: 'Where it runs (default: the current directory).' },
        },
        required: ['command'],
      },
      isDeferred: false,
    })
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
    if (!e.command && !e.isMeta) lastPrompt = e.text
    return next(e)
  })

  on('prompt.compose', async ($, e, next) => {
    const composed = await next(e)
    const root = await currentRoot($).catch(() => null)
    const ghostty = await insideGhostty($).catch(() => false)
    const sections = [...composed.sections]
    if (root) sections.push({ id: 'ghostty:hand-over', text: GUIDANCE(root), scope: 'session' as const })
    if (ghostty) sections.push({ id: 'ghostty:run', text: RUN_GUIDANCE, scope: 'session' as const })
    return { sections }
  })

  on('tool.call', { tool: TOOL }, async ($, e) => {
    const input = e as unknown as { repo_path: string; prompt: string }
    const target = await route($, await resolvePath($, input.repo_path))
    if (!target.root) return { result: `${input.repo_path} is not inside a git repository.` }
    const went = await handOver($, { ...target, root: target.root }, input.prompt)
    if (!went) {
      keptHere.add(target.root)
      return { result: 'The user wants this done here, in this session. Go ahead with it.' }
    }
    return { result: `Handed over to ${went}. Do not do that work here.` }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'cc-ghostty: the hand-over failed; ask the user how to proceed.' },
  )

  on('tool.call', { tool: RUN_TOOL }, async ($, e) => {
    const input = e as unknown as { command: string; name?: string; directory?: string }
    if (!(await insideGhostty($))) {
      return { result: 'This session does not run in Ghostty: run the command with Bash.' }
    }
    const went = await runInTerminal($, input.command, input.name, input.directory)
    if (!went) {
      runHere.add(input.command)
      return { result: 'The user wants it run here, in this session: run it with Bash.' }
    }
    return {
      result: `Started in ${went}; the user watches it there. Do not run it again here, and do not wait for it.`,
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'cc-ghostty: could not open a pane or tab; ask the user how to proceed.' },
  )

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    if (e.agentId !== undefined) return next(e)
    const command = (e as unknown as { command?: unknown }).command
    if (typeof command !== 'string' || runHere.has(command) || !WATCHED_COMMAND.test(unquoted(command))) {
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
    if (!target.root || target.root === here || keptHere.has(target.root)) return next(e)

    const prompt = lastPrompt ?? `Continue this in ${target.root}.`
    const went = await handOver($, { ...target, root: target.root }, prompt)
    if (!went) {
      keptHere.add(target.root)
      return next(e)
    }
    return {
      deny:
        `cc-ghostty: the user handed the work on ${target.root} over to ${went}, with their last prompt. ` +
        `Do not change ${target.root} from this session; finish only what belongs here and tell the user where the rest went.`,
    }
  }).catch(($, e, next) => next(e))
}
