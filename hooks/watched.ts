/* Whether a Bash command line starts something that keeps running, that the user
 * would watch or that needs a human: such a command is offered a pane or a tab.
 * Read from its text alone, like the cross-repository question's targets. */

import { basename } from './paths'
import { lex } from './shell'
import type { Token, Word } from './shell'

/** The `run_commands_also` and `run_commands_never` options: each entry the first
 * words of a command (`make dev`, `ssh`). */
export type WatchRules = { also: readonly string[]; never: readonly string[] }

type Rule = (args: readonly string[]) => boolean

const ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*=/
const KEYWORDS = new Set(['!', '{', 'then', 'do', 'else', 'elif', 'if', 'while', 'until', 'command', 'builtin'])

/** Programs that run the command after them, with their options taking a value. */
const WRAPPERS = new Map<string, readonly string[]>([
  ['env', ['-u', '--unset', '-C', '--chdir', '-S', '--split-string']],
  ['sudo', ['-u', '--user', '-g', '--group', '-C', '--close-from', '-D', '--chdir', '-h', '--host', '-p', '--prompt', '-r', '--role', '-t', '--type', '-T', '--command-timeout', '-U', '--other-user']],
  ['time', ['-f', '--format', '-o', '--output']],
  ['exec', ['-a']],
  ['nohup', []],
  ['npx', ['-p', '--package', '-c', '--call']],
  ['bunx', ['-p', '--package']],
])

/** Programs that run the command after one of their subcommands, likewise. */
const RUNNERS = new Map<string, Map<string, readonly string[]>>([
  ['uv', new Map([['run', ['--with', '--with-editable', '--with-requirements', '-p', '--python', '--directory', '--project', '--package', '--env-file', '--extra', '--group', '--only-group', '--no-group', '--index', '--default-index', '--index-url', '--extra-index-url', '-f', '--find-links', '-C', '--config-setting', '--config-file', '--cache-dir']]])],
  ['poetry', new Map([['run', ['-C', '--directory', '-P', '--project']]])],
  ['pnpm', new Map([['exec', ['-C', '--dir', '-F', '--filter']], ['dlx', ['--package']]])],
])

/** Each pipeline of the command line, as the words of its commands; a substitution's
 * commands make pipelines of their own. */
function pipelines(tokens: readonly Token[], out: Word[][][]): Word[][][] {
  let pipeline: Word[][] = []
  let words: Word[] = []
  const endCommand = () => {
    if (words.length) pipeline.push(words)
    words = []
  }
  const endPipeline = () => {
    endCommand()
    if (pipeline.length) out.push(pipeline)
    pipeline = []
  }
  for (let k = 0; k < tokens.length; k++) {
    const token = tokens[k]
    if (token === undefined) break
    if (token.kind === 'op') {
      if (token.op === '|') endCommand()
      else endPipeline()
    } else if (token.kind === 'redirect') {
      const target = tokens[k + 1]
      if (target?.kind !== 'word') continue
      k++
      for (const sub of target.subs) pipelines(sub, out)
    } else {
      for (const sub of token.subs) pipelines(sub, out)
      words.push(token)
    }
  }
  endPipeline()
  return out
}

/** Past the options from `k`, `valued` naming those that take the next word. */
function pastOptions(words: readonly Word[], k: number, valued: readonly string[]): number {
  for (; k < words.length; k++) {
    const text = words[k]?.text ?? ''
    if (text === '--') return k + 1
    if (!text.startsWith('-') || text === '-') return k
    if (valued.includes(text)) k++
  }
  return k
}

/** The command a simple command runs, its program by its basename, past assignments,
 * keywords and wrappers (`env`, `sudo`, `uv run`, `npx`…); undefined when its
 * program is an expansion or there is none. */
function commandOf(words: readonly Word[]): string[] | undefined {
  let k = 0
  for (;;) {
    const word = words[k]
    if (word === undefined || word.dynamic) return undefined
    if (ASSIGNMENT.test(word.text) || KEYWORDS.has(word.text)) {
      k++
      continue
    }
    const name = basename(word.text)
    const runner = RUNNERS.get(name)?.get(words[k + 1]?.text ?? '')
    const valued = runner ?? WRAPPERS.get(name)
    if (valued === undefined) return [name, ...words.slice(k + 1).map(w => w.text)]
    k = pastOptions(words, k + (runner ? 2 : 1), valued)
  }
}

/** The words of `args` that are no options, `valued` naming those that take the
 * next word. */
