// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Query Key Factory
 *
 * Device-type-agnostic React-Query keys. Use this for endpoints that work
 * on any node, whatever its kind — anything that does NOT need a
 * kind-specific URL. For kind-specific endpoints (e.g. a pump's mode or
 * run telemetry), use that kind's own query keys
 * from its pack slice.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

export const deviceKeys = {
  all: ['devices'] as const,
  // The device view-model list ['devices','view-models'], fetched from
  // GET /api/v1/devices/view-models. Fleet surfaces read it.
  viewModels: () => [...deviceKeys.all, 'view-models'] as const,
  // One device's view model, from GET /api/v1/devices/{id}/view-model. Device
  // pages read it so they do not wait for the whole list, which on a large site
  // takes several pages. It sits under the list key on purpose: every refresh,
  // cancel and invalidation of `viewModels()` reaches it too, so the two reads
  // cannot drift apart for longer than one request.
  viewModel: (id: string) => [...deviceKeys.viewModels(), id] as const,
}
