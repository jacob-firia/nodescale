// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Which requests `/mcp` serves by their Host and Origin, against DNS
 * rebinding: a page on another site that points its own name at the gateway's
 * address reaches the gateway with that name as its Host and its own site as
 * its Origin, and the browser sends whatever key it holds. The MCP transport
 * requires a server to check both.
 *
 * A Host is served when it is a loopback name, an IP address (a page cannot
 * rebind an address, only a name) or one of the names the gateway is given
 * (`AGENT_HOST_ALLOWED_HOSTS`). Names are matched without the port and
 * without case. An Origin, when the request has one, must name the same host;
 * a client that is not a browser sends none, and is served.
 */

import { isIP } from 'node:net'

/** Why a request was refused, for its 403's detail. */
export type Refusal = 'host' | 'origin'

/** Names that only ever mean the machine itself. */
const LOOPBACK = new Set(['localhost'])

/**
 * The host of a Host header or an origin's authority, lowercased, with no
 * port, no trailing dot and no brackets around an IPv6 address; undefined
 * when it is not a host.
 */
export function hostOf(authority: string): string | undefined {
  if (!/^[A-Za-z0-9.\-:[\]]+$/.test(authority)) return undefined
  let url: URL
  try {
    url = new URL(`http://${authority}`)
  } catch {
    return undefined
  }
  const name = url.hostname.toLowerCase().replace(/\.$/, '')
  if (!name) return undefined
  return name.startsWith('[') && name.endsWith(']') ? name.slice(1, -1) : name
}

/** The allowed names from `AGENT_HOST_ALLOWED_HOSTS`: comma-separated, blanks dropped. */
export function allowedHosts(setting: string | undefined): string[] {
  return (setting ?? '')
    .split(',')
    .map(name => hostOf(name.trim()))
    .filter((name): name is string => name !== undefined)
}

/** Why `/mcp` refuses a request with these headers, or undefined when it serves it. */
export function refusal(
  host: string | undefined,
  origin: string | undefined,
  allowed: readonly string[]
): Refusal | undefined {
  const name = host === undefined ? undefined : hostOf(host)
  if (
    name === undefined ||
    !(LOOPBACK.has(name) || isIP(name) !== 0 || allowed.includes(name))
  )
    return 'host'
  if (origin === undefined) return undefined
  let from: URL
  try {
    from = new URL(origin)
  } catch {
    return 'origin'
  }
  if (from.protocol !== 'http:' && from.protocol !== 'https:') return 'origin'
  return hostOf(from.host) === name ? undefined : 'origin'
}
