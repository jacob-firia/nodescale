// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box } from '@mantine/core'

export interface FullBleedLayoutProps {
  children: React.ReactNode
}

/**
 * Zero-padding layout that fills remaining viewport height.
 * Content manages its own scrolling (map pan/zoom, iframe scroll, panel controls).
 * Use for maps, embedded iframes, and interactive control panels.
 */
export function FullBleedLayout({ children }: FullBleedLayoutProps) {
  return (
    <Box style={{ flex: 1, minHeight: 0, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
      {children}
    </Box>
  )
}
