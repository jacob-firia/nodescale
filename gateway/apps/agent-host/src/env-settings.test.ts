// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent host's settings agree by name across the three places that
 * carry them: `main.ts` reads them, the image's Dockerfile sets their
 * defaults, and the compose overlay (`deploy/agent/compose.agent.yml`) sets
 * them on a gateway. A setting renamed in one place and not the others fails
 * silently at run time (the host falls back to its default, or the setter
 * sets a variable nothing reads), so the names are compared here instead.
 */
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const HOST = new URL('../', import.meta.url)
const COMPOSE = new URL('../../../../deploy/agent/compose.agent.yml', import.meta.url)

/** Variables Node or its libraries read on their own, not the host's settings. */
const RUNTIME = new Set(['NODE_ENV'])

function read(url: URL): string {
  return readFileSync(url, 'utf8')
}

/** The names `main.ts` reads as `env['NAME']`. */
function readByHost(): string[] {
  const source = read(new URL('src/main.ts', HOST))
  return [...source.matchAll(/env\['([A-Z][A-Z0-9_]*)'\]/g)].map(m => m[1]!)
}

/**
 * The names the ENV instructions of the Dockerfile's last stage (the image
 * that runs) set, continuation lines included. Earlier stages set the build's
 * own variables, which the running host never sees.
 */
function setByImage(): string[] {
  const source = read(new URL('Dockerfile', HOST))
  const stages = source.split(/^FROM\s/m)
  const instructions = [...stages.at(-1)!.matchAll(/^ENV\s+((?:[^\n]*\\\n)*[^\n]*)$/gm)]
  return instructions.flatMap(m =>
    [...m[1]!.matchAll(/(?:^|\s)([A-Z][A-Z0-9_]*)=/g)].map(n => n[1]!)
  )
}

/** The names the overlay's agent-host service sets in its `environment` list. */
function setByOverlay(): string[] {
  const lines = read(COMPOSE).split('\n')
  const start = lines.findIndex(line => line === '  agent-host:')
  expect(start, 'compose.agent.yml has an agent-host service').toBeGreaterThan(-1)
  const end = lines.findIndex((line, i) => i > start && /^ {2}\S/.test(line))
  const service = lines.slice(start + 1, end === -1 ? undefined : end)
  return service.flatMap(line => {
    const m = /^\s+-\s+([A-Z][A-Z0-9_]*)=/.exec(line)
    return m ? [m[1]!] : []
  })
}

const settings = (names: string[]) =>
  [...new Set(names.filter(name => !RUNTIME.has(name)))].sort()

describe("the agent host's settings", () => {
  it('are read by main.ts', () => {
    expect(settings(readByHost())).not.toEqual([])
  })

  it('are each set by the image under the name main.ts reads', () => {
    expect(settings(setByImage())).toEqual(settings(readByHost()))
  })

  it('are each set by the compose overlay under the name main.ts reads', () => {
    expect(settings(setByOverlay())).toEqual(settings(readByHost()))
  })
})
