// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A gateway transport over HTTP: each gateway is a base URL and the headers
 * that carry the host's session to it. Used by the stdio server, by a host
 * that reaches its gateways directly, and by the tests.
 */

import type { GatewayReply, GatewayRequest, GatewayTransport } from '../host.js'

export interface HttpGateway {
  readonly baseUrl: string
  readonly headers?: Readonly<Record<string, string>>
}

export interface HttpTransportOptions {
  readonly fetch?: typeof fetch
}

/** Per request: a device route can take long on a slow mesh. */
const TIMEOUT_MS = 60_000
/** A reply larger than this is refused rather than handed to a model. */
export const MAX_REPLY_BYTES = 4 * 1024 * 1024

export function httpGatewayTransport(
  gateways: Readonly<Record<string, HttpGateway>>,
  options: HttpTransportOptions = {}
): GatewayTransport {
  const doFetch = options.fetch ?? fetch
  return {
    async request(
      gatewayId: string,
      request: GatewayRequest
    ): Promise<GatewayReply> {
      const gateway = gateways[gatewayId]
      if (!gateway) throw new Error(`no gateway ${gatewayId}`)
      const headers: Record<string, string> = {
        accept: 'application/json',
        ...gateway.headers,
      }
      const init: RequestInit = {
        method: request.method,
        headers,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }
      if (request.body !== undefined) {
        headers['content-type'] = 'application/json'
        init.body = JSON.stringify(request.body)
      }
      const response = await doFetch(
        new URL(request.path, gateway.baseUrl),
        init
      )
      const text = await cappedText(response, gatewayId)
      const type = response.headers.get('content-type') ?? ''
      if (type.includes('text/html')) {
        // A login page or a proxy's error page, never an API answer.
        throw new Error(
          `gateway ${gatewayId} answered ${request.path} with an HTML page (status ${response.status})`
        )
      }
      let body: unknown = undefined
      if (text) {
        try {
          body = JSON.parse(text)
        } catch {
          body = text
        }
      }
      return { status: response.status, body }
    },
  }
}

/**
 * The reply's text, refused once it passes `MAX_REPLY_BYTES`: at once when
 * its declared length does, else as soon as the bytes read do, so an
 * oversized reply is never held whole.
 */
async function cappedText(
  response: Response,
  gatewayId: string
): Promise<string> {
  const tooLarge = () =>
    new Error(`gateway ${gatewayId} sent a reply over ${MAX_REPLY_BYTES} bytes`)
  if (Number(response.headers.get('content-length')) > MAX_REPLY_BYTES) {
    await response.body?.cancel()
    throw tooLarge()
  }
  if (!response.body) return ''
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let size = 0
  let text = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return text + decoder.decode()
    size += value.byteLength
    if (size > MAX_REPLY_BYTES) {
      await reader.cancel()
      throw tooLarge()
    }
    text += decoder.decode(value, { stream: true })
  }
}
