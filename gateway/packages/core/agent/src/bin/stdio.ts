#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent server over stdio, for a developer pointing a local MCP client at
 * a gateway or a mock one.
 *
 *   NODESCALE_GATEWAY_URL     the gateway (default http://localhost:8000)
 *   NODESCALE_GATEWAY_COOKIE  a session cookie the gateway accepts, if it asks for one
 *   NODESCALE_READ_ONLY=1     only the read tools
 *
 * Nothing but MCP messages may go to stdout; a startup failure goes to stderr.
 */

import { createAgentServer } from '../server.js'
import { singleGatewayHost } from '../hosts/single-gateway.js'
import { serveStdio } from '../transports/index.js'

const env = process.env
const cookie = env['NODESCALE_GATEWAY_COOKIE']
const host = singleGatewayHost({
  baseUrl: env['NODESCALE_GATEWAY_URL'] ?? 'http://localhost:8000',
  ...(cookie ? { headers: { cookie } } : {}),
})

try {
  const { server } = await createAgentServer(host, {
    readOnly: env['NODESCALE_READ_ONLY'] === '1',
  })
  await serveStdio(server)
} catch (error) {
  process.stderr.write(
    `nodescale-agent: ${error instanceof Error ? error.message : String(error)}\n`
  )
  process.exit(1)
}
