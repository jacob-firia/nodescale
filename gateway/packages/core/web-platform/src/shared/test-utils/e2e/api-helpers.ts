// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Shared API fetch helpers for E2E tests.
 *
 * Eliminates copy-pasted fetch functions across test files. All helpers unwrap
 * the standard API envelope and return the data payload.
 *
 * Every endpoint reached from here is declared in `demo.openapi.json` — alarms,
 * nodes, asset tags, gateway settings, and the mocknet dev API. A pack's
 * own reads, and any projection it makes over the device view-model list, live
 * in the pack's half, because those paths appear only in the pack's own
 * snapshot. The raw verbs are returned alongside the named
 * helpers so a pack can add its own reads without re-deriving the envelope
 * handling.
 */

import type {
  GatewaySettingsUpdateRequest,
  UpdateAssetTagSettingsRequest,
} from '../../api/generated/types.gen'
import type { ServedCommissionAssetTagRequest } from '../../api/served-schemas'

/* eslint-disable @typescript-eslint/no-explicit-any --
 * This harness deliberately bypasses the app's generated client and its Zod
 * boundary: it drives the gateway-server over raw `fetch` so an e2e test can
 * assert on what the server actually returned, not on what the client's schema
 * admitted. Typing these three verbs therefore means restating every endpoint's
 * response shape here, in a second copy that can drift from the generated one —
 * which is the coupling the raw-fetch design exists to avoid.
 *
 * The narrowing belongs to the caller. A test that reads `tag.mac` knows it
 * fetched asset tags; the harness does not and should not.
 */
