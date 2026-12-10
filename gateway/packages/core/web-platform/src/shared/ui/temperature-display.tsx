// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * TemperatureDisplay Component
 *
 * Displays temperature value with thermal color coding.
 * Respects user temperature unit preference (C/F).
 */

import { Text } from '@mantine/core'
import { useTemperatureFormatter } from '../hooks/use-temperature-formatter'
import { getTemperatureColorClass } from '../lib/temperature.utils'

export interface TemperatureDisplayProps {
  /** Temperature in Celsius (backend always sends Celsius) */
  readonly value: number | null | undefined
  /** Critical temperature threshold */
  readonly threshold?: number
  /** Show warning icon for values near threshold */
  readonly showWarning?: boolean
  /** Size variant */
  readonly size?: 'sm' | 'md' | 'lg'
  /** Whether to append the unit symbol (°C/°F). Defaults to true. */
  readonly showUnit?: boolean
}

/**
 * Temperature display with thermal color coding.
 * Converts to user's preferred unit automatically.
 */
export function TemperatureDisplay({
  value,
  threshold,
  showWarning = false,
  size = 'md',
  showUnit = true,
}: TemperatureDisplayProps) {
  const { display, format } = useTemperatureFormatter()
  const color = getTemperatureColorClass(value, threshold)

  // Show warning icon if within 5C of threshold (threshold comparison stays in Celsius)
  const isNearThreshold =
    showWarning &&
    value !== null &&
    value !== undefined &&
    threshold !== undefined &&
    value >= threshold - 5

  return (
    <Text span ff="'JetBrains Mono', monospace" fw={500} size={size} c={color}>
      {isNearThreshold && (
        <Text span mr="xs">
          ⚠️
        </Text>
      )}
      {showUnit ? display(value) : format(value)}
    </Text>
  )
}
