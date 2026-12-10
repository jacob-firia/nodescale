// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Every fixture's scripted agent against the reference application's mock
 * fleet (the integration tier's gateway-server), graded on its answer or end
 * state. A fixture marked mustFail does the task wrong on purpose and must be
 * graded a fail: it proves the graders catch that mistake.
 */

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { singleGatewayHost } from '../src/hosts/single-gateway.js'
import { createAgentServer } from '../src/server.js'
import { connectInProcess } from '../src/transports/index.js'
import { httpTruth, recordingSession, runFixture } from './fixture.js'
import { FIXTURES } from './fixtures.js'

const PACKAGE = join(import.meta.dirname, '..')

function gatewayUrl(): string {
  const port = readFileSync(
    join(PACKAGE, '.agent-it-server-port'),
    'utf8'
  ).trim()
  return `http://localhost:${port}`
}

describe('the eval fixtures on the demo mock', () => {
  for (const fixture of FIXTURES) {
    it(`${fixture.name} ${fixture.mustFail ? 'is graded a fail' : 'passes'}`, async () => {
      const url = gatewayUrl()
      const { server } = await createAgentServer(
        singleGatewayHost({ baseUrl: url })
      )
      const client = await connectInProcess(server, `eval-${fixture.name}`)
      try {
        const grade = await runFixture(
          fixture,
          recordingSession(client),
          httpTruth(url)
        )
        if (fixture.mustFail) {
          expect(
            grade.pass,
            'graded a pass though the agent skipped the checklist'
          ).toBe(false)
          expect(grade.failures.join('\n')).toMatch(/checklist is not complete/)
        } else {
          expect(grade.failures, grade.failures.join('; ')).toEqual([])
        }
      } finally {
        await client.close()
      }
    })
  }
})
