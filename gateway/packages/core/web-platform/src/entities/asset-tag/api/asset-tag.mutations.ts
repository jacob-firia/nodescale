// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset Tag Mutations
 *
 * Write hooks for the /asset-tags/settings endpoint. Updates the RSSI
 * read-time threshold. The change takes effect on the next backend poll
 * cycle, so the list/by-node caches naturally refresh via their 5s
 * polling interval — only the settings cache is invalidated eagerly.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query'

import {
  mutateResource,
  deleteVoidResource,
} from '../../../shared/lib/api-client'
import { showErrorToast } from '../../../shared/lib/toast'
import {
  zAssetTagSettingsResponse,
  zDemoModeStatusResponse,
} from '../../../shared/api/generated/zod.gen'
import type {
  ClearDemoSightingRequest,
  DemoSightingRequest,
  UpdateAssetTagSettingsRequest,
} from '../../../shared/api/generated/types.gen'

import { assetTagKeys } from './asset-tag.keys'
import {
  type ServedCommissionAssetTagRequest,
  zServedAssetTagCommissioningRecord,
} from '../../../shared/api/served-schemas'

// ============================================================================
// Fetch Functions (private)
// ============================================================================

async function updateAssetTagSettings(body: UpdateAssetTagSettingsRequest) {
  return mutateResource(
    '/asset-tags/settings',
    'PUT',
    zAssetTagSettingsResponse,
    body
  )
}

async function commissionAssetTag(
  mac: string,
  body: ServedCommissionAssetTagRequest
) {
  return mutateResource(
    `/asset-tags/${encodeURIComponent(mac)}/commission`,
    'PUT',
    zServedAssetTagCommissioningRecord,
    body
  )
}

async function decommissionAssetTag(mac: string): Promise<void> {
  return deleteVoidResource(`/asset-tags/${encodeURIComponent(mac)}/commission`)
}

// ============================================================================
// Mutations
// ============================================================================

/**
 * Update asset-tag settings (RSSI threshold). The body is sparse — only
 * fields present are written. Invalidates only the settings cache; the
 * list and by-node caches refresh on their 5s polling interval.
 */
export function useUpdateAssetTagSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: UpdateAssetTagSettingsRequest) =>
      updateAssetTagSettings(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: assetTagKeys.settings(),
      })
    },
    onError: error => {
      showErrorToast(error, {
        errorMessage: 'Failed to update asset tag settings',
      })
    },
    meta: {
      successMessage: 'Asset tag settings updated',
    },
  })
}

/**
 * Commission (or re-type) a tag. Body: { tagType, label? }.
 * Invalidates the list on success so the row re-renders with its new type
 * within one 5 s poll cycle.
 */
export function useCommissionAssetTag() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      mac,
      body,
    }: {
      mac: string
      body: ServedCommissionAssetTagRequest
    }) => commissionAssetTag(mac, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: assetTagKeys.lists(),
      })
    },
    onError: error => {
      showErrorToast(error, {
        errorMessage: 'Failed to commission tag',
      })
    },
    meta: {
      successMessage: 'Tag commissioned',
    },
  })
}

/**
 * Decommission a tag — deletes the backend record.
 * Invalidates the list on success.
 */
export function useDecommissionAssetTag() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (mac: string) => decommissionAssetTag(mac),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: assetTagKeys.lists(),
      })
    },
    onError: error => {
      showErrorToast(error, {
        errorMessage: 'Failed to decommission tag',
      })
    },
    meta: {
      successMessage: 'Tag decommissioned',
    },
  })
}

// ============================================================================
// Demo Mode Mutations
// ============================================================================

async function injectDemoSighting(body: DemoSightingRequest) {
  return mutateResource(
    '/asset-tags/demo/sightings',
    'POST',
    zDemoModeStatusResponse,
    body
  )
}

async function clearDemoSightings(body?: ClearDemoSightingRequest) {
  return mutateResource(
    '/asset-tags/demo/sightings',
    'DELETE',
    zDemoModeStatusResponse,
    body ?? {}
  )
}

/**
 * Inject a simulated tag sighting (TAG_DEMO_MODE must be on).
 * Invalidates the demo key on success so the panel refreshes immediately.
 */
export function useInjectDemoSighting() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: DemoSightingRequest) => injectDemoSighting(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: assetTagKeys.demo() })
      void queryClient.invalidateQueries({ queryKey: assetTagKeys.lists() })
    },
    onError: error => {
      showErrorToast(error, { errorMessage: 'Failed to inject demo sighting' })
    },
    meta: {
      successMessage: 'Demo sighting injected',
    },
  })
}

/**
 * Clear one or all simulated sightings (TAG_DEMO_MODE must be on).
 * Invalidates the demo key on success.
 */
export function useClearDemoSighting() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body?: ClearDemoSightingRequest) => clearDemoSightings(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: assetTagKeys.demo() })
      void queryClient.invalidateQueries({ queryKey: assetTagKeys.lists() })
    },
    onError: error => {
      showErrorToast(error, { errorMessage: 'Failed to clear demo sighting' })
    },
    meta: {
      successMessage: 'Demo sighting cleared',
    },
  })
}
