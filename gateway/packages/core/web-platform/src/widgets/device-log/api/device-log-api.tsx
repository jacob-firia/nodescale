// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device log card's way to the gateway, as an app provides it.
 *
 * Each product's web app reaches its gateway through its own client (the
 * reference application through its tunnel-aware client, another app through
 * the platform client), so the card names the two calls it makes and the app
 * supplies them with `DeviceLogApiProvider`, as it does for the firmware
 * screens and the mesh settings. Each call returns the `data` of the gateway's
 * `{ meta, data }` envelope unparsed; the card parses it with the platform's
 * own schema, so it reads one set of types whatever client carried it.
 */

import { createContext, useContext, type ReactNode } from 'react'

export interface DeviceLogApi {
  /** GET a path under `/api/v1` (`/nodes/{id}/log?limit=…`). */
  readonly get: (path: string) => Promise<unknown>
  /** POST, with no body, to a path under `/api/v1` (`/nodes/{id}/log/read`). */
  readonly post: (path: string) => Promise<unknown>
}

const DeviceLogApiContext = createContext<DeviceLogApi | null>(null)

export function DeviceLogApiProvider({
  api,
  children,
}: {
  readonly api: DeviceLogApi
  readonly children: ReactNode
}): ReactNode {
  return (
    <DeviceLogApiContext.Provider value={api}>
      {children}
    </DeviceLogApiContext.Provider>
  )
}

export function useDeviceLogApi(): DeviceLogApi {
  const api = useContext(DeviceLogApiContext)
  if (!api) {
    throw new Error(
      'The device log card needs a DeviceLogApiProvider above it (the app supplies its client).'
    )
  }
  return api
}
