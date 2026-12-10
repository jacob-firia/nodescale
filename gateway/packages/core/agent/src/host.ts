// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What a host gives the agent core. A host is whatever runs the server: the
 * gateway's own agent host, a cloud, or a developer's stdio process. The core
 * holds no credentials and decides no permissions; it asks the host three
 * things through these interfaces and nothing else.
 *
 * 1. Identity and visibility: who is calling, and which sites and gateways
 *    they may see.
 * 2. Gateway transport: how to reach one gateway's `/api/v1`, with a session
 *    the host holds. The caller's own token never reaches a gateway.
 * 3. History store: a node's recorded history, which a cloud may keep longer
 *    than a gateway does.
 *
 * A write needs no record here: the gateway keeps its own record of each write
 * it takes, and who made it.
 */

export type Role = 'owner' | 'operator' | 'viewer'

/** The person or agent behind a request. */
export interface Caller {
  readonly subject: string
  readonly kind: 'human' | 'agent'
  readonly displayName?: string
  /** The caller's role on the gateway, when the host knows it. */
  readonly role?: Role
}

export interface GatewayRef {
  readonly id: string
  readonly name: string
  /** Whether the host can reach the gateway now, when it knows. */
  readonly online?: boolean
}

export interface SiteRef {
  readonly id: string
  readonly name: string
  readonly product?: string
  readonly gateways: readonly GatewayRef[]
}

/** Identity and visibility. */
export interface IdentityHost {
  caller(): Promise<Caller>
  /** Only the sites the caller may see; a site that is not here does not exist for this caller. */
  sites(): Promise<readonly SiteRef[]>
}

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export interface GatewayRequest {
  readonly method: HttpMethod
  /** A path under the gateway's root, starting `/api/v1/`. */
  readonly path: string
  readonly body?: unknown
}

export interface GatewayReply {
  readonly status: number
  /** The parsed JSON body, or undefined when there was none. */
  readonly body: unknown
}

/** Gateway transport. Throws only when the gateway cannot be reached; an HTTP error is a reply. */
export interface GatewayTransport {
  request(gatewayId: string, request: GatewayRequest): Promise<GatewayReply>
}

export interface HistoryQuery {
  readonly gatewayId: string
  readonly nodeId: string
}

/** History store. */
export interface HistoryStore {
  history(query: HistoryQuery): Promise<unknown>
}

/** Everything a host supplies. */
export interface AgentHost {
  readonly identity: IdentityHost
  readonly gateways: GatewayTransport
  readonly history: HistoryStore
}
