// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceFreshnessIndicator
 *
 * Renders the server-computed freshness tier as a Color + Icon + Label
 * badge (ISA-101 "going gray"): good = normal "Live", stale = muted "Last known",
 * bad = offline. The tier is decided by the gateway (`vm.quality`) against its own
 * clock, so every operator sees the same state; this component only renders it and
 * does no client-side time math.
 */

import { Badge, Tooltip } from '@mantine/core'
import { IconCircleDashed, IconCircleFilled } from '@tabler/icons-react'

import {
  qualityPresentation,
  type DeviceQuality,
} from '../model/device-quality'

export interface DeviceFreshnessIndicatorProps {
  /** Server-computed freshness tier (`vm.quality`). */
  quality: DeviceQuality
  /** Show the text label (default true). */
  showLabel?: boolean
  /** Size variant. */
  size?: 'sm' | 'md'
}

export function DeviceFreshnessIndicator({
  quality,
  showLabel = true,
  size = 'sm',
}: DeviceFreshnessIndicatorProps) {
  const { color, label } = qualityPresentation(quality)
  const Icon = quality === 'good' ? IconCircleFilled : IconCircleDashed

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
