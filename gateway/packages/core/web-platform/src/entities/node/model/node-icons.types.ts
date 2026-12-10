// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { DeviceKindMapMarker } from '../../../device-registry/contract'

/**
 * Domain mirror of NodeStatusEnum from the generated API types.
 * Defined here to keep the domain layer free of generated-type imports.
 * Structural compatibility is enforced by TypeScript at call sites.
 */
export type NodeStatusDomain =
  | 'alarm'
  | 'rtn'
  | 'acknowledged'
  | 'normal'
  | 'offline'
  | 'online'
  | 'pending'

/** Display status for markers */
export type MarkerStatus =
  | 'alarm'
  | 'rtn'
  | 'acknowledged'
  | 'normal'
  | 'offline'
  | 'online'
  | 'pending'
  | 'outOfService'

export interface NodeMarkerState {
  readonly size: number
  readonly cssClasses: string
  readonly isSelected: boolean
  readonly isEditing: boolean
  readonly isDeemphasized: boolean
  readonly opacity: number
  readonly zIndexOffset: number
}

/**
 * Data needed to render a node icon.
 *
 * Carries a RESOLVED marker rather than the device's role booleans. The caller
 * is a render edge that holds the whole node and can reach the device
 * registry; it resolves the kind there and passes the geometry down, so this
 * renderer — and the core package it lives in — never names a device kind. The
 * fields the renderer does not read are deliberately absent, so a reading is
 * never threaded through here only to be dropped on the floor.
 */
export interface NodeIconData {
  /**
   * The resolved kind's marker geometry. Absent when no registry is installed,
   * no kind claims the device, or the claiming kind contributes no marker — all
   * three draw a bare circle with no glyph.
   */
  readonly marker?: DeviceKindMapMarker
  readonly name?: string // device name for label
  readonly showLabel?: boolean // controlled by zoom level
  /** Which side of the marker the name goes; under it unless placement moved it. */
  readonly labelPlacement?: 'below' | 'above'
  /**
   * Dot mode: render a uniform circle regardless of device type.
   * Shape-coding is unreadable at 16 px — a rounded square and a circle are
   * the same smudge — so the shape is dropped and colour carries the status
   * on its own rather than pretending to carry two facts.
   */
  readonly isDotMode?: boolean
}
