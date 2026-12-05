/* The places a Bash command line writes, read from its text alone, for the
 * cross-repository question: a courtesy before Claude changes another repository,
 * not a boundary. What runs out of sight stays unseen: `eval`, `bash -c`, scripts,
 * variables, a `cd` made by an earlier call. */

/** A word as the shell would pass it, its quotes removed; `dynamic` when it holds an
 * expansion (`$x`, a backtick, `$(…)`), whose value the text does not give. `subs`:
 * the command lists of its substitutions, run in subshells. */
export type Word = { text: string; dynamic: boolean; subs: Token[][] }

export type Token =
  | ({ kind: 'word' } & Word)
  | { kind: 'op'; op: string }
  | { kind: 'redirect'; op: string }

const SEPARATORS = new Set(['&&', '||', ';', '|', '&', '\n'])
const WRITING_REDIRECTS = new Set(['>', '>>', '>|', '&>', '&>>', '<>'])
const NAME_CHAR = /[A-Za-z0-9_]/
const SPECIAL_PARAMETER = /[A-Za-z_0-9?@*#$!-]/

type Lexed = { tokens: Token[]; end: number }

/** Splits `src` from `start` into words and operators, up to its end or, `inside` a
 * substitution, the `)` that closes it. */
export function lex(src: string, start: number, inside: boolean): Lexed {
  const tokens: Token[] = []
  let i = start
  let text = ''
  let inWord = false
  let quoted = false
  let dynamic = false
  let subs: Token[][] = []
  let depth = 0
  let heredocNext: boolean | null = null
  const heredocs: { delimiter: string; stripTabs: boolean }[] = []

  const flush = () => {
    if (!inWord) return
    if (heredocNext !== null) {
      heredocs.push({ delimiter: text, stripTabs: heredocNext })
      heredocNext = null
    }
    tokens.push({ kind: 'word', text, dynamic, subs })
    text = ''
    inWord = quoted = dynamic = false
    subs = []
  }
  const op = (value: string, length: number) => {
    flush()
    tokens.push({ kind: 'op', op: value })
    i += length
  }
  /** A `$(…)`, `<(…)` or `>(…)` from `i`, `skip` characters long before its list. */
  const substitution = (skip: number) => {
    const inner = lex(src, i + skip, true)
    subs.push(inner.tokens)
    inWord = dynamic = true
    i = inner.end + 1
  }
  /** Past the parenthesis or brace closing the one at `i`. */
  const skipBalanced = (open: string, close: string) => {
    let level = 0
    for (; i < src.length; i++) {
      if (src[i] === open) level++
      else if (src[i] === close && --level === 0) break
    }
    i++
  }
  const skipHeredocs = () => {
    for (const { delimiter, stripTabs } of heredocs.splice(0)) {
      while (i < src.length) {
        const eol = src.indexOf('\n', i)
        const lineEnd = eol < 0 ? src.length : eol
        const line = src.slice(i, lineEnd)
        i = lineEnd + 1
        if ((stripTabs ? line.replace(/^\t+/, '') : line) === delimiter) break
      }
    }
  }

  while (i < src.length) {
    const c = src[i] ?? ''
    const next = src[i + 1] ?? ''
    if (c === '\\') {
      if (next === '\n') i += 2
      else {
        if (next) text += next
        inWord = true
        i += 2
      }
    } else if (c === "'") {
      const close = src.indexOf("'", i + 1)
      const end = close < 0 ? src.length : close
      text += src.slice(i + 1, end)
      inWord = quoted = true
      i = end + 1
    } else if (c === '"') {
      inWord = quoted = true
      i++
      while (i < src.length && src[i] !== '"') {
        const d = src[i] ?? ''
        if (d === '\\' && '"\\$`\n'.includes(src[i + 1] ?? 'x')) {
          text += src[i + 1]
          i += 2
          continue
        }
        if (d === '$' || d === '`') dynamic = true
        text += d
        i++
      }
      i++
    } else if (c === '`') {
      const close = src.indexOf('`', i + 1)
      inWord = dynamic = true
      i = close < 0 ? src.length : close + 1
    } else if (c === '$') {
      inWord = true
      if (next === '(' && src[i + 2] === '(') {
        dynamic = true
        i++
        skipBalanced('(', ')')
      } else if (next === '(') substitution(2)
      else if (next === '{') {
        dynamic = true
        i++
        skipBalanced('{', '}')
      } else if (next === "'") {
        i++
      } else {
        if (SPECIAL_PARAMETER.test(next)) dynamic = true
        text += c
        i++
      }
    } else if ((c === '<' || c === '>') && next === '(') {
      substitution(2)
    } else if (c === '#' && !inWord) {
      while (i < src.length && src[i] !== '\n') i++
    } else if (c === ' ' || c === '\t' || c === '\r') {
      flush()
      i++
    } else if (c === '\n') {
      op('\n', 1)
      skipHeredocs()
    } else if (c === ';') {
      op(';', next === ';' ? 2 : 1)
    } else if (c === '&') {
      if (next === '&') op('&&', 2)
      else if (next === '>') {
        flush()
        const value = src[i + 2] === '>' ? '&>>' : '&>'
        tokens.push({ kind: 'redirect', op: value })
        i += value.length
      } else op('&', 1)
    } else if (c === '|') {
      op(next === '|' ? '||' : '|', next === '|' || next === '&' ? 2 : 1)
    } else if (c === '(') {
      depth++
      op('(', 1)
    } else if (c === ')') {
      if (inside && depth === 0) {
        flush()
        return { tokens, end: i }
      }
      depth--
      op(')', 1)
    } else if (c === '<' || c === '>') {
      // `2>file`: the digits name a descriptor, not a word.
      if (inWord && !quoted && !dynamic && /^\d+$/.test(text)) {
        text = ''
        inWord = false
      }
      flush()
      const value =
        ['<<<', '<<-', '>>', '>|', '>&', '<<', '<&', '<>'].find(o => src.startsWith(o, i)) ?? c
      if (value === '<<' || value === '<<-') heredocNext = value === '<<-'
      tokens.push({ kind: 'redirect', op: value === '<<-' ? '<<' : value })
      i += value.length
    } else {
      text += c
      inWord = true
      i++
    }
  }
  flush()
  return { tokens, end: src.length }
}

/** Where commands run: a path as written, `.` the starting directory, null once a
 * `cd` went where the text does not say. */
type Place = string | null
type Context = { cwd: Place; previous: Place; stack: Place[] }

const copy = (ctx: Context): Context => ({ ...ctx, stack: [...ctx.stack] })

/** `path` from `from`, as written: absolute and home paths as they are. */
function placeOf(from: Place, path: string): Place {
  if (path.startsWith('/') || path === '~' || path.startsWith('~/')) return path
  if (from === null) return null
  if (path === '.' || path === './') return from
  return from === '.' ? path : `${from}/${path}`
}

/** The words of a command that are no options, `values` the options taking the
 * next word; each with the option values met (`--prefix=x` or `--prefix x`). */
function operands(args: readonly Word[], values: readonly string[] = []): { operands: Word[]; options: Map<string, Word> } {
  const found: Word[] = []
  const options = new Map<string, Word>()
  for (let k = 0; k < args.length; k++) {
    const arg = args[k]
    if (arg === undefined) continue
    if (arg.text === '--' && !arg.dynamic) {
      found.push(...args.slice(k + 1))
      break
    }
    if (arg.text.startsWith('-') && arg.text !== '-') {
      const eq = arg.text.indexOf('=')
      const name = eq > 0 ? arg.text.slice(0, eq) : arg.text
      if (!values.includes(name)) continue
      if (eq > 0) options.set(name, { ...arg, text: arg.text.slice(eq + 1) })
      else {
        const value = args[k + 1]
        if (value !== undefined) options.set(name, value)
        k++
      }
      continue
    }
    found.push(arg)
  }
  return { operands: found, options }
}

const GIT_WRITES = new Set([
  'commit', 'push', 'pull', 'merge', 'rebase', 'reset', 'checkout', 'switch', 'restore', 'add', 'rm', 'mv',
  'cherry-pick', 'revert', 'apply', 'am', 'clean', 'init', 'submodule',
])
const GIT_GLOBAL_VALUES = ['-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path', '--config-env']
const TAG_LISTING = /^(?:-l|--list|-v|--verify|-n\d*|--(?:no-)?contains|--(?:no-)?merged|--points-at)(?:=|$)/
const BRANCH_WRITING = /^(?:-[dDmMcCfu]|--delete|--move|--copy|--force|--set-upstream-to|--unset-upstream|--edit-description)(?:=|$)/
const BRANCH_LISTING = /^(?:-l|--list|-a|--all|-r|--remotes|-vv?|--show-current|--(?:no-)?contains|--(?:no-)?merged|--points-at|--sort|--format|--column)(?:=|$)/
const WORKTREE_WRITES = new Set(['add', 'remove', 'move', 'prune', 'repair', 'lock', 'unlock'])

function gitWrites(sub: string, rest: readonly string[]): boolean {
  const positional = rest.some(a => !a.startsWith('-'))
  switch (sub) {
    case 'stash':
      return rest[0] !== 'list' && rest[0] !== 'show'
    case 'tag':
      return !rest.some(a => TAG_LISTING.test(a)) && (positional || rest.some(a => a === '-d' || a === '--delete'))
    case 'branch':
      return rest.some(a => BRANCH_WRITING.test(a)) || (positional && !rest.some(a => BRANCH_LISTING.test(a)))
    case 'worktree':
      return WORKTREE_WRITES.has(rest[0] ?? '')
    default:
      return GIT_WRITES.has(sub)
  }
}

/** Where git works: its `-C` directories, each from the one before. */
function git(ctx: Context, args: readonly Word[], out: Place[]): void {
  let dir = '.'
  let k = 0
  for (; k < args.length; k++) {
    const arg = args[k]
    if (arg === undefined || !arg.text.startsWith('-')) break
    if (!GIT_GLOBAL_VALUES.includes(arg.text)) continue
    const value = args[++k]
    if (arg.text !== '-C' || value === undefined) continue
    if (value.dynamic) return
    dir = placeOf(dir, value.text) ?? dir
  }
  const sub = args[k]
  if (sub === undefined || sub.dynamic) return
  if (gitWrites(sub.text, args.slice(k + 1).map(a => a.text))) out.push(placeOf(ctx.cwd, dir))
}

/** Package managers and their kin: which subcommands write, and the options naming
 * the directory they work in. */
const PROJECT_TOOLS: Record<string, { writes: string[]; dirs: string[]; bare?: true }> = {
  npm: { writes: ['install', 'i', 'ci', 'add', 'remove', 'rm', 'uninstall', 'un', 'update', 'up', 'upgrade', 'version', 'publish', 'link', 'unlink', 'prune', 'dedupe'], dirs: ['--prefix', '-C'] },
  pnpm: { writes: ['install', 'i', 'add', 'remove', 'rm', 'uninstall', 'un', 'update', 'up', 'upgrade', 'version', 'publish', 'link', 'unlink', 'prune', 'dedupe'], dirs: ['-C', '--dir', '--prefix'] },
  yarn: { writes: ['install', 'add', 'remove', 'upgrade', 'up', 'version', 'publish', 'link', 'unlink', 'dedupe'], dirs: ['--cwd'], bare: true },
  bun: { writes: ['install', 'i', 'add', 'a', 'remove', 'rm', 'update', 'upgrade', 'publish', 'link', 'unlink'], dirs: ['--cwd'] },
  uv: { writes: ['add', 'remove', 'lock', 'sync', 'version'], dirs: ['--directory', '--project'] },
  pip: { writes: ['install', 'uninstall'], dirs: [] },
  pip3: { writes: ['install', 'uninstall'], dirs: [] },
  poetry: { writes: ['add', 'remove', 'lock', 'install', 'update'], dirs: ['-C', '--directory'] },
  cargo: { writes: ['add', 'remove', 'update', 'fix', 'fmt'], dirs: ['-C'] },
  go: { writes: ['get', 'mod', 'fmt'], dirs: ['-C'] },
  gh: { writes: ['pr', 'release'], dirs: [] },
}

const GH_WRITES = new Set(['create', 'merge'])

function projectTool(ctx: Context, name: string, args: readonly Word[], out: Place[]): boolean {
  const tool = PROJECT_TOOLS[name]
  if (tool === undefined) return false
  const { operands: words, options } = operands(args, tool.dirs)
  const [sub, second] = words.map(w => w.text)
  const writes =
    sub === undefined
      ? tool.bare === true
      : name === 'go' && sub === 'mod'
        ? second === 'tidy'
        : name === 'gh'
          ? GH_WRITES.has(second ?? '')
          : tool.writes.includes(sub)
  if (!writes) return false
  const dir = tool.dirs.map(d => options.get(d)).find(w => w !== undefined)
  if (dir?.dynamic) return true
  out.push(placeOf(ctx.cwd, dir?.text ?? '.'))
  return true
}

/** Formatters, writing the paths they are given or the directory they run in. */
function formatter(name: string, args: readonly Word[]): Word[] | undefined {
  const texts = args.map(a => a.text)
  const { operands: words } = operands(args)
  if (name === 'ruff') {
    const [sub, ...paths] = words
    return sub?.text === 'format' || texts.includes('--fix') ? paths : undefined
  }
  if (name === 'black') return words
  if (name === 'prettier') return texts.includes('--write') || texts.includes('-w') ? words : undefined
  if (name === 'eslint') return texts.includes('--fix') ? words : undefined
  if (name === 'gofmt') return texts.includes('-w') ? words : undefined
  return undefined
}

/** Commands writing the paths they are given, with the options taking a value. */
const PATH_COMMANDS: Record<string, string[]> = {
  rm: [],
  rmdir: [],
  mkdir: ['-m', '--mode'],
  touch: ['-d', '-t', '-r', '--date', '--reference'],
  tee: [],
  truncate: ['-s', '-r', '--size', '--reference'],
  chmod: ['--reference'],
  chown: ['--reference'],
  chgrp: ['--reference'],
  mv: ['-t', '-S', '--target-directory', '--suffix'],
  cp: ['-t', '-S', '--target-directory', '--suffix'],
  ln: ['-t', '-S', '--target-directory', '--suffix'],
}

function pathCommand(name: string, args: readonly Word[]): Word[] | undefined {
  const values = PATH_COMMANDS[name]
  if (values === undefined) return undefined
  const { operands: words, options } = operands(args, values)
  const target = options.get('-t') ?? options.get('--target-directory')
  switch (name) {
    case 'chmod':
    case 'chown':
    case 'chgrp':
      return options.has('--reference') ? words : words.slice(1)
    case 'mv':
      return target ? [...words, target] : words
    case 'cp':
    case 'ln': {
      if (target) return [target]
      const last = words[words.length - 1]
      if (name === 'ln' && words.length === 1) return [{ text: '.', dynamic: false, subs: [] }]
      return words.length > 1 && last ? [last] : []
    }
    default:
      return words
  }
}

/** `sed -i` and `perl -i`: the files they edit in place. */
function inPlace(name: string, args: readonly Word[]): Word[] | undefined {
  const script = name === 'sed' ? 'ef' : 'eE'
  const attached = name === 'sed' ? 'l' : 'MmIxdDCl0'
  let editing = false
  let scripted = false
  const files: Word[] = []
  for (let k = 0; k < args.length; k++) {
    const arg = args[k]
    if (arg === undefined) continue
    const t = arg.text
    if (t === '--') {
      files.push(...args.slice(k + 1))
      break
    }
    if (t.startsWith('--')) {
      if (t.startsWith('--in-place')) editing = true
      else if (/^--(?:expression|file)(?:=|$)/.test(t)) {
        scripted = true
        if (!t.includes('=')) k++
      } else if (t === '--line-length') k++
      continue
    }
    if (t.startsWith('-') && t.length > 1) {
      for (let j = 1; j < t.length; j++) {
        const flag = t[j] ?? ''
        if (flag === 'i') {
          editing = true
          break
        }
        if (script.includes(flag) || attached.includes(flag)) {
          if (script.includes(flag)) scripted = true
          if (j === t.length - 1 && (script.includes(flag) || name === 'sed')) k++
          break
        }
      }
      continue
    }
    files.push(arg)
  }
  if (!editing) return undefined
  return scripted ? files : files.slice(1)
}

/** Words before a command that leave its name to the next one. */
const PREFIXES = new Set(['sudo', 'command', 'builtin', 'exec', 'nohup', 'time', 'env', 'xargs', '!', '{', 'then', 'do', 'else', 'elif', 'if', 'while', 'until'])
const ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*=/

function simpleCommand(ctx: Context, words: readonly Word[], out: Place[]): void {
  let k = 0
  for (; k < words.length; k++) {
    const word = words[k]
    if (word === undefined) break
    const prefix = PREFIXES.has(word.text) && !word.dynamic
    const afterPrefix = k > 0 && PREFIXES.has(words[k - 1]?.text ?? '') && word.text.startsWith('-')
    if (!prefix && !afterPrefix && !ASSIGNMENT.test(word.text)) break
  }
  const head = words[k]
  if (head === undefined || head.dynamic) return
  const name = head.text.split('/').pop() ?? head.text
  const args = words.slice(k + 1)
  const add = (paths: readonly Word[]) => {
    for (const p of paths) if (!p.dynamic) out.push(placeOf(ctx.cwd, p.text))
  }

  if (name === 'cd' || name === 'pushd') {
    const target = args.find(a => !/^-[LPe@]+$/.test(a.text))
    const before = ctx.cwd
    if (name === 'pushd') ctx.stack.push(before)
    if (target === undefined) ctx.cwd = name === 'cd' ? '~' : ctx.cwd
    else if (target.dynamic) ctx.cwd = null
    else if (name === 'cd' && target.text === '-') ctx.cwd = ctx.previous
    else ctx.cwd = placeOf(before, target.text)
    ctx.previous = before
    return
  }
  if (name === 'popd') {
    ctx.previous = ctx.cwd
    if (ctx.stack.length) ctx.cwd = ctx.stack.pop() ?? null
    return
  }
  if (name === 'git') return git(ctx, args, out)
  if (projectTool(ctx, name, args, out)) return
  const paths = pathCommand(name, args) ?? (name === 'sed' || name === 'perl' ? inPlace(name, args) : undefined)
  if (paths) return add(paths)
  if (name === 'patch') {
    const { operands: files, options } = operands(args, ['-d', '--directory', '-i', '--input', '-o', '--output', '-p', '-B', '-r', '-z', '-D', '-F', '-V'])
    const dir = options.get('-d') ?? options.get('--directory')
    if (dir?.dynamic) return
    const from = placeOf(ctx.cwd, dir?.text ?? '.')
    const file = files[0]
    if (file === undefined) out.push(from)
    else if (!file.dynamic) out.push(placeOf(from, file.text))
    return
  }
  const formatted = formatter(name, args)
  if (formatted) return formatted.length ? add(formatted) : void out.push(ctx.cwd)
  if (args.some(a => a.text === '--fix' || a.text === '--write')) out.push(ctx.cwd)
}

/** Walks a command list from `k`, up to its end or, in a `subshell`, the `)`
 * closing it. */
function walk(ctx: Context, tokens: readonly Token[], k: number, out: Place[], subshell = false): number {
  while (k < tokens.length) {
    const token = tokens[k]
    if (token === undefined) break
    if (token.kind === 'op') {
      if (token.op === ')' && subshell) return k
      if (token.op === '(') {
        k = walk(copy(ctx), tokens, k + 1, out, true) + 1
        continue
      }
      k++
      continue
    }
    const words: Word[] = []
    for (; k < tokens.length; k++) {
      const t = tokens[k]
      if (t === undefined || (t.kind === 'op' && (SEPARATORS.has(t.op) || t.op === '(' || t.op === ')'))) break
      if (t.kind === 'redirect') {
        const target = tokens[k + 1]
        if (target?.kind !== 'word') continue
        k++
        for (const sub of target.subs) walk(copy(ctx), sub, 0, out)
        if (WRITING_REDIRECTS.has(t.op) && !target.dynamic && !target.text.startsWith('/dev/')) {
          out.push(placeOf(ctx.cwd, target.text))
        }
        continue
      }
      if (t.kind === 'word') {
        for (const sub of t.subs) walk(copy(ctx), sub, 0, out)
        words.push(t)
      }
    }
    simpleCommand(ctx, words, out)
  }
  return k
}

/** The places a command line writes, as written; `.` is the starting directory. */
export function bashTargets(command: string): string[] {
  const out: Place[] = []
  try {
    walk({ cwd: '.', previous: null, stack: [] }, lex(command, 0, false).tokens, 0, out)
  } catch {
    // What was read before the failure still stands.
  }
  return [...new Set(out.filter((p): p is string => p !== null))]
}
