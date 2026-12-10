// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Eval fixtures: a task a person might give, a scripted agent that does it
 * with the server's tools, and a grade taken from what is true afterwards.
 *
 * A fixture is graded on outcomes, never on the order of the agent's calls:
 * a read fixture names the facts its answer must state, computed from the
 * gateway at grading time (so an agent that does nothing, or answers from a
 * stale guess, fails); a write fixture names the end state the mock and the
 * gateway must be in. The scripted agent stands in for a model, so the
 * fixtures run in every test run with no model key; a model-in-the-loop
 * harness can run the same tasks and graders with a real one.
 */

import type { Client } from '@modelcontextprotocol/sdk/client/index.js'

export type VerbName =
  | 'start'
  | 'guide'
  | 'nodes'
  | 'landed'
  | 'alarms'
  | 'set'
  | 'invoke'
  | 'history'

/** One tool call as the agent made it, with what came back. */
export interface Turn {
  readonly tool: string
  readonly args: Record<string, unknown>
  readonly isError: boolean
  readonly structured: Record<string, unknown> | undefined
  readonly text: string
}

/** The agent's side: call a tool, and every call made so far. */
export interface Session {
  call(tool: string, args?: Record<string, unknown>): Promise<Turn>
  readonly turns: readonly Turn[]
}

/** The grader's side: what is true on the gateway and the mock, read directly. */
export interface Truth {
  /** GET a gateway route and return its envelope's data. */
  get<T>(path: string): Promise<T>
  /** Let the mock fleet answer a few polls, as time passing would. */
  poll(times?: number): Promise<void>
  /** Run one of the mock fleet's node commands on a mock node (by the mock's id). */
  command(
    mockNode: string,
    command: string,
    args?: Record<string, unknown>
  ): Promise<void>
}

/**
 * A fact an answer must state: a string the answer contains exactly (an id,
 * a setting's key, a reading), or `{ words }`, a name the answer may write
 * in words: any case, its underscores read as spaces, so `high_temperature`
 * is stated by "high temperature" too.
 */
export type AnswerFact = string | { readonly words: string }

const inWords = (text: string) => text.replaceAll('_', ' ').toLowerCase()
const factText = (fact: AnswerFact) =>
  typeof fact === 'string' ? fact : fact.words

function states(answer: string, fact: AnswerFact): boolean {
  return typeof fact === 'string'
    ? answer.includes(fact)
    : inWords(answer).includes(inWords(fact.words))
}

export interface Fixture {
  readonly name: string
  /** What the person asked, in their words: a model-in-the-loop run is given this. */
  readonly task: string
  readonly kind: 'read' | 'write'
  /** The verbs the scripted agent uses; every verb is covered by some fixture. */
  readonly verbs: readonly VerbName[]
  /** Tools the task never needs: calling one is a failure whatever the outcome. */
  readonly forbidden?: readonly string[]
  /** The most calls a sensible agent needs. */
  readonly budget: number
  /** Puts the mock fleet in the state the task speaks of; runs before the agent, never graded. */
  setup?(truth: Truth): Promise<void>
  /** The scripted agent: does the task through `session` and returns its answer to the person. */
  agent(session: Session, truth: Truth): Promise<string>
  /** Read fixtures: the facts the answer must state, from the gateway now. */
  answerFacts?(truth: Truth): Promise<readonly AnswerFact[]>
  /** Write fixtures: what is wrong with the end state; empty when it is right. */
  endState?(truth: Truth): Promise<string[]>
  /** A fixture whose agent does the task wrong on purpose: its grade must fail. */
  readonly mustFail?: boolean
}

export interface Grade {
  readonly fixture: string
  readonly pass: boolean
  readonly failures: readonly string[]
  readonly calls: number
}

/** A session over an MCP client that keeps every turn. */
export function recordingSession(client: Client): Session {
  const turns: Turn[] = []
  return {
    turns,
    async call(tool, args = {}) {
      const result = (await client.callTool({
        name: tool,
        arguments: args,
      })) as {
        isError?: boolean
        structuredContent?: Record<string, unknown>
        content?: { type: string; text?: string }[]
      }
      const turn: Turn = {
        tool,
        args,
        isError: result.isError === true,
        structured: result.structuredContent,
        text: (result.content ?? []).map(c => c.text ?? '').join('\n'),
      }
      turns.push(turn)
      return turn
    },
  }
}

/** Truth read from a gateway over HTTP; `poll` uses the dev route a mock-fleet server mounts. */
export function httpTruth(baseUrl: string): Truth {
  return {
    async get<T>(path: string): Promise<T> {
      const response = await fetch(`${baseUrl}${path}`)
      if (!response.ok)
        throw new Error(
          `GET ${path}: ${response.status} ${await response.text()}`
        )
      return ((await response.json()) as { data: T }).data
    },
    async poll(times = 3) {
      for (let i = 0; i < times; i++)
        await fetch(`${baseUrl}/api/v1/dev/poll`, { method: 'POST' })
    },
    async command(mockNode, command, args = {}) {
      const response = await fetch(
        `${baseUrl}/api/v1/dev/mocknet/nodes/${encodeURIComponent(mockNode)}/command`,
        {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ command, args }),
        }
      )
      if (!response.ok)
        throw new Error(
          `${command} on ${mockNode}: ${response.status} ${await response.text()}`
        )
    },
  }
}

/**
 * Grades what an agent did: its answer against the read fixture's fact, the
 * end state against the write fixture's, every forbidden call and the call
 * budget. The calls' order is never looked at.
 */
export async function grade(
  fixture: Fixture,
  answer: string,
  turns: readonly Turn[],
  truth: Truth
): Promise<Grade> {
  const failures: string[] = []
  if (fixture.answerFacts) {
    const facts = await fixture.answerFacts(truth)
    if (facts.length === 0) failures.push('the fixture names no answer fact')
    for (const fact of facts)
      if (!states(answer, fact))
        failures.push(
          `the answer does not state ${JSON.stringify(factText(fact))}`
        )
  }
  if (fixture.endState) failures.push(...(await fixture.endState(truth)))
  for (const turn of turns)
    if (fixture.forbidden?.includes(turn.tool))
      failures.push(`called ${turn.tool}, which the task never needs`)
  if (turns.length > fixture.budget)
    failures.push(`${turns.length} calls, over the budget of ${fixture.budget}`)
  return {
    fixture: fixture.name,
    pass: failures.length === 0,
    failures,
    calls: turns.length,
  }
}

/** Runs a fixture's scripted agent and grades it; an agent that throws fails with its error. */
export async function runFixture(
  fixture: Fixture,
  session: Session,
  truth: Truth
): Promise<Grade> {
  await fixture.setup?.(truth)
  let answer = ''
  try {
    answer = await fixture.agent(session, truth)
  } catch (error) {
    return {
      fixture: fixture.name,
      pass: false,
      failures: [`the agent failed: ${(error as Error).message}`],
      calls: session.turns.length,
    }
  }
  return grade(fixture, answer, session.turns, truth)
}

/** The structured result of a turn, or an error naming the tool and its text. */
export function out<T = Record<string, unknown>>(turn: Turn): T {
  if (turn.isError || !turn.structured)
    throw new Error(`${turn.tool} failed: ${turn.text}`)
  return turn.structured as T
}
