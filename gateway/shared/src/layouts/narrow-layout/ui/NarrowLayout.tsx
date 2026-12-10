// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSpacing } from '@mantine/core'
import { Stack } from '@mantine/core'

export interface NarrowLayoutProps {
  children: React.ReactNode
  /** Max width of the content area. Default: 600 */
  maxWidth?: number
  /** Gap between direct children. Default: 'md' */
  gap?: MantineSpacing
}

/**
 * Constrains content to a max width, left-aligned.
 * Use for forms, wizards, auth, error, and placeholder pages.
 */
export function NarrowLayout({
  children,
  maxWidth = 600,
  gap = 'md',
}: NarrowLayoutProps) {
  return (
    <Stack gap={gap} w="100%" maw={maxWidth} p={{ base: 'sm', sm: 'md' }}>
      {children}
    </Stack>
  )
}
