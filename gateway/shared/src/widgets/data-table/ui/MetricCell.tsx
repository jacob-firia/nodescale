// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MetricCell Component
 *
 * A label-value pair for use inside DataCard.Metrics.
 * Standardizes label styling (xs, dimmed, uppercase) and value alignment.
 */

import { Stack, Text } from '@mantine/core'

interface MetricCellProps {
  label: string
  children: React.ReactNode
  /** Center-align the metric (default: true for grid cells) */
  align?: 'center' | 'flex-start'
}

export function MetricCell({ label, children, align = 'center' }: MetricCellProps) {
  return (
    <Stack gap="xs" align={align}>
      <Text size="xs" c="dimmed">{label}</Text>
      {children}
    </Stack>
  )
}
