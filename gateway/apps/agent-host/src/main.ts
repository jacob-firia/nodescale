#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway's agent host. Settings, all optional:
 *
 *   NODESCALE_GATEWAY_URL     gateway-server's own address (default http://127.0.0.1:8080)
 *   AGENT_HOST_BIND          the address to listen on (default 127.0.0.1: the reverse proxy
 *                            is the way in)
 *   AGENT_HOST_PORT          the port (default 8090)
 *   AGENT_HOST_ALLOWED_HOSTS the gateway's own names, comma-separated, that a request's Host
 *                            may carry beside loopback names and IP addresses (default none)
 */

import { createServer } from 'node:http'
import { createHostHandler } from './handler.js'
import { allowedHosts } from './origin.js'

const env = process.env
const gatewayUrl = env['NODESCALE_GATEWAY_URL'] ?? 'http://127.0.0.1:8080'
const bind = env['AGENT_HOST_BIND'] ?? '127.0.0.1'
const port = Number(env['AGENT_HOST_PORT'] ?? '8090')
const hosts = allowedHosts(env['AGENT_HOST_ALLOWED_HOSTS'])

const handle = createHostHandler({
  gatewayUrl,
  allowedHosts: hosts,
  log: line => process.stderr.write(`agent-host: ${line}\n`),
})

const server = createServer((req, res) => {
  handle(req, res).catch((error: unknown) => {
    process.stderr.write(
      `agent-host: ${error instanceof Error ? error.message : String(error)}\n`
    )
    if (!res.headersSent)
      res.writeHead(500, { 'content-type': 'application/problem+json' })
    res.end(
      JSON.stringify({
        type: 'about:blank',
        title: 'Internal Server Error',
        status: 500,
      })
    )
  })
})

server.listen(port, bind, () => {
  process.stderr.write(
    `agent-host: /mcp on ${bind}:${port}, gateway ${gatewayUrl}\n`
  )
})

for (const signal of ['SIGTERM', 'SIGINT'] as const) {
  process.on(signal, () => server.close(() => process.exit(0)))
}
