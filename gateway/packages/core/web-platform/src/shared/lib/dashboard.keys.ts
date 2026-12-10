// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dashboard Query Key Factory
 *
 * Promoted to shared/lib — used by the dashboard, settings and several product pages.
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const dashboardKeys = {
  all: ['dashboard'] as const,
  status: () => [...dashboardKeys.all, 'status'] as const,
  gatewayStatus: () => [...dashboardKeys.all, 'gateway-status'] as const,
  coapResets: () => [...dashboardKeys.all, 'coap-resets'] as const,
  /**
   * Root for every device-count answer, whatever capability filter produced
   * it. Callers pass different filters and therefore hold different cache
   * entries for the same underlying fleet state; a change to that state
   * invalidates all of them at once through this root.
   *
   * Kept distinct from `all` on purpose: the trend queries also hang off
   * `all` and are expensive to refetch, but they describe history rather than
   * present state, so a device changing mode must not sweep them.
   */
  statsAll: () => [...dashboardKeys.all, 'stats'] as const,
  stats: (params?: {
    /** Capability-role filter; `!name` negates. See `useDashboardStats`. */
    role?: string
  }) => [...dashboardKeys.statsAll(), params ?? {}] as const,
  temperatureTrends: (filters?: unknown) =>
    [...dashboardKeys.all, 'temperature-trends', filters ?? {}] as const,
}
