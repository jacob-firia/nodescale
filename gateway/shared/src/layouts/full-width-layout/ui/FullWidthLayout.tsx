// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSpacing } from '@mantine/core'
import { Stack } from '@mantine/core'

export interface FullWidthLayoutProps {
  children: React.ReactNode
  /** Gap between direct children. Default: 'md' */
  gap?: MantineSpacing
}

/**
 * Full-width content with responsive padding.
 * Use for tables, dashboards, and card grids.
 */
export function FullWidthLayout({
  children,
  gap = 'md',
}: FullWidthLayoutProps) {
  return (
    <Stack gap={gap} p={{ base: 'sm', sm: 'md' }}>
      {children}
    </Stack>
  )
}
