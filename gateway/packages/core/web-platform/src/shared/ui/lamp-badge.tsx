// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * LampBadge Component
 *
 * Displays a node lamp status (R/Y/G/Off) as a Badge pill.
 *
 * Follows the Color + Icon + Label pattern for accessibility.
 * Uses distinct shapes for each lamp state so color-blind users can
 * differentiate: Octagon (R), Triangle (Y), Circle (G), Dash (Off).
 *
 * A brand-neutral status atom (no device-kind vocabulary) — it lives in
 * `shared/ui` so a core list/map surface (assets, site-map) renders a device
 * lamp without importing a pack's entity.
 */

import { Badge } from '@mantine/core'
import {
  IconOctagonFilled,
  IconTriangleFilled,
  IconCircleFilled,
  IconCircleDashed,
} from '@tabler/icons-react'

export interface LampBadgeProps {
  /** Lamp status: R, Y, G, or Off */
  status: 'R' | 'Y' | 'G' | 'Off' | null | undefined
  /** Size variant */
  size?: 'sm' | 'md' | 'lg'
}

// Icon sizes for each badge size
const ICON_SIZE_MAP = {
  sm: 10,
  md: 12,
  lg: 14,
}

/**
 * Lamp configuration with Color + Icon + Label pattern
 * Icons provide shape differentiation for color-blind users:
 * - Red: Octagon (stop sign shape)
 * - Yellow: Triangle (warning shape)
 * - Green: Circle (normal/OK shape)
 * - Off: Dashed circle (inactive)
 */
const LAMP_CONFIG = {
  R: { color: 'red', label: 'Red', icon: IconOctagonFilled },
  Y: { color: 'yellow', label: 'Yellow', icon: IconTriangleFilled },
  G: { color: 'green', label: 'Green', icon: IconCircleFilled },
  Off: { color: 'gray', label: 'Off', icon: IconCircleDashed },
}

/**
 * Lamp status indicator as a Badge pill with color coding.
 */
export function LampBadge({ status, size = 'md' }: LampBadgeProps) {
  const lampStatus = status || 'Off'
  const config = LAMP_CONFIG[lampStatus]
  const Icon = config.icon
  const iconSize = ICON_SIZE_MAP[size]

  return (
    <Badge
      size={size}
      color={config.color}
      leftSection={<Icon size={iconSize} aria-hidden="true" />}
      role="status"
      aria-label={`Lamp: ${config.label}`}
    >
      {config.label}
    </Badge>
  )
}
