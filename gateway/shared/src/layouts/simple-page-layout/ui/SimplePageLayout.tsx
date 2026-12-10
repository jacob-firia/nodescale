// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SimplePageLayout — L2 section layout for standalone pages.
 *
 * Provides PageHeader (title, optional breadcrumbs/actions) + scroll container.
 * Used by route tree to wrap pages that don't need tabs (Dashboard, Settings, etc.).
 *
 * Two scroll models (see usePageShell):
 * - **Desktop / non-mobile**: the inner content Box owns the scroll (height-capped).
 * - **Mobile**: the document scrolls — the PageHeader is sticky beneath the fixed
 *   app header and content flows down the page, so iOS 26 Safari composites it
 *   behind the translucent bottom toolbar. WindowScrollProvider lets DataTables
 *   inside the page flow their rows into that document scroll too.
 */

import { Outlet } from 'react-router-dom'
import { Box } from '@mantine/core'
import { PageHeader } from '../../../atoms/page-header'
import { usePageShell } from '../../../shared/hooks/usePageShell'
import { WindowScrollProvider } from '../../../shared/contexts'

const DEFAULT_MOBILE_HEADER_HEIGHT = 52

// Mobile (document-scroll) content: flows into the page; the transparent
// safe-area bottom pad keeps the last item above the home indicator while
// content still bleeds to the physical edge and refracts through the bar.
const WINDOW_CONTENT_STYLE = {
  flex: 1,
  display: 'flex',
  flexDirection: 'column',
  paddingBottom:
    'calc(var(--mantine-spacing-md) + env(safe-area-inset-bottom, 0px))',
} as const

// Desktop (container-scroll) content: the inner Box owns the scroll. No scroll
// anchoring — the collapsing PageHeader above resizes this box, and anchor
// adjustments would feed the scroll-direction logic phantom deltas at the
// bottom of the page.
const CONTAINER_SCROLL_STYLE = {
  flex: 1,
  overflowY: 'auto',
  overscrollBehavior: 'contain',
  overflowAnchor: 'none',
  minHeight: 0,
  display: 'flex',
  flexDirection: 'column',
} as const

export interface SimplePageLayoutProps {
  title: string
  breadcrumbs?: React.ReactNode
  backButton?: { label: string; to: string; inline?: boolean }
  description?: React.ReactNode
  actions?: React.ReactNode
  /** Mobile AppShell header height for viewport calculation (default: 52) */
  mobileHeaderHeight?: number
}

export function SimplePageLayout({
  title,
  breadcrumbs,
  backButton,
  description,
  actions,
  mobileHeaderHeight = DEFAULT_MOBILE_HEADER_HEIGHT,
}: SimplePageLayoutProps) {
  const { scrollRef, collapsed, height, windowScroll } = usePageShell(
    mobileHeaderHeight,
    { windowScroll: true }
  )

  // Sticky beneath the fixed app header (which occupies the top `mobileHeaderHeight`
  // px): `top` must equal that height so the PageHeader pins just below it rather
  // than sliding underneath at top:0. PageHeader paints an opaque panel surface,
  // so content scrolls behind it.
  const stickyHeaderStyle = {
    position: 'sticky',
    top: mobileHeaderHeight,
    zIndex: 100,
  } as const

  const header = (
    <PageHeader
      collapsed={collapsed}
      title={title}
      breadcrumbs={breadcrumbs}
      backButton={backButton}
      description={description}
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
          ref={windowScroll ? undefined : scrollRef}
          style={windowScroll ? WINDOW_CONTENT_STYLE : CONTAINER_SCROLL_STYLE}
        >
          <Outlet />
        </Box>
      </Box>
    </WindowScrollProvider>
  )
}
