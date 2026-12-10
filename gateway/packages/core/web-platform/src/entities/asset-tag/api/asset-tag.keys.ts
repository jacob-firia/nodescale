// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset Tag Query Key Factory
 *
 * Cross-route key factory used by the assets list, site-map asset-tag
 * overlay, device-detail Tags tab, and asset-tag settings page.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

import type { ListQueryParams } from '../../../shared/lib/create-list-query'

export const assetTagKeys = {
  all: ['asset-tags'] as const,
  lists: () => [...assetTagKeys.all, 'list'] as const,
  list: (params: ListQueryParams) => [...assetTagKeys.lists(), params] as const,
  byNode: (nodeId: string) =>
    [...assetTagKeys.all, 'node', nodeId] as const,
  settings: () => [...assetTagKeys.all, 'settings'] as const,
  // NEW ↓
  types: () => [...assetTagKeys.all, 'types'] as const,
  demo: () => [...assetTagKeys.all, 'demo'] as const,
  observations: (mac: string) =>
    [...assetTagKeys.all, 'observations', mac] as const,
}
