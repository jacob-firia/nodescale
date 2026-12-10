// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardTableFullBleed — full-bleeds a wizard-step DataTable out of
 * WizardSidebarLayout's `.scrollArea` 12px mobile gutter.
 *
 * Why this is needed: a wizard sets `WindowScrollProvider value={false}`, so a
 * DataTable inside it keeps the inner-scroll absolute *floating* header
 * rather than the L2 pages' window-scroll flow. That floating header's own 12px
 * padding then stacks on top of the `.scrollArea` gutter, leaving the table
 * doubly inset (~24px) versus the L2 table pages (which sit flush under their
 * sticky PageHeader). Negative `mx` cancels the side gutters and negative `mt`
 * cancels the top gutter, so the floating header + cards align flush to the
 * screen edges (0 sides, flush top under the sticky wizard header) — matching
 * the L2 tables.
 *
 * Mobile-only by construction: both margins reset to 0 at ≥sm, where the step
 * renders the centered, max-width desktop table (16px gutter, no floating
 * header). Desktop is therefore unchanged.
 *
 * The flex-column style lets the wrapped DataTable fill the step's height the
 * same way it does as a direct child of WizardStepCard.
 */

import type React from 'react'
import { Box } from '@mantine/core'

const FLEX_COLUMN_STYLE = {
  flex: 1,
  minHeight: 0,
  display: 'flex',
  flexDirection: 'column' as const,
} as const

export function WizardTableFullBleed({
  children,
}: {
  readonly children: React.ReactNode
}): React.ReactElement {
  return (
    <Box
      mx={{ base: '-sm', sm: 0 }}
      mt={{ base: '-sm', sm: 0 }}
      style={FLEX_COLUMN_STYLE}
    >
      {children}
    </Box>
  )
}
