// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * QueryClient Configuration
 *
 * Centralized TanStack Query client setup with MutationCache
 * for global toast notifications on mutations.
 */

import { MutationCache, QueryClient } from '@tanstack/react-query'

import { showSuccessToast } from './toast'
import { refreshAfterWrite } from './query/post-write-refresh'
import { subscribeRefreshOnEcho } from './query/refresh-on-echo'
// No global toasts for errors (auto-dismiss = data loss): a component handles
// its own error through mutation.error and a persistent Alert.

/**
 * Create a configured QueryClient instance.
 *
 * Features:
 * - Opt-in success toasts via meta.successMessage
 * - 1 minute stale time, single retry for queries
 *
 * Note: Error handling is NOT done globally:
 * errors should be displayed in persistent Alerts at the component level
 * using mutation.error state, NOT auto-dismissing toasts.
 */
function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 1000 * 60,
        retry: 1,
      },
    },
    mutationCache: new MutationCache({
      onSuccess: (_data, _variables, _context, mutation) => {
        const meta = mutation.options.meta

        // Every write that lands can move a fleet count or a device's
        // state, and asking each mutation to remember which surfaces show
        // them is how surfaces fall behind: the list is invisible from the
        // surface that goes stale, so nobody notices the omission until an
        // operator reads two answers that disagree. Refreshing by default
        // inverts that — a new mutation is correct with no boilerplate, and
        // being wrong requires opting out in writing.
        //
        // Deliberately before the toast return: a mutation that suppresses
        // its toast has said nothing about whether it changed the fleet.
        // `queryClient` below is assigned by the time any mutation can
        // succeed — the cache's callbacks only ever run after the client that
        // owns them exists.
        if (!meta?.skipPostWriteRefresh) {
          refreshAfterWrite(queryClient)
        }

        // Skip if explicitly disabled
        if (meta?.skipToast) return

        // Show success toast if message provided (opt-in)
        if (meta?.successMessage) {
          showSuccessToast(meta.successMessage)
        }
      },
      // Note: Error handling removed from global handler
      // NO toasts for errors (auto-dismiss = data loss)
      // Components should handle mutation.error with persistent Alert display
      onError: (error, _variables, _context, _mutation) => {
        // Log for debugging, but don't show toast
        console.error('[Mutation Error]', error)
      },
    }),
  })
}

/** Singleton QueryClient instance for the application */
export const queryClient = createQueryClient()

// The write refreshes the target; this refreshes the reported half when the
// device confirms it. Lives for the life of the app, like the client.
subscribeRefreshOnEcho(queryClient)
