// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * OnlineIndicator Component
 *
 * Displays online/offline status as a simple badge.
 * Follows the Color + Icon + Label pattern for accessibility.
 */

import { Badge, Tooltip } from '@mantine/core'
import { IconCircleFilled, IconCircleDashed } from '@tabler/icons-react'

export interface OnlineIndicatorProps {
  /** Whether the device is online */
  online: boolean
  /** Show text label */
  showLabel?: boolean
  /** Size variant */
  size?: 'sm' | 'md'
}

/**
 * Online/offline status indicator.
 */
export function OnlineIndicator({
  online,
  showLabel = true,
  size = 'sm',
}: OnlineIndicatorProps) {
  const label = online ? 'Online' : 'Offline'
  const color = online ? 'green' : 'thermal-offline'
  const Icon = online ? IconCircleFilled : IconCircleDashed

  const badge = (
    <Badge
      size={size}
      color={color}
      leftSection={<Icon size={10} aria-hidden="true" />}
      role="status"
      aria-label={label}
    >
      {showLabel ? label : null}
    </Badge>
  )

  return showLabel ? (
    badge
  ) : (
    <Tooltip label={label} withArrow>
      {badge}
    </Tooltip>
  )
}
