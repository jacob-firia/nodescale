// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site's own settings: where it is, what it is called, its notes, its
 * timezone and the units it shows. Each writes one field of the gateway's
 * settings row and refetches it.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query'

import { mutateResource } from '../../../shared/lib/api-client'
import { dashboardKeys } from '../../../shared/lib/dashboard.keys'
import {
  zGatewaySiteNameUpdateResponse,
  zGatewaySiteNotesUpdateResponse,
  zGatewayLocationUpdateResponse,
  zGatewayTimezoneUpdateResponse,
  zCoreGatewayDisplayUnitsUpdateResponse,
} from '../../../shared/api/generated/zod.gen'
import type {
  GatewayLocationUpdateRequest,
  GatewaySiteNameUpdateResponse,
  GatewaySiteNotesUpdateResponse,
  GatewayLocationUpdateResponse,
  GatewayTimezoneUpdateResponse,
  CoreGatewayDisplayUnitsUpdateRequest,
  CoreGatewayDisplayUnitsUpdateResponse,
} from '../../../shared/api/generated/types.gen'
import { gatewayKeys } from '../../../entities/settings'

async function updateSiteName(
  siteName: string
): Promise<GatewaySiteNameUpdateResponse> {
  return mutateResource(
    '/gateway/site-name',
    'PUT',
    zGatewaySiteNameUpdateResponse,
    { siteName }
  )
}

async function updateSiteNotes(
  siteNotes: string | null
): Promise<GatewaySiteNotesUpdateResponse> {
  return mutateResource(
    '/gateway/site-notes',
    'PUT',
    zGatewaySiteNotesUpdateResponse,
    { siteNotes }
  )
}

async function updateLocation(
  location: GatewayLocationUpdateRequest
): Promise<GatewayLocationUpdateResponse> {
  return mutateResource(
    '/gateway/location',
    'PUT',
    zGatewayLocationUpdateResponse,
    {
      gatewayLat: location.gatewayLat,
      gatewayLng: location.gatewayLng,
    }
  )
}

async function updateTimezone(
  timezone: string
): Promise<GatewayTimezoneUpdateResponse> {
  return mutateResource(
    '/gateway/timezone',
    'PUT',
    zGatewayTimezoneUpdateResponse,
    {
      gatewayTimezone: timezone,
    }
  )
}

async function updateDisplayUnits(
  units: CoreGatewayDisplayUnitsUpdateRequest
): Promise<CoreGatewayDisplayUnitsUpdateResponse> {
  return mutateResource(
    '/gateway/display-units',
    'PUT',
    zCoreGatewayDisplayUnitsUpdateResponse,
    {
      temperatureUnit: units.temperatureUnit,
      lengthUnit: units.lengthUnit,
    }
  )
}

// ============================================================================
// Location mutations
// ============================================================================

export function useUpdateLocation() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (location: GatewayLocationUpdateRequest) =>
      updateLocation(location),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
      queryClient.invalidateQueries({
        queryKey: dashboardKeys.gatewayStatus(),
      })
    },
    meta: {
      successMessage: 'Location updated successfully',
    },
  })
}

export function useUpdateSiteName() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (siteName: string) => updateSiteName(siteName),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
      queryClient.invalidateQueries({
        queryKey: dashboardKeys.gatewayStatus(),
      })
    },
    meta: {
      successMessage: 'Site name updated successfully',
    },
  })
}

/**
 * Replace the site-wide note.
 *
 * Last write wins — it is one shared paragraph, not a log, so there is nothing
 * to merge. Invalidates the same two queries as the site name because both live
 * on the settings row and both surface on the dashboard header.
 */
export function useUpdateSiteNotes() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (siteNotes: string | null) => updateSiteNotes(siteNotes),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
      queryClient.invalidateQueries({
        queryKey: dashboardKeys.gatewayStatus(),
      })
    },
    meta: {
      successMessage: 'Site notes updated',
    },
  })
}

export function useUpdateTimezone() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (timezone: string) => updateTimezone(timezone),
    onSuccess: () => {
      // Invalidate the settings query so SettingsBootstrap picks up the new
      // value and calls setTimezone(tz, isConfigured) — the store subscription
      // in SettingsBootstrap re-renders the full subtree automatically, so no
      // blanket invalidateQueries() is needed.
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
    },
    onError: () => {
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
    },
    meta: {
      successMessage: 'Site timezone updated',
    },
  })
}

export function useUpdateDisplayUnits() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (units: CoreGatewayDisplayUnitsUpdateRequest) =>
      updateDisplayUnits(units),
    onSuccess: () => {
      // SettingsBootstrap re-hydrates the units store from the refetched
      // settings — same propagation contract as useUpdateTimezone above.
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
    },
    onError: () => {
      // Roll back the optimistic store write by re-syncing with the server.
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
    },
    meta: {
      successMessage: 'Display units updated',
    },
  })
}
