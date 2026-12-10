// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asking the person. Some values only the person can give: a node's name, a
 * confirmation that names the node. A tool asks for them through MCP
 * elicitation when the client can show the person a form; otherwise the tool
 * refuses with a message telling the agent to ask the person and call again
 * with the value. Neither path lets the agent fill the value in itself.
 */

import { ToolInputError } from './shared.js'

/** One value to ask for: always a string, shown to the person with its title and description. */
export interface AskField {
  readonly title: string
  readonly description: string
  readonly maxLength?: number
}

export type Answer =
  | { readonly kind: 'answered'; readonly values: Record<string, string> }
  | { readonly kind: 'declined' }

/** The person behind the client, when the client can put a question to them. */
export interface Person {
  ask(
    message: string,
    fields: Readonly<Record<string, AskField>>
  ): Promise<Answer>
}

/** What one tool call has besides its arguments. */
export interface ToolCall {
  /** Absent when this client cannot ask the person (no elicitation, or a stateless transport). */
  readonly person?: Person
}

export const NO_PERSON: ToolCall = {}

/**
 * The values in `fields` that `given` does not already hold, from the person.
 * Returns `given` with them filled in.
 *
 * @throws ToolInputError when the client cannot ask the person (telling the
 *   agent to ask and call again), or when the person declines.
 */
export async function fromPerson(
  call: ToolCall,
  message: string,
  fields: Readonly<Record<string, AskField>>,
  given: Readonly<Record<string, unknown>>,
  retry: string
): Promise<Record<string, unknown>> {
  const missing = Object.fromEntries(
    Object.entries(fields).filter(([key]) => {
      const value = given[key]
      return typeof value !== 'string' || value.trim() === ''
    })
  )
  const names = Object.keys(missing)
  if (names.length === 0) return { ...given }
  if (!call.person) {
    const what = names
      .map(n => `${n} (${missing[n]?.description ?? ''})`)
      .join(', ')
    throw new ToolInputError(
      `Nothing was done. Ask the person for ${what}; never choose it yourself. Then ${retry}`
    )
  }
  const answer = await call.person.ask(message, missing)
  if (answer.kind === 'declined')
    throw new ToolInputError('The person declined. Nothing was done.')
  const values: Record<string, unknown> = { ...given }
  for (const name of names) {
    const value = answer.values[name]?.trim()
    if (!value)
      throw new ToolInputError(`The person gave no ${name}. Nothing was done.`)
    values[name] = value
  }
  return values
}
