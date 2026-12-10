// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useQuery } from '@tanstack/react-query'

import { fetchResource } from '../../../shared/lib/api-client'
import {
  createListQuery,
  type ListQueryParams,
} from '../../../shared/lib/create-list-query'
import {
  zAssetTagSettingsResponse,
  zDemoModeStatusResponse,
  zTagObservationsResponse,
  zNodeAssetTagsResponse,
} from '../../../shared/api/generated/zod.gen'

import { assetTagKeys } from './asset-tag.keys'
import {
  zServedAssetTagSummary,
  zServedAssetTagTypesResponse,
} from '../../../shared/api/served-schemas'

const TAG_LIST_REFETCH_MS = 5_000
const SETTINGS_STALE_MS = 5 * 60_000
const TYPES_STALE_MS = 30 * 60_000 // 30 minutes — catalog rarely changes

const assetTagListQueries = createListQuery({
  queryKey: assetTagKeys.all,
  endpoint: '/asset-tags',
  itemSchema: zServedAssetTagSummary,
  refetchInterval: TAG_LIST_REFETCH_MS,
})

export function useAssetTagList(params: ListQueryParams) {
  return useQuery(assetTagListQueries.list(params))
}

export function useNodeAssetTags(nodeId: string | undefined) {
  return useQuery({
    queryKey: assetTagKeys.byNode(nodeId ?? ''),
    queryFn: () =>
      fetchResource(
        `/nodes/${nodeId}/asset-tags`,
        zNodeAssetTagsResponse
      ),
    enabled: !!nodeId,
    refetchInterval: TAG_LIST_REFETCH_MS,
  })
}

/**
 * Per-tag observations — every node currently hearing one tag,
 * strongest-RSSI-first (the commissioning wizard's "sort by my tag" feed).
 * Disabled until a tag is chosen; polls at the tag-list cadence while one is.
 */
export function useAssetTagObservations(mac: string | null) {
  return useQuery({
    queryKey: assetTagKeys.observations(mac ?? ''),
    queryFn: () =>
      fetchResource(
        `/asset-tags/${mac}/observations`,
        zTagObservationsResponse
      ),
    enabled: !!mac,
    refetchInterval: TAG_LIST_REFETCH_MS,
  })
}

export function useAssetTagSettings() {
  return useQuery({
    queryKey: assetTagKeys.settings(),
    queryFn: () =>
      fetchResource('/asset-tags/settings', zAssetTagSettingsResponse),
    staleTime: SETTINGS_STALE_MS,
  })
}

export function useAssetTagTypes() {
  return useQuery({
    queryKey: assetTagKeys.types(),
    queryFn: () =>
      fetchResource('/asset-tags/types', zServedAssetTagTypesResponse),
    staleTime: TYPES_STALE_MS,
  })
}

const DEMO_MODE_REFETCH_MS = 10_000 // Poll at 10s — visibility rarely changes

export function useDemoMode() {
  return useQuery({
    queryKey: assetTagKeys.demo(),
    queryFn: () => fetchResource('/asset-tags/demo', zDemoModeStatusResponse),
    refetchInterval: DEMO_MODE_REFETCH_MS,
  })
}