function operands(args: readonly string[], valued: readonly string[] = []): string[] {
  const found: string[] = []
  for (let k = 0; k < args.length; k++) {
    const arg = args[k] ?? ''
    if (arg === '--') {
      found.push(...args.slice(k + 1))
      break
    }
    if (arg.startsWith('-') && arg !== '-') {
      if (valued.includes(arg)) k++
      continue
    }
    found.push(arg)
  }
  return found
}

/** Whether `args` hold one of the `long` options (`--follow`, `--follow=name`), or
 * one of the `short` letters in a cluster (`-fn`) before a letter taking a value
 * (`valued`): `-n100f` is `-n 100f`. */
function hasOption(args: readonly string[], long: readonly string[], short = '', valued = ''): boolean {
  return args.some(arg => {
    if (arg.startsWith('--')) return long.some(l => arg === l || arg.startsWith(`${l}=`))
    if (!arg.startsWith('-')) return false
    for (const letter of arg.slice(1)) {
      if (short.includes(letter)) return true
      if (valued.includes(letter)) return false
    }
    return false
  })
}

const OFF = new Set(['false', '0', 'no'])
const WATCH_OPTION = /^--watch(?:All)?(?:=(.*))?$/

/** Whether `args` turn a watch mode on: `--watch` or `--watchAll`, unless valued
 * `false`, `0` or `no` (`--watch=false`, `--watch false`). */
function watching(args: readonly string[]): boolean {
  return args.some((arg, k) => {
    const option = WATCH_OPTION.exec(arg)
    return option !== null && !OFF.has((option[1] ?? args[k + 1] ?? '').toLowerCase())
  })
}

/** Programs handing the words after a bare `--` to the command they run; to any
 * other program these words are operands, never options. */
const FORWARDERS = new Set(['npm', 'pnpm', 'yarn', 'bun', 'cargo', 'nx', 'turbo', 'task'])

/** Programs whose words are text to find, print or record: a `--watch` among them
 * is no option. */
const TEXT_PROGRAMS = new Set(['grep', 'egrep', 'fgrep', 'rg', 'ag', 'ack', 'echo', 'printf', 'git'])

/** The words of `args` the program `name` may read as its options. */
function optionWords(name: string, args: readonly string[]): readonly string[] {
  const end = args.indexOf('--')
  return end < 0 || FORWARDERS.has(name) ? args : args.slice(0, end)
}

/** Scripts and make targets that start a server or a watcher, compared whole:
 * `dev:build` is none. */
const SCRIPTS = new Set(['dev', 'start', 'serve', 'watch'])
const PACKAGE_MANAGER_VALUED = ['--prefix', '-C', '--dir', '--cwd', '-w', '--workspace', '-F', '--filter']

/** A login that reads its secret from a file or the environment needs nobody. */
const unattended = (args: readonly string[]) =>
  hasOption(args, ['--password-stdin', '--with-token', '--service-principal', '--identity', '--cred-file'])

function packageScript(args: readonly string[]): boolean {
  const [first = '', second = ''] = operands(args, PACKAGE_MANAGER_VALUED)
  return SCRIPTS.has(first === 'run' || first === 'run-script' ? second : first)
}

const npm: Rule = args => {
  const [first = ''] = operands(args, PACKAGE_MANAGER_VALUED)
  return packageScript(args) || ((first === 'login' || first === 'adduser') && !unattended(args))
}

const COMPOSE_VALUED = ['-f', '--file', '-p', '--project-name', '--profile', '--env-file', '--project-directory', '--ansi', '--parallel', '--progress']

const compose: Rule = args => {
  const [sub = ''] = operands(args, COMPOSE_VALUED)
  if (sub === 'up') return !hasOption(args, ['--detach', '--wait'], 'd')
  if (sub === 'logs') return hasOption(args, ['--follow'], 'f')
  return sub === 'watch'
}

const DOCKER_VALUED = ['-H', '--host', '-c', '--context', '--config', '-l', '--log-level']

const docker: Rule = args => {
  const [sub = ''] = operands(args, DOCKER_VALUED)
  const rest = args.slice(args.indexOf(sub) + 1)
  if (sub === 'compose') return compose(rest)
  if (sub === 'logs') return hasOption(rest, ['--follow'], 'f', 'n')
  return sub === 'login' && !unattended(rest)
}

const SSH_VALUED = ['-B', '-b', '-c', '-D', '-E', '-e', '-F', '-I', '-i', '-J', '-L', '-l', '-m', '-O', '-o', '-p', '-Q', '-R', '-S', '-W', '-w']

