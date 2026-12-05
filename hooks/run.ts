/* Commands that keep running, are watched or need a human, run in a Ghostty pane or
 * tab: the run_in_terminal tool, and the Bash guard offering the same. */

import type { EngineInterface } from 'claude-code'
import { choose } from './ask'
import { cli, insideGhostty, resolvePath } from './cli'
import type { Options, RunTarget } from './options'
import { RUN_TARGETS } from './options'
import type { Session } from './session'
import { watched } from './watched'

const RUN_TOOL_NAME = 'run_in_terminal'
export const RUN_TOOL = 'mcp__ghostty__run_in_terminal'
const PANE_RIGHT = 'Pane on the right'
const PANE_BELOW = 'Pane below'
const RUN_NEW_TAB = 'New tab'
const RUN_HERE = 'Run it here'

const RUN_DESCRIPTION = [
  'Run, in a Ghostty pane or tab, a command that keeps running (a dev server, a watcher, `tail -f`, logs), that the user will want to watch (a long build, a deploy), or that needs a human (a login, a password, a prompt, an interactive tool).',
  'Call it instead of Bash for such commands. Without `where`, it asks the user whether to run it in a pane on the right, a pane below, a new tab, or here; follow its answer.',
  'Claude Code asks the user before it starts when it would ask before running the same command with Bash, and refuses it when it would refuse it with Bash.',
  "A command run in a pane or tab is the user's: you cannot read its output, so do not wait for it; ask the user when you need its result.",
].join(' ')

const PANE_SIDES = { right: 'on the right', down: 'below', left: 'on the left', up: 'above' }

/** Where the command runs: the option's choice, else the user's. */
async function pickRunTarget($: EngineInterface, s: Session, o: Options, command: string): Promise<RunTarget> {
  if (o.runTarget !== 'ask') return o.runTarget
  const choice = await choose($, s, `Where should \`${command}\` run?`, 'Command', [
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
export async function commandVerdict($: EngineInterface, command: string): Promise<Verdict> {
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
  s: Session,
  o: Options,
  command: string,
  name?: string,
  directory?: string,
  where?: RunTarget,
): Promise<string | undefined> {
  const target = where && where !== 'ask' ? where : await pickRunTarget($, s, o, command)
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

export async function registerRunTool($: EngineInterface): Promise<void> {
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

export type RunInput = { command: string; name?: string; directory?: string; where?: unknown }

/** The run_in_terminal tool, served once Claude Code allowed the command: what
 * Claude is told of where it went. */
export async function serveRunInTerminal($: EngineInterface, s: Session, o: Options, input: RunInput): Promise<string> {
  const where = RUN_TARGETS.find(t => t === input.where)
  if (!(await insideGhostty($))) return 'This session does not run in Ghostty: run the command with Bash.'
  const went = await runInTerminal($, s, o, input.command, input.name, input.directory, where)
  if (!went) {
    s.runHere.add(input.command)
    return 'The user wants it run here, in this session: run it with Bash.'
  }
  return `Started in ${went}; the user watches it there. Do not run it again here, and do not wait for it.`
}

/** The Bash guard, once Bash's own permission check let the command run: why the
 * Bash call is denied once a pane or a tab runs its command, undefined to run it
 * here. */
export async function bashInTerminal(
  $: EngineInterface,
  s: Session,
  o: Options,
  command: unknown,
): Promise<string | undefined> {
  if (o.runTarget === 'here' || typeof command !== 'string' || s.runHere.has(command) || !watched(command, o.runRules)) {
    return undefined
  }
  if (!(await insideGhostty($)) || (await sandboxed($))) return undefined
  const went = await runInTerminal($, s, o, command)
  if (!went) {
    s.runHere.add(command)
    return undefined
  }
  return `cc-ghostty: the user started this command in ${went} and watches it there. Do not run it here, and do not wait for it.`
}
