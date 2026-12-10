// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * StatCell Component
 *
 * A centered label-over-value cell for use in stat rows / metric grids.
 * Displays a dimmed label above an arbitrary value, both horizontally centered.
 *
 * @example
 * <SimpleGrid cols={3}>
 *   <StatCell label="Signal" value={<Badge color="green">85%</Badge>} />
 *   <StatCell label="Battery" value={<Badge color="blue">70%</Badge>} />
 *   <StatCell label="FW" value={<Text size="sm" c="dimmed">1.2 / 2.0</Text>} />
 * </SimpleGrid>
 */

import { Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

export interface StatCellProps {
  /** Dimmed label displayed above the value */
  label: string
  /** Value content — can be a Badge, Text, or any ReactNode */
  value: ReactNode
}

export function StatCell({ label, value }: StatCellProps) {
  return (
    <Stack gap="xs" align="center">
      <Text size="xs" c="dimmed">{label}</Text>
      {value}
    </Stack>
  )
}
