// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Calls one gateway through the host's transport and unwraps its answers: a
 * success body's `{ data }` envelope, and an error's problem detail, so a verb
 * sees a value or a `GatewayError` that says what the gateway said.
 */

import type { GatewayRequest, GatewayTransport } from '../host.js'

export class GatewayError extends Error {
  constructor(
    readonly gatewayId: string,
    readonly status: number,
    readonly detail: string
  ) {
    super(`gateway ${gatewayId} answered ${status}: ${detail}`)
    this.name = 'GatewayError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** The words of an error body: an RFC 9457 problem's detail or title, FastAPI's `detail`, or the status. */
export function problemDetail(body: unknown, status: number): string {
  if (isRecord(body)) {
    const detail = body['detail']
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map(item =>
          isRecord(item) && typeof item['msg'] === 'string'
            ? item['msg']
            : JSON.stringify(item)
        )
        .join('; ')
    }
    if (typeof body['title'] === 'string') return body['title']
  }
  if (typeof body === 'string' && body) return body.slice(0, 300)
  return `HTTP ${status}`
}

export async function call<T>(
  transport: GatewayTransport,
  gatewayId: string,
  request: GatewayRequest
): Promise<T> {
  const reply = await transport.request(gatewayId, request)
  if (reply.status >= 400)
    throw new GatewayError(
      gatewayId,
      reply.status,
      problemDetail(reply.body, reply.status)
    )
  if (isRecord(reply.body) && 'data' in reply.body)
    return reply.body['data'] as T
  return reply.body as T
}

export function get<T>(
  transport: GatewayTransport,
  gatewayId: string,
  path: string
): Promise<T> {
  return call<T>(transport, gatewayId, { method: 'GET', path })
}
