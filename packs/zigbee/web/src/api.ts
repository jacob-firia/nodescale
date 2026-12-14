// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Zigbee API (`/api/v1/zigbee`), typed and validated by the client
 * generated from the reference application's OpenAPI snapshot.
 *
 * Its own small fetch, not an app's client: the pack is composed by any
 * gateway console, and each says where the API is (`apiBase`, which behind a
 * proxy carries its prefix). It records nothing in the console's
 * backend-health tracking either: a 503 here means Zigbee is unavailable, not
 * that the gateway is down.
 */

import { z } from 'zod'

import {
  zApiResponsePermitJoinResponse,
  zApiResponseZigbeeActionResult,
  zApiResponseZigbeeDeviceDetail,
  zApiResponseZigbeeDeviceList,
  zApiResponseZigbeeNetwork,
} from './generated/zod.gen'
import type {
  PermitJoinResponse,
  ZigbeeActionResult,
  ZigbeeDevice,
  ZigbeeDeviceDetail,
  ZigbeeNetwork,
} from './generated/types.gen'

export type {
  PermitJoinResponse,
  ZigbeeActionResult,
  ZigbeeDevice,
  ZigbeeDeviceDetail,
  ZigbeeNetwork,
}

/** A non-2xx answer, with the gateway's own words for it (`detail`). */
export class ZigbeeApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ZigbeeApiError'
    this.status = status
  }
}

/** The calls the page makes. */
export interface ZigbeeApi {
  devices(): Promise<readonly ZigbeeDevice[]>
  device(ieee: string): Promise<ZigbeeDeviceDetail>
  network(): Promise<ZigbeeNetwork>
  permitJoin(): Promise<PermitJoinResponse>
  rename(ieee: string, name: string): Promise<ZigbeeActionResult>
  remove(ieee: string, force: boolean): Promise<ZigbeeActionResult>
  interview(ieee: string): Promise<ZigbeeActionResult>
  reconfigure(ieee: string): Promise<ZigbeeActionResult>
}

function detailOf(body: unknown, fallback: string): string {
  if (typeof body === 'object' && body !== null) {
    const { detail, title } = body as Record<string, unknown>
    if (typeof detail === 'string' && detail !== '') return detail
    if (typeof title === 'string' && title !== '') return title
  }
  return fallback
}

/** The API at `apiBase()` (the gateway's `/api`, read on every call). */
export function createZigbeeApi(apiBase: () => string): ZigbeeApi {
  async function call<T extends z.ZodTypeAny>(
    method: 'GET' | 'POST',
    path: string,
    schema: T,
    body?: unknown
  ): Promise<z.output<T>> {
    const response = await fetch(`${apiBase()}/v1/zigbee${path}`, {
      method,
      headers: { 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    if (!response.ok) {
      let parsed: unknown = null
      try {
        parsed = await response.json()
      } catch {
        // Not JSON: the status text stands in.
      }
      throw new ZigbeeApiError(
        response.status,
        detailOf(parsed, response.statusText)
      )
    }
    return schema.parse(await response.json())
  }

  const device = (ieee: string) => `/devices/${encodeURIComponent(ieee)}`
  const action = async (path: string, body?: unknown) =>
    (await call('POST', path, zApiResponseZigbeeActionResult, body)).data

  return {
    devices: async () =>
      (await call('GET', '/devices', zApiResponseZigbeeDeviceList)).data
        .devices,
    device: async ieee =>
      (await call('GET', device(ieee), zApiResponseZigbeeDeviceDetail)).data,
    network: async () =>
      (await call('GET', '/network', zApiResponseZigbeeNetwork)).data,
    permitJoin: async () =>
      (await call('POST', '/permit-join', zApiResponsePermitJoinResponse)).data,
    rename: (ieee, name) => action(`${device(ieee)}/rename`, { name }),
    remove: (ieee, force) => action(`${device(ieee)}/remove`, { force }),
    interview: ieee => action(`${device(ieee)}/interview`),
    reconfigure: ieee => action(`${device(ieee)}/reconfigure`),
  }
}
