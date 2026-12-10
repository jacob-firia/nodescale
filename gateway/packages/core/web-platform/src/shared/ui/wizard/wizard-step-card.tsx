// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardStepCard - Content wrapper for wizard steps
 *
 * Provides centered layout with max-width on desktop (via scrollArea's align-items: center)
 * and full-width layout on mobile. Used inside WizardSidebarLayout's content area.
 */

import type React from 'react'
import type { MantineSpacing } from '@mantine/core'
import { Box } from '@mantine/core'

interface WizardStepCardProps {
  /** Max width for content (default: 800px, applied at md breakpoint) */
  maxWidth?: number | string
  /** Padding around content */
  p?: MantineSpacing
  /** Enable internal scrolling — use when content has natural height rather than filling the viewport */
  scrollable?: boolean
  /** Content */
  children: React.ReactNode
}

const flexStyles = {
  display: 'flex',
  flexDirection: 'column' as const,
  flex: 1,
  minHeight: 0,
  width: '100%',
}

export function WizardStepCard({
  maxWidth = 800,
  p,
  scrollable = false,
  children,
}: WizardStepCardProps): React.ReactElement {
  return (
    <Box
      p={p}
      maw={{ md: maxWidth }}
      style={scrollable ? { ...flexStyles, overflowY: 'auto' } : flexStyles}
    >
      {children}
    </Box>
  )
}
