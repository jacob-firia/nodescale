// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The padding a fit-to-markers view leaves, so that every marker and its name
 * lands clear of the map's controls.
 *
 * A control in the upper half of the map (the layers button) pushes the
 * markers down past its lower edge; one in the lower half (the legend, the
 * locate button) holds them above its upper edge. Then `clearance` more on
 * every side, for the half of a marker and its name that reach past the point
 * being fitted. Left and right keep only the clearance: the controls sit in
 * the corners, and a fleet framed clear of them top and bottom passes them.
 *
 * Pure geometry in container pixels: the caller reads the controls' boxes.
 */
import type { Box } from './label-placement.rules'

export interface FitPadding {
  /** Leaflet's `paddingTopLeft`: [left, top]. */
  readonly topLeft: [number, number]
  /** Leaflet's `paddingBottomRight`: [right, bottom]. */
  readonly bottomRight: [number, number]
}

export function fitPadding(
  controls: readonly Box[],
  size: { readonly width: number; readonly height: number },
  clearance: number
): FitPadding {
  let top = 0
  let bottom = 0
  for (const c of controls) {
    if (c.bottom <= c.top || c.right <= c.left) continue // not drawn
    if ((c.top + c.bottom) / 2 < size.height / 2) top = Math.max(top, c.bottom)
    else bottom = Math.max(bottom, size.height - c.top)
  }
  // Never pad away the whole map: at worst, split it evenly.
  const room = size.height - 2 * clearance
  if (top + bottom > room) {
    const scale = Math.max(0, room) / (top + bottom)
    top *= scale
    bottom *= scale
  }
  return {
    topLeft: [clearance, Math.round(top + clearance)],
    bottomRight: [clearance, Math.round(bottom + clearance)],
  }
}
