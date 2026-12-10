// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the Connect an agent page states about the gateway's agent endpoint.
 *
 * An AI assistant's client reaches the gateway at `<console origin>/mcp`,
 * which the gateway's web server hands to the agent host. The host runs only
 * when the gateway is deployed with the agent add-on, so the page asks before
 * it offers the address: with the host running, a request with no token is
 * refused with 401 and `WWW-Authenticate: Bearer`; without it, nothing answers
 * at that path. A console opened through a remote tunnel is not the gateway's
 * own address, and the tunnel carries the console's API only, so there the
 * page says where to connect instead of offering a URL that would not answer.
 */

import type { RouteOperation } from '../../../shared/lib/roles'

/** Reading your own agent key: the operation that decides who may open the page at all. */
export const CONNECT_AGENT_OPERATION: RouteOperation = 'GET /api/v1/me/agent-key'

/** The path the gateway's web server sends to the agent host. */
export const MCP_PATH = '/mcp'

/** The address an agent's client connects to, from the console's own origin. */
export function mcpUrl(origin: string): string {
  return `${origin.replace(/\/+$/, '')}${MCP_PATH}`
}

/**
 * Whether the agent host answers: `running` when it refuses a request with no
 * token as it should, `not-running` for anything else (no route, or the
 * console's own server answering the path), `remote` when the console is
 * reached through a tunnel and cannot probe the gateway's own address.
 */
export type McpEndpointState = 'running' | 'not-running' | 'remote'

/** The endpoint's state from the answer to an unauthenticated request. */
export function endpointState(
  status: number,
  wwwAuthenticate: string | null
): McpEndpointState {
  const bearer = /^\s*bearer\b/i.test(wwwAuthenticate ?? '')
  return status === 401 && bearer ? 'running' : 'not-running'
}
