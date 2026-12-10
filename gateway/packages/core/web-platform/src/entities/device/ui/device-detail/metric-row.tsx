// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailMetricRow Component
 *
 * Compact label-value row for side sheet panels.
 */

import { Group, Text } from '@mantine/core'

interface DeviceDetailMetricRowProps {
  readonly label: string
  readonly children: React.ReactNode
}

/**
 * Compact metric row: uppercase label on left, value on right.
 */
export function DeviceDetailMetricRow({ label, children }: DeviceDetailMetricRowProps) {
  return (
    <Group justify="space-between" gap="xs">
      <Text size="xs" c="dimmed" tt="uppercase">
        {label}
      </Text>
      {children}
    </Group>
  )
}
