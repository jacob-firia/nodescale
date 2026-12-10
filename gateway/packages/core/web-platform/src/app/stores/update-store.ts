// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Update Store
 *
 * Tracks whether THIS tab is performing an operator-initiated gateway software update
 * (Settings → Software → Update). The version watcher (`version-signal.ts`) reads this to
 * suppress its "A newer version is available" notice on the tab that already owns the
 * UpdateDialog ("the dashboard will reconnect automatically") — the watcher is the backstop
 * for everyone *else's* tabs.
 *
 * Non-persisted by design: an in-flight update must NOT survive the reload it triggers
 * (same rationale as the live fields in backend-health-store). Accessed outside React
 * via `useUpdateStore.getState()` where needed.
 */

import { create } from 'zustand'

interface UpdateStore {
  /** True while an operator-initiated gateway update is in flight on this tab. */
  updateInProgress: boolean
  setUpdateInProgress: (value: boolean) => void
}

export const useUpdateStore = create<UpdateStore>()(set => ({
  updateInProgress: false,
  setUpdateInProgress: (value: boolean) => set({ updateInProgress: value }),
}))
