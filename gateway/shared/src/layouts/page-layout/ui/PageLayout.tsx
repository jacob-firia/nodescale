// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useRef } from 'react'
import { Box } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { PageHeader } from '../../../atoms/page-header/ui/PageHeader'
import type { PageHeaderProps } from '../../../atoms/page-header/ui/PageHeader'
import { useScrollDirection } from '../../../shared/hooks/useScrollDirection'

/** @deprecated Use usePageShell() hook + PageHeader component instead. */
export interface PageLayoutProps {
  /** Props forwarded to PageHeader (collapsed is managed internally) */
  header: Omit<PageHeaderProps, 'collapsed'>
  /** Height of the app shell's mobile header bar. Default: 60 */
  mobileHeaderHeight?: number
  children: React.ReactNode
}

/** @deprecated Use usePageShell() hook + PageHeader component instead. */
export function PageLayout({
  header,
  mobileHeaderHeight = 60,
  children,
}: PageLayoutProps) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const scrollDirection = useScrollDirection(scrollRef)
  const isMobile = useMediaQuery('(max-width: 48em)')

  const collapsed = isMobile === true && scrollDirection === 'down'

  return (
    <Box
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: isMobile ? `calc(100dvh - ${mobileHeaderHeight}px)` : '100dvh',
      }}
    >
      <PageHeader collapsed={collapsed} {...header} />
      <Box
        ref={scrollRef}
        style={{
          flex: 1,
          overflowY: 'auto',
          minHeight: 0,
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {children}
      </Box>
    </Box>
  )
}
