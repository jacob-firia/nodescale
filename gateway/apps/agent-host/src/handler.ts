// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The host's HTTP handler: `/mcp` for agents, `/healthz` for the container's
 * health check, 404 for anything else.
 *
 * Each `/mcp` request carries a person's agent key, or an agent token a cloud
 * the gateway trusts signed, as `Authorization: Bearer`. The handler exchanges
 * it for the gateway session it maps to, then builds an agent server whose
 * every gateway call carries that session as the session cookie. The server
 * lists the write verbs too: the session's role (for a person's key, the
 * lowest of their role now, the key's cap and operator) decides what the
 * gateway allows, and a write it refuses comes back as the tool's error. The
 * host decides nothing. The client's token goes to the exchange route and
 * nowhere else, so the gateway's other routes, and its logs, never see it.
 *
 * A request whose Host is not the gateway's, or whose Origin is another
 * site's, gets a 403 before its token is read (`origin.ts`): a page on another
 * site cannot reach `/mcp` by rebinding its own name to the gateway's address.
 *
 * A request with no token, or one the gateway refuses, gets a 401 with
 * `WWW-Authenticate: Bearer` (RFC 6750); a gateway that cannot be asked gets a
 * 503. There is no OAuth metadata: a person makes their key in the console and
 * pastes it into their client.
 */

import type { IncomingMessage, ServerResponse } from 'node:http'
import {
  createAgentServer,
  frameworkTopics,
  singleGatewayHost,
  streamableHttpHandler,
} from '@iot/agent-core'
import {
  bearerToken,
  exchangeToken,
  GatewayUnavailable,
  SESSION_COOKIE,
  TokenRefused,
} from './exchange.js'
import { refusal } from './origin.js'

export interface HostOptions {
  /** gateway-server's own address, behind the reverse proxy. */
  readonly gatewayUrl: string
  /**
   * The gateway's own names a request's Host may carry, beside loopback names
   * and IP addresses (`AGENT_HOST_ALLOWED_HOSTS`, through `allowedHosts`).
   */
  readonly allowedHosts?: readonly string[]
  readonly fetch?: typeof fetch
  /** Where a refused or failed request is reported; never given the token. */
  readonly log?: (line: string) => void
}

export const MCP_PATH = '/mcp'
export const HEALTH_PATH = '/healthz'

export function createHostHandler(
  options: HostOptions
): (req: IncomingMessage, res: ServerResponse) => Promise<void> {
  const log = options.log ?? (() => {})
  const fetchOption = options.fetch ? { fetch: options.fetch } : {}
  const allowed = options.allowedHosts ?? []
  // The framework's guide is files in the package: read once, not per request.
  const topics = frameworkTopics()

  return async (req, res) => {
    const path = new URL(req.url ?? '/', 'http://host').pathname
    if (path === HEALTH_PATH && req.method === 'GET') {
      reply(res, 200, { status: 'ok' })
      return
    }
    if (path !== MCP_PATH) {
      reply(res, 404, problem(404, 'Not Found', 'This host serves /mcp only'))
      return
    }

    const refused = refusal(req.headers.host, req.headers.origin, allowed)
    if (refused) {
      log(
        `refused /mcp: ${refused === 'host' ? "its Host is not one of the gateway's names" : 'its Origin is another site'}`
      )
      reply(res, 403, problem(403, 'Forbidden', FORBIDDEN[refused]))
      return
    }

    const token = bearerToken(req.headers.authorization)
    if (!token) {
      unauthorized(res, 'An agent token is required as Authorization: Bearer')
      return
    }
    let sessionId: string
    try {
      ;({ sessionId } = await exchangeToken(
        options.gatewayUrl,
        token,
        fetchOption
      ))
    } catch (error) {
      if (error instanceof TokenRefused) {
        log(`refused an agent token: ${error.message}`)
        unauthorized(res, error.message, 'invalid_token')
        return
      }
      const detail =
        error instanceof GatewayUnavailable ? error.message : String(error)
      log(`could not reach the gateway to sign an agent in: ${detail}`)
      reply(
        res,
        503,
        problem(503, 'Service Unavailable', 'The gateway could not be reached')
      )
      return
    }

    const host = singleGatewayHost({
      baseUrl: options.gatewayUrl,
      headers: { cookie: `${SESSION_COOKIE}=${sessionId}` },
      ...fetchOption,
    })
    const handle = streamableHttpHandler(
      async (_req, { initialize }) =>
        (
          await createAgentServer(host, {
            topics,
            // Only initialize's answer carries instructions, and building them asks the gateway for its packs.
            ...(initialize ? {} : { instructions: false }),
          })
        ).server
    )
    await handle(req, res)
  }
}

const FORBIDDEN = {
  host: "This request's Host is not one of the gateway's names: reach the agent host by the gateway's address, or add its name to AGENT_HOST_ALLOWED_HOSTS",
  origin: 'A page on another site cannot reach the agent host',
} as const

function problem(
  status: number,
  title: string,
  detail: string
): Record<string, unknown> {
  return { type: 'about:blank', title, status, detail }
}

function unauthorized(
  res: ServerResponse,
  detail: string,
  error?: 'invalid_token'
): void {
  res.setHeader(
    'WWW-Authenticate',
    error
      ? `Bearer error="${error}", error_description="${headerSafe(detail)}"`
      : 'Bearer'
  )
  reply(res, 401, problem(401, 'Unauthorized', detail))
}

/**
 * The characters RFC 6750 allows in error_description: printable ASCII but
 * `"` and `\`. The gateway's own words may hold others (a dash, a quote), and
 * Node refuses to send a header that does, so each other one becomes a space.
 */
export function headerSafe(text: string): string {
  return text
    .replace(/[^\x20-\x21\x23-\x5b\x5d-\x7e]/g, ' ')
    .replace(/ {2,}/g, ' ')
    .trim()
}

function reply(
  res: ServerResponse,
  status: number,
  body: Record<string, unknown>
): void {
  res.writeHead(status, {
    'content-type':
      status >= 400 ? 'application/problem+json' : 'application/json',
  })
  res.end(JSON.stringify(body))
}
