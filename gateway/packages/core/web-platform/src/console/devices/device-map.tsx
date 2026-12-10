// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Box } from '@mantine/core'
import {
  SiteMapPageContainer,
  type SiteMapDeviceLink,
} from '../../widgets/site-map-viewer'

import { deviceDetailPath } from '../device/device-routes'
import { GatewayMapSummary } from '../dashboard/tiles'

/** "Go to Device" opens the console's device page, and comes back to the map. */
const DEVICE_LINK: SiteMapDeviceLink = {
  path: deviceDetailPath,
  from: { label: 'Site Map', to: '/devices/map' },
}

/** A node whose setup is not finished is drawn as "Setup", the console's word for it. */
const STATUS_LABELS = { pending: 'Setup' } as const

/**
 * The Site Map page: the platform's map, filling the page to the
 * window's edges (the page bleeds it past the content padding), opening framed
 * to the gateway and every sensor, clear of the map's controls. Selecting a
 * device opens its panel (status, Go to Device, Edit Position, Place at My
 * Location) in the shell's side panel; selecting the gateway opens its panel,
 * the dashboard's Gateway and Mesh Network cards condensed, above the site's
 * position and Edit Position, which moves the site's location.
 */
export default function DeviceMap(): ReactElement {
  return (
    <Box style={{ flex: 1, minHeight: 0, display: 'flex', overflow: 'hidden' }}>
      <SiteMapPageContainer
        deviceLink={DEVICE_LINK}
        gatewaySummary={GatewayMapSummary}
        openOn="fleet"
        statusLabels={STATUS_LABELS}
      />
    </Box>
  )
}
