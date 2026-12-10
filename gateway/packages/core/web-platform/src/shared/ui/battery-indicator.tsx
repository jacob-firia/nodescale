// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * BatteryIndicator Component
 *
 * Displays battery state of charge with icon and color coding.
 * Uses thermal colors for warning states per the design patterns.
 *
 * Shared by every route that shows a device's battery.
 */

import {
  Group,
  Text,
  ThemeIcon,
  Tooltip,
  useMantineTheme,
} from '@mantine/core'
import {
  IconBattery4,
  IconBattery3,
  IconBattery2,
  IconBattery1,
  IconBatteryOff,
} from '@tabler/icons-react'

export interface BatteryIndicatorProps {
  /** Battery state of charge (0-100%) from firmware */
  soc: number | null | undefined
  /** Show percentage value text */
  showLabel?: boolean
  /** Size variant */
  size?: 'sm' | 'md'
  /**
   * Neutralize the value (grayscale + reduced opacity) to signal it is stale —
   * e.g. when the device is offline and this is a last-known reading rather than
   * a live one. Removes the misleading live-status hue per ISA-101. Default false.
   */
  dimmed?: boolean
}

const SIZE_MAP = {
  sm: 'xs' as const,
  md: 'sm' as const,
}

const ICON_SIZE_MAP = {
  sm: 12,
  md: 14,
}

const TEXT_SIZE_MAP = {
  sm: 'sm' as const,
  md: 'md' as const,
}

/** Stale/offline treatment: neutralize hue and de-emphasize, but keep it legible. */
const DIMMED_STYLE = { filter: 'grayscale(1)', opacity: 0.6 } as const

interface BatteryConfig {
  icon: typeof IconBattery4
  color: string
  /** The base colour for a theme without the thermal palette extension. */
  fallbackColor: string
  label: string
}

function getBatteryConfig(soc: number | null | undefined): BatteryConfig {
  if (soc === null || soc === undefined) {
    return {
      icon: IconBatteryOff,
      color: 'gray',
      fallbackColor: 'gray',
      label: 'Unknown',
    }
  }

  if (soc >= 75)
    return {
      icon: IconBattery4,
      color: 'thermal-normal',
      fallbackColor: 'green',
      label: 'Good',
    }
  if (soc >= 40)
    return {
      icon: IconBattery3,
      color: 'thermal-normal',
      fallbackColor: 'green',
      label: 'OK',
    }
  if (soc >= 20)
    return {
      icon: IconBattery2,
      color: 'thermal-warning',
      fallbackColor: 'yellow',
      label: 'Low',
    }
  return {
    icon: IconBattery1,
    color: 'thermal-critical',
    fallbackColor: 'red',
    label: 'Critical',
  }
}

export function BatteryIndicator({
  soc,
  showLabel = false,
  size = 'sm',
  dimmed = false,
}: BatteryIndicatorProps) {
  const theme = useMantineTheme()
  const themeIconSize = SIZE_MAP[size]
  const iconSize = ICON_SIZE_MAP[size]
  const textSize = TEXT_SIZE_MAP[size]

  const config = getBatteryConfig(soc)
  const Icon = config.icon

  if (soc === null || soc === undefined) {
    return (
      <Text c="dimmed" size={textSize} opacity={0.6}>
        —
      </Text>
    )
  }

  const tooltipLabel = `${config.label} (${soc}%)`

  const indicator = (
    <Group
      gap="xs"
      align="center"
      aria-label={tooltipLabel}
      style={dimmed ? DIMMED_STYLE : undefined}
    >
      <ThemeIcon
        size={themeIconSize}
        // The thermal palette is an optional theme extension; a theme that
        // does not register it gets the base hue for the same grade.
        color={
          config.color in theme.colors ? config.color : config.fallbackColor
        }
        radius="sm"
      >
        <Icon size={iconSize} aria-hidden="true" />
      </ThemeIcon>
      {showLabel && (
        <Text ff="monospace" fw={500} size={textSize}>
          {soc}%
        </Text>
      )}
    </Group>
  )

  return (
    <Tooltip label={tooltipLabel} withArrow>
      {indicator}
    </Tooltip>
  )
}
