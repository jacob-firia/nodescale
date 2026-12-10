// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Preferences Store
 *
 * Zustand store for BROWSER-LOCAL user preferences with localStorage
 * persistence. Display units (temperature/length) are NOT here — they
 * are site-wide config from GET /gateway/settings (see units-store.ts and
 * SettingsBootstrap), like timezone.
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type Theme = 'system' | 'light' | 'dark'

interface PreferencesState {
  theme: Theme
  setTheme: (theme: Theme) => void
  reset: () => void
}

const DEFAULT_STATE = {
  theme: 'system' as Theme,
}

export const usePreferencesStore = create<PreferencesState>()(
  persist(
    set => ({
      ...DEFAULT_STATE,
      setTheme: theme => set({ theme }),
      reset: () => set(DEFAULT_STATE),
    }),
    {
      name: 'iot-preferences',
    }
  )
)
