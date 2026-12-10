// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineColor } from '@mantine/core'
import { Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

const SIZE_MAP = {
  sm: 'lg',
  md: 'xl',
  lg: '2xl',
} as const

export interface StatValueProps {
  value: ReactNode
  label: string
  color?: MantineColor
  size?: 'sm' | 'md' | 'lg'
}

export function StatValue({
  value,
  label,
  color,
  size = 'md',
}: StatValueProps): React.ReactElement {
  return (
    <Stack gap="xs" align="center">
      <Text size={SIZE_MAP[size]} fw={700} {...(color && { c: color })}>
        {value}
      </Text>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
    </Stack>
  )
}
