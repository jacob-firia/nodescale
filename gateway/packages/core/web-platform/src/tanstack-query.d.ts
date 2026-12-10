// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * TanStack Query Type Augmentation
 *
 * Extends mutation meta to support global toast notifications.
 */

import '@tanstack/react-query'

declare module '@tanstack/react-query' {
  interface Register {
    mutationMeta: {
      /** Message to display on success (opt-in) */
      successMessage?: string
      /** Override the error message extracted from the error */
      errorMessage?: string
      /** Skip global toast handling for this mutation */
      skipToast?: boolean
      /**
       * Skip the default post-write refresh: fleet aggregates (counts, mode
       * distribution, pack totals) and device state (view models, node
       * lists, per-device reads). See `shared/lib/query/post-write-refresh`.
       *
       * Opt out only for a mutation that provably cannot change any of them —
       * a gateway network operation whose result arrives later, a UI
       * preference — and say which one it is at the call site. The default is
       * to refresh, because the failure mode of forgetting is a screen that
       * contradicts itself after the operator's own write, and the cost of
       * refreshing unnecessarily is a request per surface actually on screen.
       */
      skipPostWriteRefresh?: boolean
    }
  }
}