/** `-m module`: the module run as a program. */
const python: Rule = args => {
  const module = args.indexOf('-m')
  if (module >= 0) {
    const [name = '', ...rest] = args.slice(module + 1)
    return name === 'http.server' || (RULES.get(name)?.(rest) ?? false)
  }
  if (args.includes('-c')) return false
  const [script = '', sub] = operands(args, ['-W', '-X'])
  return basename(script) === 'manage.py' && sub === 'runserver'
}

const first = (args: readonly string[], valued: readonly string[] = []) => operands(args, valued)[0] ?? ''
const firstTwo = (args: readonly string[]) => operands(args).slice(0, 2).join(' ')

const RULES = new Map<string, Rule>([
  ['npm', npm],
  ['pnpm', packageScript],
  ['yarn', packageScript],
  ['bun', packageScript],
  ['vite', args => !args.some(a => a === 'build' || a === 'optimize')],
  ['nodemon', () => true],
  ['next', args => ['dev', 'start'].includes(first(args))],
  ['ng', args => ['serve', 's'].includes(first(args))],
  ['docker', docker],
  ['docker-compose', compose],
  ['tail', args => hasOption(args, ['--follow'], 'fF', 'ncs')],
  ['journalctl', args => hasOption(args, ['--follow'], 'f', 'bDMnopSUu')],
  ['kubectl', args => {
    const sub = first(args, ['-n', '--namespace', '--context', '--kubeconfig', '--cluster', '--user', '-s', '--server'])
    return sub === 'port-forward' || (sub === 'logs' && hasOption(args, ['--follow'], 'f', 'clnp'))
  }],
  ['watch', () => true],
  ['ssh', args => operands(args, SSH_VALUED).length === 1],
  ['gh', args => firstTwo(args) === 'auth login' && !unattended(args)],
  ['gcloud', args => firstTwo(args) === 'auth login' && !unattended(args)],
  ['az', args => first(args) === 'login' && !unattended(args)],
  ['aws', args => firstTwo(args) === 'sso login'],
  ['uvicorn', () => true],
  ['gunicorn', () => true],
  ['flask', args => first(args, ['-A', '--app', '-e', '--env-file']) === 'run'],
  ['rails', args => ['s', 'server'].includes(first(args))],
  ['python', python],
  ['django-admin', args => first(args) === 'runserver'],
  ['make', args => SCRIPTS.has(first(args, ['-C', '--directory', '-f', '--file', '--makefile', '-I', '--include-dir', '-o', '-W']))],
  ['tsc', args => hasOption(args, [], 'w')],
])

/** A program that ends once it has what it wants, cutting short what pipes into it. */
function ends(command: readonly string[]): boolean {
  const [name = '', ...args] = command
  if (name === 'head') return true
  const grep = name === 'grep' || name === 'egrep' || name === 'fgrep' || name === 'rg'
  return grep && hasOption(args, ['--max-count', '--quiet', '--silent'], 'mq', 'efABCdD')
}

const startsWith = (command: readonly string[], entry: string) => {
  const words = entry.trim().split(/\s+/)
  words[0] = basename(words[0] ?? '')
  return words.every((word, i) => word !== '' && command[i] === word)
}

function watchedSimple(command: readonly string[], then: readonly (readonly string[])[], rules: WatchRules): boolean {
  if (rules.never.some(entry => startsWith(command, entry))) return false
  if (rules.also.some(entry => startsWith(command, entry))) return true
  const [name = '', ...args] = command
  if (hasOption(args, ['--help', '--version']) || then.some(ends)) return false
  const program = /^python[0-9.]*$/.test(name) ? 'python' : name
  if (RULES.get(program)?.(args)) return true
  return !TEXT_PROGRAMS.has(name) && watching(optionWords(name, args))
}

/** Whether a command line runs a command that keeps running, is watched or needs a
 * human. `rules.never` wins over `rules.also`, which wins over what cc-ghostty knows. */
export function watched(command: string, rules: WatchRules = { also: [], never: [] }): boolean {
  let lines: Word[][][]
  try {
    lines = pipelines(lex(command, 0, false).tokens, [])
  } catch {
    return false
  }
  return lines.some(pipeline => {
    const commands = pipeline.map(commandOf)
    return commands.some((cmd, i) => {
      if (cmd === undefined) return false
      const then = commands.slice(i + 1).filter((c): c is string[] => c !== undefined)
      return watchedSimple(cmd, then, rules)
    })
  })
}
