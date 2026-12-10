// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The mutation check: break one tool on purpose and a named fixture fails.
 * `landed` is made to call every write landed at once, as a regression that
 * read the desired value as the reported one would; the threshold fixture's
 * agent then stops waiting before the node has the value, and its end state
 * says so. If this test passes with the break in place, the fixtures do not
 * guard `landed`.
 */

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { singleGatewayHost } from '../src/hosts/single-gateway.js'
import { createAgentServer } from '../src/server.js'
import { connectInProcess } from '../src/transports/index.js'
import {
  httpTruth,
  recordingSession,
  runFixture,
  type Fixture,
} from './fixture.js'
import { FIXTURES } from './fixtures.js'

// The classifier has a module of its own so that this replaces it where the
// landed verb reads it.
vi.mock('../src/verbs/landed-state.js', () => ({
  landedState: () => 'landed' as const,
}))

const PACKAGE = join(import.meta.dirname, '..')

describe('a broken landed', () => {
  it('fails the fixture that relies on it, by name', async () => {
    const port = readFileSync(
      join(PACKAGE, '.agent-it-server-port'),
      'utf8'
    ).trim()
    const url = `http://localhost:${port}`
    const base = FIXTURES.find(
      f => f.name === 'lower-a-humidity-threshold'
    ) as Fixture
    // The same task on a property no other fixture writes, so this run starts from nothing written.
    const fixture: Fixture = {
      ...base,
      name: 'lower-a-humidity-threshold (landed broken)',
      async agent(session, truth) {
        const wrote = await session.call('set', {
          nodes: ['node-tst_node-6'],
          values: { envsns: { hum_low: 15 } },
        })
        if (wrote.isError) throw new Error(wrote.text)
        const landed = await session.call('landed', {
          nodes: ['node-tst_node-6'],
          featureSet: 'envsns',
          property: 'hum_low',
        })
        if ((landed.structured?.['notLanded'] as unknown[]).length > 0)
          await truth.poll()
        return 'hum_low is landed.'
      },
      async endState(truth) {
        const snapshot = await truth.get<{
          nodes: {
            nodeId: string
            values: Record<string, Record<string, { syncStatus?: string }>>
          }[]
        }>('/api/v1/facts/snapshot')
        const value = snapshot.nodes.find(
          n => n.nodeId === 'node-tst_node-6'
        )?.values['envsns']?.['hum_low']
        return value?.syncStatus === 'synced'
          ? []
          : [
              `node-tst_node-6 envsns.hum_low is ${value?.syncStatus}, not synced`,
            ]
      },
    }
    const { server } = await createAgentServer(
      singleGatewayHost({ baseUrl: url })
    )
    const client = await connectInProcess(server, 'mutation')
    try {
      const grade = await runFixture(
        fixture,
        recordingSession(client),
        httpTruth(url)
      )
      expect(grade.pass).toBe(false)
      expect(grade.failures).toEqual([
        'node-tst_node-6 envsns.hum_low is pending, not synced',
      ])
    } finally {
      await client.close()
    }
  })
})
