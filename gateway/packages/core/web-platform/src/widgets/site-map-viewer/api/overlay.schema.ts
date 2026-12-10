// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Overlay Schema
 *
 * Manual schemas for map overlay endpoints.
 */

import { z } from 'zod'

// ============================================================================
// Array Bounds (Leaflet format)
// ============================================================================

export type ArrayBounds = [[number, number], [number, number]]

// ============================================================================
// Overlay
// ============================================================================

export const OverlayUploadResponseSchema = z.object({
  url: z.string(),
  id: z.string().optional(),
})

export type OverlayUploadResponse = z.infer<typeof OverlayUploadResponseSchema>

// ============================================================================
// Update Params
// ============================================================================

export interface UpdateOverlayParams {
  bounds: ArrayBounds
  opacity: number
}