export function createApiHelpers(baseUrl: string) {
  async function fetchJson(path: string): Promise<any> {
    const res = await fetch(`${baseUrl}${path}`)
    if (!res.ok) throw new Error(`GET ${path} failed (${res.status})`)
    const json = await res.json()
    return json.data
  }

  async function postJson(path: string, body?: unknown): Promise<any> {
    const res = await fetch(`${baseUrl}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      ...(body !== undefined && { body: JSON.stringify(body) }),
    })
    if (!res.ok) throw new Error(`POST ${path} failed (${res.status})`)
    return (await res.json()).data
  }

  async function putJson(path: string, body: unknown): Promise<any> {
    const res = await fetch(`${baseUrl}${path}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!res.ok) throw new Error(`PUT ${path} failed (${res.status})`)
    return (await res.json()).data
  }

  return {
    /**
     * The envelope-unwrapping verbs, exposed so a pack's helpers can add reads
     * for its own endpoints without copying this file's error handling.
     */
    fetchJson,
    postJson,
    putJson,

    /** Fetch alarms list. Defaults to unacknowledged filter. */
    fetchAlarms: async (filter = 'unacknowledged') => {
      const data = await fetchJson(`/api/v1/alarms?status=${filter}`)
      return (data.items ?? data) as any[]
    },

    /**
     * Fetch the canonical device view-model list. The per-kind reads were
     * retired in favour of this paginated `/api/v1/devices/view-models` — a
     * discriminated union over every device kind, where each variant nests its
     * kind's view model under a key named for that kind. Returns the unwrapped
     * `PaginatedList.items`; narrowing to a kind is the contributing pack's job.
     */
    fetchDeviceViewModels: async () => {
      const data = await fetchJson('/api/v1/devices/view-models?pageSize=200')
      return (data.items ?? data) as any[]
    },

    /** Fetch a single node detail by ID. */
    fetchNodeDetail: (nodeId: string) =>
      fetchJson(`/api/v1/nodes/${nodeId}`),

    /** Fetch all node summaries. */
    fetchNodes: async () => {
      const data = await fetchJson('/api/v1/nodes')
      return data.items as any[]
    },

    /** Fetch sync status for a node. */
    fetchSyncStatus: (nodeId: string) =>
      fetchJson(`/api/v1/nodes/${nodeId}/sync`),

    /**
     * Partial-update gateway settings. Typical e2e use: configure site
     * coordinates so the backend's position-derived values compute (a fresh
     * e2e DB has none, and they stay null without them).
     */
    putGatewaySettings: (body: GatewaySettingsUpdateRequest) =>
      putJson('/api/v1/gateway/settings', body),

    /** Acknowledge a single alarm by ID. */
    acknowledgeAlarm: (alarmId: string) =>
      postJson(`/api/v1/alarms/${alarmId}/acknowledge`),

    /** Acknowledge all RTN alarms for a node. */
    acknowledgeAllAlarms: (nodeId: string) =>
      postJson(`/api/v1/nodes/${nodeId}/acknowledge-all`),

    /** Fetch the list of asset tags. */
    fetchAssetTags: async (params?: { page?: number; pageSize?: number }) => {
      const qs = new URLSearchParams()
      if (params?.page !== undefined) qs.set('page', String(params.page))
      if (params?.pageSize !== undefined)
        qs.set('pageSize', String(params.pageSize))
      const path = qs.toString()
        ? `/api/v1/asset-tags?${qs.toString()}`
        : '/api/v1/asset-tags'
      const data = await fetchJson(path)
      return (data.items ?? data) as any[]
    },

    /** Fetch tags observed by a single node. */
    fetchNodeAssetTags: (nodeId: string) =>
      fetchJson(`/api/v1/nodes/${nodeId}/asset-tags`),

    /** Fetch the singleton asset-tag settings row. */
    fetchAssetTagSettings: () => fetchJson('/api/v1/asset-tags/settings'),

    /** Sparse update of asset-tag settings (PUT). */
    putAssetTagSettings: async (body: UpdateAssetTagSettingsRequest) => {
      const res = await fetch(`${baseUrl}/api/v1/asset-tags/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (!res.ok)
        throw new Error(`PUT /asset-tags/settings failed (${res.status})`)
      return (await res.json()).data
    },

    /**
     * Commission (or re-type) a tag by MAC.
     *
     * `PUT`, matching the route and the production mutation
     * (`useCommissionAssetTag`) — commissioning is idempotent per MAC, so the
     * same call both creates the record and re-types an existing one. A `POST`
     * here answers 405, not 404: the path exists and only the method is wrong.
     */
    commissionAssetTag: async (
      mac: string,
      body: ServedCommissionAssetTagRequest
    ) => {
      const res = await fetch(
        `${baseUrl}/api/v1/asset-tags/${encodeURIComponent(mac)}/commission`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      )
      if (!res.ok)
        throw new Error(
          `PUT /asset-tags/${mac}/commission failed (${res.status})`
        )
      return (await res.json()).data
    },

    /**
     * Stage the three unconverged sync shapes — pending, stuck, offline-queued
     * — on three real nodes, and hand back the judged block for each.
     *
     * A UI test cannot reach STUCK by waiting: the threshold is two poll
     * intervals, and a mock node that ACKs and then keeps ignoring the write
     * is not something the handle verbs can ask for. The gateway stages all
     * three by backdating the episode, which lands the read surfaces in
     * exactly the state they judge, because they judge from `queuedAt` and
     * nothing else. Always pair with `clearSyncDivergence` in cleanup — the
     * offline node stays offline otherwise, and the next file inherits it.
     */
    seedSyncDivergence: (
      body: {
        value?: number
        nodeIds?: string[]
        stuckPollIntervals?: number
      } = {}
    ) => postJson('/api/v1/dev/sync/seed-divergence', body),

    /** Undo `seedSyncDivergence`: rewrite the reported values, bring the node back. */
    clearSyncDivergence: () => postJson('/api/v1/dev/sync/clear-divergence'),

    /**
     * Write device properties the way an operator does, so the gateway holds a
     * real desired value for them.
     *
     * This is not interchangeable with a mock `set_property` override. The
     * override moves what the *device* reports and leaves the gateway's
     * desired value where it was, which the gateway then reads as drift and
     * tries to write back. Only a write through this route makes the gateway
     * the author of the value — which is what "the operator asked for X"
     * means on any surface showing a target.
     */
    putNodeProperties: (
      nodeId: string,
      properties: Record<string, Record<string, unknown>>
    ) =>
      putJson(
        `/api/v1/nodes/${encodeURIComponent(nodeId)}/properties`,
        {
          properties,
          sourceKind: 'operator',
          sourceSubsystem: 'operator.device_control',
        }
      ),
  }
}

/** The generic helper bundle, for packs that widen it with their own reads. */
export type ApiHelpers = ReturnType<typeof createApiHelpers>
