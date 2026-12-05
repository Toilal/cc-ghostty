/* A Bash command line split into words and operators as the shell reads it, from its
 * text alone: quotes removed, heredoc bodies and comments dropped, substitutions
 * kept apart. */

/** A word as the shell would pass it, its quotes removed; `dynamic` when it holds an
 * expansion (`$x`, a backtick, `$(…)`), whose value the text does not give. `subs`:
 * the command lists of its substitutions, run in subshells. */
export type Word = { text: string; dynamic: boolean; subs: Token[][] }

export type Token =
  | ({ kind: 'word' } & Word)
  | { kind: 'op'; op: string }
  | { kind: 'redirect'; op: string }

const SPECIAL_PARAMETER = /[A-Za-z_0-9?@*#$!-]/

export type Lexed = { tokens: Token[]; end: number }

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
