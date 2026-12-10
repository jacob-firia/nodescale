// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MetricRow Component
 *
 * Compact label-value row for side sheet panels.
 */

import { Group, Text } from '@mantine/core'

interface MetricRowProps {
  label: string
  children: React.ReactNode
}

/**
 * Compact metric row: uppercase label on left, value on right.
 */
export function MetricRow({ label, children }: MetricRowProps) {
  return (
    <Group justify="space-between" gap="xs">
      <Text size="xs" c="dimmed" tt="uppercase">
        {label}
      </Text>
      {children}
    </Group>
  )
}
