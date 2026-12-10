// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Group, Box, Text } from '@mantine/core'
import {
  getPercentBars,
  getPercentColorClass,
  getPercentQuality,
} from '../../entities/device/model/device.rules'
import styles from './signal-bars.module.css'

/**
 * A device's mesh bars: its poll success, 0-100 %.
 *
 * Every caller passes the gateway's `signalStrength`, which is the share of
 * polls the device answered -- not an RSSI. There is no dBm mode on purpose:
 * reading this percentage on a dBm scale made 0 % look like a perfect signal.
 */
export interface SignalBarsProps {
  /** Poll success, 0-100 %. */
  strength: number | null | undefined
  /** Show text label */
  showLabel?: boolean
  /** Type of label to show: 'quality' for the grade word, 'value' for the percentage */
  labelType?: 'quality' | 'value'
  /** Size variant */
  size?: 'sm' | 'md' | 'lg'
  /**
   * Neutralize the value (grayscale + reduced opacity) to signal it is stale —
   * e.g. when the device is offline and this is a last-known reading rather than
   * a live one. Removes the misleading live-status hue per ISA-101. Default false.
   */
  dimmed?: boolean
}

const BAR_COUNT = 5

const SIZE_MAP = {
  sm: { width: 4, gap: 2, maxHeight: 8 },
  md: { width: 6, gap: 4, maxHeight: 12 },
  lg: { width: 8, gap: 4, maxHeight: 16 },
}

const TEXT_SIZE_MAP = {
  sm: 'xs' as const,
  md: 'sm' as const,
  lg: 'md' as const,
}

/** Stale/offline treatment: neutralize hue and de-emphasize, but keep it legible. */
const DIMMED_STYLE = { filter: 'grayscale(1)', opacity: 0.6 } as const

export function SignalBars({
  strength,
  showLabel = false,
  labelType = 'value',
  size = 'md',
  dimmed = false,
}: SignalBarsProps) {
  const bars = getPercentBars(strength)
  const color = getPercentColorClass(strength)
  const quality = getPercentQuality(strength)
  const sizeConfig = SIZE_MAP[size]
  const textSize = TEXT_SIZE_MAP[size]

  const labelText =
    labelType === 'value'
      ? strength != null
        ? `${Math.round(strength)}%`
        : '\u2014'
      : quality

  return (
    <Group
      gap="xs"
      align="center"
      wrap="nowrap"
      style={dimmed ? DIMMED_STYLE : undefined}
    >
      <Group
        gap={sizeConfig.gap}
        align="flex-end"
        role="img"
        aria-label={`Mesh: ${quality}`}
      >
        {Array.from({ length: BAR_COUNT }).map((_, index) => {
          const barHeight = ((index + 1) / BAR_COUNT) * sizeConfig.maxHeight
          const isActive = index < bars

          return (
            <Box
              key={index}
              w={sizeConfig.width}
              h={barHeight}
              className={styles.bar}
              style={{
                backgroundColor: isActive
                  ? `var(--mantine-color-${color.replace('.', '-')})`
                  : 'var(--mantine-color-default-border)',
              }}
            />
          )
        })}
      </Group>
      {showLabel && (
        <Text size={textSize} ff="monospace" fw={500}>
          {labelText}
        </Text>
      )}
    </Group>
  )
}
