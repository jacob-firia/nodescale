// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Overlay API Functions
 *
 * Type-safe API functions for map overlay operations.
 * Used by site-map-overlay-panel and site-map-overlay-positioning.
 */

import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'

import { fetchResource, getApiBaseUrl } from '../../../shared/lib/api-client'
import { ApiError } from '../../../shared/lib/api-errors'
import { withBasePath } from '../../../app/stores/embedding-store'
import { zOverlayListResponse } from '../../../shared/api/generated/zod.gen'
import {
  type ArrayBounds,
  type UpdateOverlayParams,
  type OverlayUploadResponse,
  OverlayUploadResponseSchema,
} from './overlay.schema'
import { overlayKeys } from './overlay.keys'
import { useSiteMapStore } from './site-map.store'

// ============================================================================
// Helper Functions
// ============================================================================

/**
 * Convert Leaflet array bounds to API format.
 */
function boundsToApi(leafletBounds: ArrayBounds): {
  position_x1: number
  position_y1: number
  position_x2: number
  position_y2: number
} {
  const sw = leafletBounds[0]
  const ne = leafletBounds[1]
  if (!sw || !ne || sw.length < 2 || ne.length < 2) {
    throw new Error(
      'Invalid bounds array format: expected [[south, west], [north, east]]'
    )
  }
  const south = sw[0]
  const west = sw[1]
  const north = ne[0]
  const east = ne[1]

  return {
    position_x1: west,
    position_y1: south,
    position_x2: east,
    position_y2: north,
  }
}

/**
 * Convert opacity percentage (0-100) to backend decimal string (0-1).
 */
function opacityToBackend(opacity: number): string {
  return (opacity / 100).toFixed(2)
}

/**
 * Make the gateway's image path loadable from wherever this page runs.
 *
 * The gateway hands out a root path (`/api/v1/overlays/image?v=…`). The image
 * is loaded by an `<img>`, not by the API client, so nothing adds the
 * embedding's base path to it: in a console framed under one, the request goes
 * to the host page's own server, which answers 404, and the overlay's outline
 * loads with no picture in it. Every overlay URL is mapped here, as it
 * arrives, so the map and the panel's preview never see the bare path.
 */
function toLoadableUrl(gatewayPath: string): string {
  return withBasePath(gatewayPath)
}

// ============================================================================
// Saved overlay (server → store hydration)
// ============================================================================

/**
 * The overlay as the gateway has it saved — already converted to the shapes
 * the site-map store holds (Leaflet bounds, 0-100 opacity).
 */
export interface SavedOverlay {
  id: string
  url: string
  bounds: ArrayBounds
  opacity: number
}

/**
 * Fetch the saved overlay from the gateway.
 *
 * Inverse of the conversions the upload path applies: backend bounds are
 * x1/y1/x2/y2 with x = longitude and y = latitude; backend opacity is 0-1.
 */
export async function fetchCurrentOverlay(): Promise<SavedOverlay | null> {
  const list = await fetchResource('/overlays', zOverlayListResponse)
  const overlay = list.overlays[0]
  if (!overlay) return null

  const { x1, y1, x2, y2 } = overlay.bounds
  if (
    x1 === undefined ||
    y1 === undefined ||
    y2 === undefined ||
    x2 === undefined
  ) {
    return null
  }

  return {
    id: overlay.id,
    url: toLoadableUrl(overlay.url),
    bounds: [
      [y1, x1],
      [y2, x2],
    ],
    opacity: Math.round(overlay.opacity * 100),
  }
}

/**
 * Load the saved overlay from the gateway and seed the site-map store.
 *
 * The store is the interactive working copy (drag-positioning mutates it),
 * so hydration only fills an empty store — it never clobbers an overlay the
 * operator is already looking at or editing. Upload and delete keep the
 * query cache in step by writing it directly (see the overlay panel).
 */
export function useSavedOverlayHydration(): void {
  const setOverlay = useSiteMapStore(s => s.setOverlay)
  const { data } = useQuery({
    queryKey: overlayKeys.current(),
    queryFn: fetchCurrentOverlay,
    staleTime: 0,
  })

  useEffect(() => {
    if (!data) return
    // getState() instead of a subscription: the effect must not re-run on
    // every drag of the overlay the operator is positioning.
    if (useSiteMapStore.getState().overlay) return
    setOverlay(data.url, data.bounds, data.opacity, data.id)
  }, [data, setOverlay])
}

// ============================================================================
// API Functions
// ============================================================================

/**
 * Upload a new overlay image.
 *
 * @param file - Image file to upload
 * @param bounds - Initial positioning bounds
 * @param opacity - Initial opacity (0-100)
 * @returns Upload response with URL and optional ID
 */
export async function uploadOverlay(
  file: File,
  bounds: ArrayBounds,
  opacity: number
): Promise<OverlayUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('opacity', opacityToBackend(opacity))
  formData.append('rotation', '0')

  const apiBounds = boundsToApi(bounds)
  formData.append('position_x1', apiBounds.position_x1.toString())
  formData.append('position_y1', apiBounds.position_y1.toString())
  formData.append('position_x2', apiBounds.position_x2.toString())
  formData.append('position_y2', apiBounds.position_y2.toString())

  const response = await fetch(`${getApiBaseUrl()}/overlays`, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    throw new ApiError({
      type: 'about:blank',
      title: 'Upload Error',
      status: response.status,
      detail: `Failed to upload overlay: ${response.statusText}`,
      requestId: 'unknown',
    })
  }

  const json = (await response.json()) as { data?: unknown }
  const result = OverlayUploadResponseSchema.safeParse(json.data)

  if (!result.success) {
    throw new ApiError({
      type: 'about:blank',
      title: 'Parse Error',
      status: 200,
      detail: 'Failed to parse upload response',
      requestId: 'unknown',
    })
  }

  return { ...result.data, url: toLoadableUrl(result.data.url) }
}

/**
 * Update overlay opacity and bounds.
 *
 * @param params - Update parameters
 */
export async function updateOverlay(
  params: UpdateOverlayParams
): Promise<void> {
  const apiBounds = boundsToApi(params.bounds)
  const body = {
    parameters: {
      opacity: parseFloat(opacityToBackend(params.opacity)),
      bounds: {
        x1: apiBounds.position_x1,
        y1: apiBounds.position_y1,
        x2: apiBounds.position_x2,
        y2: apiBounds.position_y2,
      },
    },
  }

  const response = await fetch(`${getApiBaseUrl()}/overlays`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    throw new ApiError({
      type: 'about:blank',
      title: 'Update Error',
      status: response.status,
      detail: `Failed to update overlay: ${response.statusText}`,
      requestId: 'unknown',
    })
  }
}

/**
 * Delete the overlay.
 */
export async function deleteOverlay(): Promise<void> {
  const response = await fetch(`${getApiBaseUrl()}/overlays`, {
    method: 'DELETE',
  })

  if (!response.ok) {
    throw new ApiError({
      type: 'about:blank',
      title: 'Delete Error',
      status: response.status,
      detail: `Failed to delete overlay: ${response.statusText}`,
      requestId: 'unknown',
    })
  }
}
