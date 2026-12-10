// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A host for one gateway reached over HTTP: what the stdio server runs, and
 * what the tests run against a mock gateway. The caller is whoever the
 * gateway says the session belongs to, with the role it holds there; the site
 * is that one gateway; history is the gateway's own.
 */

import { call, GatewayError } from '../gateway/client.js'
import { nodePath } from '../gateway/facts.js'
import {
  httpGatewayTransport,
  type HttpTransportOptions,
} from '../gateway/http.js'
import type { AgentHost, Caller, Role, SiteRef } from '../host.js'

export const GATEWAY_ID = 'gateway'

export interface SingleGatewayOptions extends HttpTransportOptions {
  readonly baseUrl: string
  /** Headers that carry a session the gateway accepts, e.g. a Cookie. */
  readonly headers?: Readonly<Record<string, string>>
}

interface CurrentUser {
  readonly username: string
  readonly displayName?: string
  readonly role?: string
}

const ROLES: readonly Role[] = ['owner', 'operator', 'viewer']

export function singleGatewayHost(options: SingleGatewayOptions): AgentHost {
  const gateways = httpGatewayTransport(
    {
      [GATEWAY_ID]: {
        baseUrl: options.baseUrl,
        ...(options.headers ? { headers: options.headers } : {}),
      },
    },
    options
  )
  const site: SiteRef = {
    id: 'site',
    name: 'This site',
    gateways: [{ id: GATEWAY_ID, name: new URL(options.baseUrl).host }],
  }
  let caller: Promise<Caller> | undefined
  return {
    identity: {
      caller() {
        caller ??= call<CurrentUser>(gateways, GATEWAY_ID, {
          method: 'GET',
          path: '/api/v1/auth/me',
        }).then(
          user => ({
            subject: user.username,
            kind: 'human' as const,
            ...(user.displayName ? { displayName: user.displayName } : {}),
            ...(ROLES.includes(user.role as Role)
              ? { role: user.role as Role }
              : {}),
          }),
          (error: unknown) => {
            // A gateway with sign-in turned off (a development server) has no session to name.
            if (
              error instanceof GatewayError &&
              (error.status === 401 || error.status === 404)
            ) {
              return { subject: 'local', kind: 'human' as const }
            }
            caller = undefined
            throw error
          }
        )
        return caller
      },
      async sites() {
        return [site]
      },
    },
    gateways,
    history: {
      history: ({ gatewayId, nodeId }) =>
        call(gateways, gatewayId, {
          method: 'GET',
          path: `${nodePath(nodeId)}/history`,
        }),
    },
  }
}
