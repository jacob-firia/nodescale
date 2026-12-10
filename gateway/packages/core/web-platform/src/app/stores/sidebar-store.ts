// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Sidebar Store
 *
 * Manages desktop sidebar collapse state with localStorage persistence.
 * Mobile drawer state is managed locally in Layout component.
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'

// ============================================================================
// Types
// ============================================================================

interface SidebarState {
  /** Desktop sidebar expanded state (persisted) */
  desktopExpanded: boolean
  /** Toggle desktop sidebar expand/collapse */
  toggleDesktop: () => void
  /** Set desktop sidebar expanded state */
  setDesktopExpanded: (expanded: boolean) => void
}

// ============================================================================
// Store
// ============================================================================

export const useSidebarStore = create<SidebarState>()(
  persist(
    set => ({
      desktopExpanded: true,
      toggleDesktop: () =>
        set(state => ({ desktopExpanded: !state.desktopExpanded })),
      setDesktopExpanded: (expanded: boolean) =>
        set({ desktopExpanded: expanded }),
    }),
    {
      name: 'iot-sidebar-preferences',
    }
  )
)
