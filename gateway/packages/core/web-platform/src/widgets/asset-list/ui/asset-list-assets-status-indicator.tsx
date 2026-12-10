// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * StatusIndicator Component
 *
 * Displays node status with colored indicator.
 *
 * Follows the Color + Icon + Label pattern for accessibility.
 * Uses distinct shapes for each status to ensure color-blind users can differentiate.
 *
 * ISA-101 Compliance:
 * - No continuous pulsing animation (causes operator fatigue)
 * - Unacknowledged alarms shown with static glow effect instead
 */

import { Group, ThemeIcon, Text, Tooltip } from '@mantine/core'
import type { NodeStatusEnum } from '../../../shared/api/generated/types.gen'
import {
  NODE_STATUS_CONFIG,
  type NodeStatusKey,
} from '../../../entities/node/ui/node-status-config'
import { useAssetStatusLabels } from './asset-list-status-labels.context'

export interface StatusIndicatorProps {
  device: {
    nodeStatus: NodeStatusEnum
    hasUnacknowledged: boolean
  }
  showLabel?: boolean
  size?: 'sm' | 'md' | 'lg'
}

// Map component sizes to ThemeIcon sizes
const SIZE_MAP = {
  sm: 'xs' as const,
  md: 'sm' as const,
  lg: 'md' as const,
}

// Icon sizes for each component size
const ICON_SIZE_MAP = {
  sm: 12,
  md: 14,
  lg: 16,
}

/**
 * Status indicator with color, icon, and label.
 * Unacknowledged alarms get a static glow effect (not animated per ISA-101).
 */
export function StatusIndicator({
  device,
  showLabel = true,
  size = 'md',
}: StatusIndicatorProps) {
  const { nodeStatus, hasUnacknowledged } = device

  const config = NODE_STATUS_CONFIG[nodeStatus as NodeStatusKey]
  const label =
    useAssetStatusLabels()[nodeStatus as NodeStatusKey] ?? config.label
  const thermalColor = config.color
  const themeIconSize = SIZE_MAP[size]
  const iconSize = ICON_SIZE_MAP[size]
  const Icon = config.icon

  const tooltipLabel = `${label}${hasUnacknowledged ? ' (unacknowledged)' : ''}`

  const indicator = (
    <ThemeIcon
      size={themeIconSize}
      radius="xl"
      color={thermalColor}
      variant="filled"
      style={
        hasUnacknowledged
          ? {
              boxShadow: `0 0 0 2px var(--mantine-color-${thermalColor}-3)`,
            }
          : undefined
      }
      // ThemeIcon renders a plain <div>, and `aria-label` on a role-less
      // element is prohibited (axe `aria-prohibited-attr`) — AT drops it, so the
      // status went unannounced. `role="img"` is the role this actually is: a
      // graphic whose meaning is its label.
      role="img"
      aria-label={`Status: ${tooltipLabel}`}
    >
      <Icon size={iconSize} aria-hidden="true" />
    </ThemeIcon>
  )

  return showLabel ? (
    <Group gap="xs" align="center">
      {indicator}
      <Text size="sm">{label}</Text>
    </Group>
  ) : (
    <Tooltip label={tooltipLabel} withArrow>
      {indicator}
    </Tooltip>
  )
}
