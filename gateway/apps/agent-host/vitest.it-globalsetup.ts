// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One reference-application gateway-server on the `demo_default` mock fleet
 * for the integration tier; the port is written to `.agent-host-it-server-port`.
 * Its own signing keys and agent token revocations go to a temporary folder,
 * never beside the checkout's users file.
 *
 * The integration gateway runs with sign-in off, so it holds no person whose
 * agent key an agent could use. Agents sign in instead with tokens a test
 * cloud signs: two Ed25519 keys made here, whose public halves the gateway is
 * told to trust, and whose private halves reach the tests through `inject`.
 */

import { generateKeyPairSync } from 'node:crypto'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { TestProject } from 'vitest/node'
import { createGatewayServerGlobalSetup } from '@iot/web-platform/shared/test-utils/e2e/global-setup'
import type {} from './src/it-cloud.testing.js'

const ISSUER = 'agent-host-it-cloud'
const AUDIENCE = 'agent-host-it-gateway'
const KIDS = ['it-cloud-read', 'it-cloud-revoke']

const gateway = createGatewayServerGlobalSetup({
  scenario: 'demo_default',
  portFile: '.agent-host-it-server-port',
})
let keys: string | undefined

export async function setup(project: TestProject): Promise<void> {
  keys = mkdtempSync(join(tmpdir(), 'agent-host-it-keys-'))
  const pairs = KIDS.map(kid => ({ kid, ...generateKeyPairSync('ed25519') }))
  const keyset = join(keys, 'it-cloud-keyset.json')
  writeFileSync(
    keyset,
    JSON.stringify({
      keys: pairs.map(({ kid, publicKey }) => ({
        kid,
        ...(publicKey.export({ format: 'jwk' }) as {
          kty: string
          crv: string
          x: string
        }),
      })),
    })
  )
  process.env['AUTH_KEYS_DIR'] = keys
  process.env['AUTH_ASSERTION_KEYSET_FILE'] = keyset
  process.env['AUTH_ASSERTION_ISSUER'] = ISSUER
  process.env['DEV_GATEWAY_SITE_NAME'] = AUDIENCE
  project.provide('agentHostItCloud', {
    issuer: ISSUER,
    audience: AUDIENCE,
    keys: pairs.map(({ kid, privateKey }) => ({
      kid,
      privateKeyPem: privateKey
        .export({ format: 'pem', type: 'pkcs8' })
        .toString(),
    })),
  })
  await gateway.setup()
}

export async function teardown(): Promise<void> {
  await gateway.teardown()
  if (keys) rmSync(keys, { recursive: true, force: true })
}
