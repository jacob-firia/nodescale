// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SiteMapLocationNotSet
 *
 * The notice a site map shows when the site location was never set. The map
 * then draws no gateway, because there is no true place to draw it, and this
 * says why instead of leaving the gateway silently missing.
 */

import { Alert, Paper, Text } from '@mantine/core'
import { IconMapPinOff } from '@tabler/icons-react'

import { useGatewaySettings } from '../../../entities/settings/api/settings.queries'
import { LOCATION_NOT_SET } from '../../../shared/lib/site-location'

const NOTICE_STYLE = {
  position: 'absolute' as const,
  left: 'var(--mantine-spacing-md)',
  top: 'var(--mantine-spacing-md)',
  // Clear of the control column (up to 44 px buttons on a phone, plus padding).
  right: 92,
  maxWidth: 360,
  zIndex: 500,
} as const

export function SiteMapLocationNotSet(): React.ReactElement | null {
  const { data: settings } = useGatewaySettings()
  if (!settings || settings.locationSet) return null

  // The light alert tint is translucent; the paper keeps it readable over
  // map tiles.
  return (
    <Paper shadow="sm" radius="md" style={NOTICE_STYLE}>
      <Alert
        color="yellow"
        variant="light"
        title={LOCATION_NOT_SET}
        icon={<IconMapPinOff size={16} aria-hidden="true" />}
      >
        <Text size="sm">
          The gateway is not on the map until the site location is set in
          Settings.
        </Text>
      </Alert>
    </Paper>
  )
}
