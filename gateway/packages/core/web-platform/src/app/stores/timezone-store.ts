// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Timezone Store
 *
 * Single source of truth for the active site timezone and its
 * "configured" flag. Components that call useFormattedTimestamp() subscribe
 * here and re-render automatically when the site timezone is updated.
 *
 * A store-level subscribe bridge mirrors every timezone change synchronously
 * into the shared @iot/ui module-level variable (`currentTimezone`). This
 * bridge lives here — on the app-store side — because the reverse dependency
 * direction (shared importing this app store) is forbidden by the
 * feature-sliced layering rules.
 *
 * No persistence — timezone is always re-read from GET /gateway/settings on
 * load. A stale cached timezone would show wrong times if the site's setting
 * changes between sessions.
 */
import { create } from 'zustand'
import { setCurrentTimezone } from '../../shared/lib/timestamp'

interface TimezoneState {
  timezone: string
  isConfigured: boolean
  setTimezone: (tz: string, isConfigured: boolean) => void
}

export const useTimezoneStore = create<TimezoneState>()(set => ({
  timezone: 'UTC',
  isConfigured: false,
  setTimezone: (tz: string, isConfigured: boolean) =>
    set({ timezone: tz, isConfigured }),
}))

// Bridge: synchronously mirror every timezone change into the shared module
// variable so the Timestamp formatter cache is fresh before any React consumer
// re-renders. Zustand calls plain subscribe listeners synchronously on setState,
// before React reconciles — this ordering guarantee is required.
// Only call setCurrentTimezone when the timezone value actually changes, to
// avoid redundant cache-busting when only isConfigured flips.
useTimezoneStore.subscribe((state, prevState) => {
  if (state.timezone !== prevState.timezone) {
    setCurrentTimezone(state.timezone)
  }
})

/**
 * Selector hook: returns true when the gateway has an explicitly configured
 * timezone (even if that timezone happens to be 'UTC'). Returns false when
 * the gateway has never been configured — i.e. when the fallback chain
 * resolved through the browser timezone or the hard-coded 'UTC' default.
 */
export const useTimezoneIsConfigured = (): boolean =>
  useTimezoneStore(s => s.isConfigured)
