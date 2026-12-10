// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Generic layout for tabbed sections.
 *
 * Driven by declarative config (title, basePath, tabs) passed as props.
 * Renders PageHeader with tabs and <Outlet /> for child route content.
 *
 * Replaces per-section wrapper files, one per product section, that were
 * structurally identical.
 *
 * Tabs may declare a `visibleWhen` predicate; pass a `visibilityContext`
 * object and the layout will filter tabs against it before rendering.
 *
 * Scroll model mirrors SimplePageLayout (see usePageShell): desktop scrolls an
 * inner container; mobile scrolls the document (sticky PageHeader + flowing
 * content) so iOS 26 Safari composites content behind the bottom toolbar.
 */

import { useId, useMemo } from 'react'
import { Outlet } from 'react-router-dom'
import { Box } from '@mantine/core'
import type { PageHeaderTab } from '../../../atoms/page-header'
import { PageHeader } from '../../../atoms/page-header'
import { usePageShell } from '../../../shared/hooks/usePageShell'
import { useUrlTabs } from '../../../shared/hooks/useUrlTabs'
import { WindowScrollProvider } from '../../../shared/contexts'

const DEFAULT_MOBILE_HEADER_HEIGHT = 52

// See SimplePageLayout for the rationale behind these two style objects.
const WINDOW_CONTENT_STYLE = {
  flex: 1,
  display: 'flex',
  flexDirection: 'column',
  paddingBottom:
    'calc(var(--mantine-spacing-md) + env(safe-area-inset-bottom, 0px))',
} as const

const CONTAINER_SCROLL_STYLE = {
  flex: 1,
  overflowY: 'auto',
  overscrollBehavior: 'contain',
  overflowAnchor: 'none',
  minHeight: 0,
  display: 'flex',
  flexDirection: 'column',
} as const

/**
 * A tab with an optional visibility predicate.
 * The predicate receives an untyped context; consumers define the shape.
 */
export type TabbedSectionTab = PageHeaderTab & {
  readonly visibleWhen?: (ctx: Record<string, unknown>) => boolean
}

export interface TabbedSectionLayoutProps {
  /** Section title for PageHeader */
  title: string
  /** URL base path for tab routing (e.g. '/on-guard') */
  basePath: string
  /** Tab definitions */
  tabs: readonly TabbedSectionTab[]
  /** Mobile AppShell header height for viewport calculation (default: 52) */
  mobileHeaderHeight?: number
  /** Optional action elements rendered in PageHeader Zone 2 (right side) */
  actions?: React.ReactNode
  /**
   * Runtime visibility context. Each `tab.visibleWhen` predicate is evaluated
   * against this object. Tabs without `visibleWhen` are always rendered.
   */
  visibilityContext?: Record<string, unknown>
}

export function TabbedSectionLayout({
  title,
  basePath,
  tabs,
  mobileHeaderHeight = DEFAULT_MOBILE_HEADER_HEIGHT,
  actions,
  visibilityContext,
}: TabbedSectionLayoutProps) {
  const visibleTabs = useMemo(
    () =>
      tabs.filter(
        t => !t.visibleWhen || t.visibleWhen(visibilityContext ?? {})
      ),
    [tabs, visibilityContext]
  )
  const { activeTab, onTabChange } = useUrlTabs(basePath, visibleTabs)
  // The region the tabs switch; every tab names it in `aria-controls`.
  const contentId = useId()
  const { scrollRef, collapsed, height, windowScroll } = usePageShell(
    mobileHeaderHeight,
    { windowScroll: true }
  )

  // Sticky beneath the fixed app header (top:mobileHeaderHeight); see SimplePageLayout.
  const stickyHeaderStyle = {
    position: 'sticky',
    top: mobileHeaderHeight,
    zIndex: 100,
  } as const

  const header = (
    <PageHeader
      collapsed={collapsed}
      title={title}
      tabs={visibleTabs}
      activeTab={activeTab}
      onTabChange={onTabChange}
      tabsControl={contentId}
      actions={actions}
    />
  )

  return (
    <WindowScrollProvider value={windowScroll}>
      <Box
        style={
          windowScroll
            ? { display: 'flex', flexDirection: 'column', minHeight: height }
            : { display: 'flex', flexDirection: 'column', height }
        }
      >
        {windowScroll ? <Box style={stickyHeaderStyle}>{header}</Box> : header}
        <Box
          id={contentId}
          ref={windowScroll ? undefined : scrollRef}
          style={windowScroll ? WINDOW_CONTENT_STYLE : CONTAINER_SCROLL_STYLE}
        >
          <Outlet />
        </Box>
      </Box>
    </WindowScrollProvider>
  )
}
