// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSpacing } from '@mantine/core'
import { Grid } from '@mantine/core'

export interface TwoColumnLayoutProps {
  children: React.ReactNode
  /** Sidebar content (right on desktop, below on mobile) */
  sidebar: React.ReactNode
  /** Gap between columns. Default: 'lg' */
  gap?: MantineSpacing
  /** Max total width. Default: none */
  maxWidth?: number
  /** Show sidebar before main content on mobile. Default: false */
  sidebarFirst?: boolean
}

/**
 * Two-column layout: 2/3 primary + 1/3 sidebar.
 * Collapses to single column on mobile (< 48em).
 * Use for entity detail pages.
 */
export function TwoColumnLayout({
  children,
  sidebar,
  gap = 'lg',
  maxWidth,
  sidebarFirst = false,
}: TwoColumnLayoutProps) {
  return (
    <Grid
      gutter={gap}
      p={{ base: 'sm', sm: 'md' }}
      maw={maxWidth}
    >
      <Grid.Col
        span={{ base: 12, sm: 8 }}
        order={{ base: sidebarFirst ? 2 : 1, sm: 1 }}
      >
        {children}
      </Grid.Col>
      <Grid.Col
        span={{ base: 12, sm: 4 }}
        order={{ base: sidebarFirst ? 1 : 2, sm: 2 }}
      >
        {sidebar}
      </Grid.Col>
    </Grid>
  )
}
