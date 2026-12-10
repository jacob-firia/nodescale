// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Aside Store
 *
 * Zustand store for managing AppShell.Aside panel state.
 * Pages can set aside content which renders in the layout's aside panel.
 * Supports both desktop (AppShell.Aside) and mobile (SnapSheet) rendering.
 */

import type { ReactNode } from 'react'
import { create } from 'zustand'

/** Default snap points: open (80vh cap), closed (0%) */
const DEFAULT_SNAP_POINTS = [0.8, 0]

interface AsideState {
  /** Whether the aside panel is open */
  open: boolean
  /** Title displayed in the aside header */
  title: string
  /** Content rendered in the aside panel */
  content: ReactNode | null
  /** Width of the aside panel in pixels (desktop) */
  width: number
  /** Snap points for mobile bottom sheet */
  snapPoints: number[]
  /** Initial snap point index for mobile (0=open, 1=closed) */
  initialSnap: number
  /** Height constraint for mobile bottom sheet */
  detent: 'full' | 'content'
  /** Open the aside panel with content */
  openAside: (options: {
    title: string
    content: ReactNode
    width?: number
    snapPoints?: number[]
    initialSnap?: number
    detent?: 'full' | 'content'
  }) => void
  /** Close the aside panel */
  closeAside: () => void
  /** Update the aside content without changing open state */
  setContent: (content: ReactNode) => void
  /** Reset the aside state (call on page unmount) */
  reset: () => void
}

const DEFAULT_STATE = {
  open: false,
  title: '',
  content: null,
  width: 384,
  snapPoints: DEFAULT_SNAP_POINTS,
  initialSnap: 0, // Start at open (capped by content-height)
  detent: 'content' as const,
}

export const useAsideStore = create<AsideState>()(set => ({
  ...DEFAULT_STATE,
  openAside: ({
    title,
    content,
    width = 384,
    snapPoints = DEFAULT_SNAP_POINTS,
    initialSnap = 0,
    detent = 'content',
  }) =>
    set({ open: true, title, content, width, snapPoints, initialSnap, detent }),
  closeAside: () => set({ open: false }),
  setContent: content => set({ content }),
  reset: () => set(DEFAULT_STATE),
}))
