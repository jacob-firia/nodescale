// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Turning an agent token into the gateway session it maps to.
 *
 * The host sends the client's token to one gateway route only, the exchange,
 * and calls every other route with the session that comes back. The same live
 * token gives the same session, and revoking the token ends it, so the host
 * keeps nothing between requests.
 */

export const EXCHANGE_PATH = '/api/v1/auth/agent-session'

/** The gateway's session cookie, as its sign-in sets it. */
export const SESSION_COOKIE = 'session'

/** The session a token maps to. Its role is the gateway's to apply: the host decides no permission. */
export interface AgentSession {
  readonly sessionId: string
}

/** The gateway refused the token: none, bad, revoked, expired or not an agent's. */
export class TokenRefused extends Error {
  constructor(
    readonly status: number,
    detail: string
  ) {
    super(detail)
    this.name = 'TokenRefused'
  }
}

/** The gateway could not be asked: down, slow or answering something else. */
export class GatewayUnavailable extends Error {
  constructor(detail: string) {
    super(detail)
    this.name = 'GatewayUnavailable'
  }
}

/** The bearer token in an Authorization header, or undefined when there is none. */
export function bearerToken(
  header: string | string[] | undefined
): string | undefined {
  const value = Array.isArray(header) ? header[0] : header
  if (!value) return undefined
  const [scheme, ...rest] = value.trim().split(/\s+/)
  const token = rest.join(' ')
  return scheme?.toLowerCase() === 'bearer' && token ? token : undefined
}

/** How long the gateway has to answer an exchange before the host gives up and answers 503. */
const EXCHANGE_TIMEOUT_MS = 10_000

export async function exchangeToken(
  gatewayUrl: string,
  token: string,
  options: { readonly fetch?: typeof fetch } = {}
): Promise<AgentSession> {
  const doFetch = options.fetch ?? fetch
  let response: Response
  try {
    response = await doFetch(new URL(EXCHANGE_PATH, gatewayUrl), {
      method: 'POST',
      headers: { authorization: `Bearer ${token}`, accept: 'application/json' },
      signal: AbortSignal.timeout(EXCHANGE_TIMEOUT_MS),
    })
  } catch (error) {
    throw new GatewayUnavailable(
      error instanceof Error ? error.message : String(error)
    )
  }
  const text = await response.text()
  if (response.status === 401 || response.status === 403) {
    throw new TokenRefused(
      response.status,
      problemDetail(text) ?? 'the gateway refused the token'
    )
  }
  if (!response.ok) {
    throw new GatewayUnavailable(
      `the gateway answered the exchange with ${response.status}`
    )
  }
  const data = parse(text)
  const session = data?.['data'] as Record<string, unknown> | undefined
  const sessionId = session?.['sessionId']
  if (typeof sessionId !== 'string' || !sessionId) {
    throw new GatewayUnavailable(
      'the gateway answered the exchange without a session'
    )
  }
  return { sessionId }
}

function parse(text: string): Record<string, unknown> | undefined {
  try {
    const value: unknown = JSON.parse(text)
    return value && typeof value === 'object'
      ? (value as Record<string, unknown>)
      : undefined
  } catch {
    return undefined
  }
}

function problemDetail(text: string): string | undefined {
  const detail = parse(text)?.['detail']
  return typeof detail === 'string' ? detail : undefined
}
