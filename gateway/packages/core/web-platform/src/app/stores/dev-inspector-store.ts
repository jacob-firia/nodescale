// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dev Inspector Store
 *
 * Zustand store for the console-toggled event log sidebar.
 * Both open state and width are persisted to localStorage.
 * Storage writes are debounced to avoid thrashing during drag resize.
 */

import { create } from 'zustand'
import { persist, createJSONStorage } from 'zustand/middleware'

const MIN_WIDTH = 350
const MAX_WIDTH = 800
const DEFAULT_WIDTH = 500
const STORAGE_DEBOUNCE_MS = 300

function createDebouncedStorage() {
  let timeoutId: ReturnType<typeof setTimeout> | undefined

  return {
    getItem: (name: string) => localStorage.getItem(name),
    setItem: (name: string, value: string) => {
      clearTimeout(timeoutId)
      timeoutId = setTimeout(() => {
        localStorage.setItem(name, value)
      }, STORAGE_DEBOUNCE_MS)
    },
    removeItem: (name: string) => localStorage.removeItem(name),
  }
}

interface DevInspectorState {
  open: boolean
  width: number
  toggle: () => void
  close: () => void
  setWidth: (width: number) => void
}

export const useDevInspectorStore = create<DevInspectorState>()(
  persist(
    set => ({
      open: false,
      width: DEFAULT_WIDTH,
      toggle: () => set(s => ({ open: !s.open })),
      close: () => set({ open: false }),
      setWidth: (width: number) =>
        set({ width: Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, width)) }),
    }),
    {
      name: 'iot-dev-inspector',
      partialize: s => ({ open: s.open, width: s.width }),
      storage: createJSONStorage(() => createDebouncedStorage()),
    }
  )
)
