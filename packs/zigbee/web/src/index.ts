// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Zigbee pack's console page, as a `WebPack`: one route, `/zigbee`, and
 * one rail entry, shown while the gateway's 2.4 GHz radio runs Zigbee.
 *
 * Each console knows its API base and its user its own way, so it passes them
 * in: `apiBase` (the gateway's `/api`, with any proxy prefix) and `useRole`, a
 * hook answering the signed-in user's role (owner, operator or viewer), or
 * null when it isn't known.
 */

import type { Role } from '@iot/web-platform/shared/lib/roles'
import { createElement } from 'react'
import { IconTopologyStar3 } from '@tabler/icons-react'
import type { NavContext, WebPack } from '@iot/web-platform'

import { createZigbeeApi } from './api'

export { createZigbeeApi, ZigbeeApiError, type ZigbeeApi } from './api'

export interface ZigbeeWebPackOptions {
  /** The gateway's `/api`, read on every call. */
  readonly apiBase: () => string
  /** The signed-in user's role, or null when unknown; a React hook. */
  readonly useRole: () => Role | null
}

/** The page's path. */
export const ZIGBEE_PATH = '/zigbee'

/** Whether the rail shows the page: while the 2.4 GHz radio runs Zigbee. */
export function zigbeeRunning(context: NavContext): boolean {
  return context.radios.some(
    r => r.radio === '2p4ghz' && r.protocol === 'zigbee'
  )
}

export function zigbeeWebPack(options: ZigbeeWebPackOptions): WebPack {
  const api = createZigbeeApi(options.apiBase)
  return {
    id: 'zigbee',
    routes: [
      {
        path: ZIGBEE_PATH,
        // The page's code loads the first time it is visited.
        lazy: async () => {
          const { ZigbeePage } = await import('./zigbee.page')
          function ZigbeeRoute() {
            return createElement(ZigbeePage, {
              api,
              userRole: options.useRole(),
            })
          }
          return { Component: ZigbeeRoute }
        },
      },
    ],
    navSections: [
      {
        id: 'zigbee',
        label: 'Zigbee',
        items: [
          {
            path: ZIGBEE_PATH,
            label: 'Zigbee',
            icon: IconTopologyStar3,
            visibleWhen: zigbeeRunning,
          },
        ],
      },
    ],
  }
}
