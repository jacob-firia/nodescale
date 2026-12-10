// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Backend Health Store
 *
 * Tracks whether the gateway backend is reachable by observing real API
 * request outcomes in fetchJson (api-client.ts). After 3 consecutive
 * network-level failures, reports the backend as down.
 *
 * There are no periodic /api/health requests during normal operation.
 *
 * Accessed outside React via useBackendHealthStore.getState() (same
 * pattern as useEmbeddingStore).
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'

const FAILURE_THRESHOLD = 3

// Heartbeat for Caddy's maintenance.html. recordSeen() stamps lastSeenAt on
// every successful API round-trip; this throttle caps the resulting persist
// writes to one per interval (the maintenance page only renders HH:MM, so a
// coarse stamp is fine).
const HEARTBEAT_THROTTLE_MS = 15_000

interface BackendHealthStore {
  isBackendDown: boolean
  downSince: Date | null
  failureCount: number
  /** Set when recovery redirect is in progress — locks out recordFailure */
  redirecting: boolean
  /**
   * Epoch ms of the last successful gateway round-trip. Persisted — and ONLY
   * this field, see partialize — so Caddy's maintenance.html, running in a
   * torn-down SPA context, can show "last connected at HH:MM".
   */
  lastSeenAt: number | null
  recordSuccess: () => void
  recordFailure: () => void
  /** Stamp lastSeenAt (throttled). Called by fetchJson on every <500 response. */
  recordSeen: () => void
  /** Called by MaintenanceGate when initiating the redirect to /login */
  beginRedirect: () => void
}

export const useBackendHealthStore = create<BackendHealthStore>()(
  persist(
    (set, get) => ({
      isBackendDown: false,
      downSince: null,
      failureCount: 0,
      redirecting: false,
      lastSeenAt: null,

      recordSuccess: () => {
        const { isBackendDown, failureCount } = get()
        if (isBackendDown || failureCount > 0) {
          set({ isBackendDown: false, downSince: null, failureCount: 0 })
        }
      },

      recordFailure: () => {
        const { failureCount, isBackendDown, redirecting } = get()
        if (redirecting) return

        const count = failureCount + 1

        if (count >= FAILURE_THRESHOLD && !isBackendDown) {
          set({
            failureCount: count,
            isBackendDown: true,
            downSince: new Date(),
          })
        } else {
          set({ failureCount: count })
        }
      },

      recordSeen: () => {
        const { lastSeenAt } = get()
        const now = Date.now()
        if (lastSeenAt !== null && now - lastSeenAt < HEARTBEAT_THROTTLE_MS) {
          return
        }
        set({ lastSeenAt: now })
      },

      beginRedirect: () => {
        set({ redirecting: true })
      },
    }),
    {
      name: 'iot-backend-health',
      // Persist ONLY lastSeenAt. isBackendDown / downSince / failureCount /
      // redirecting are live state — rehydrating them would resurrect a stale
      // outage on the next page load.
      partialize: state => ({ lastSeenAt: state.lastSeenAt }),
    }
  )
)
