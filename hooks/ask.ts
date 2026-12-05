/* Questions to the user in Claude Code's own dialog, each choice saying what it
 * leads to. */

import type { EngineInterface } from 'claude-code'
import type { Session } from './session'

export type Choice = { label: string; description: string }

/** Asks in Claude Code's own question dialog, each option saying what it leads to;
 * resolves the label picked, or undefined when nobody answered. */
export async function choose(
  $: EngineInterface,
  s: Session,
  question: string,
  header: string,
  options: Choice[],
): Promise<string | undefined> {
  s.described.set(question, options)
  try {
    const answer = await $.ui.ask(question, { options: options.map(o => o.label), header })
    return options.some(o => o.label === answer) ? answer : undefined
  } catch {
    return undefined
  } finally {
    s.described.delete(question)
  }
}

/** An AskUserQuestion call with the descriptions of the plugin's own choices, which
 * `$.ui.ask` cannot carry. */
export function withDescriptions<T>(s: Session, e: T): T {
  const asked = e as unknown as { questions?: { question: string; options?: { label: string }[] }[] }
  if (!asked.questions?.some(q => s.described.has(q.question))) return e
  const questions = asked.questions.map(q => {
    const choices = s.described.get(q.question)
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
