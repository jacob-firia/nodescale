// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * PrimaryValueDisplay Component
 *
 * The assets list's metric column: one cell per row, showing whatever value
 * that device's kind considers its headline reading. This file does not know
 * what those readings are — it resolves the row's kind through the device
 * registry and renders that kind's `primaryValueCell`. A kind with no cell (or
 * an unresolved device) shows the dash.
 *
 * Resolution runs the same priority ladder as the list's Type column, so a row
 * labeled "Pump" shows the pump's metric and a row labeled "Flow Meter" shows
 * the meter's. Sharing the ladder matters for a device that carries several
 * roles: with two separately ordered ladders, such a device could be labeled
 * one kind and measured as another.
 *
 * Colour policy still lives with the column, not the kinds — see the
 * `PrimaryValueCell` primitive, which keeps the icon chip neutral unless a kind
 * passes a severity tone.
 */

import { Suspense } from 'react'
import type { NodeSummary } from '../../../shared/api'
import {
  DimmedDash,
  type PrimaryValueSize,
} from '../../../shared/ui/primary-value-cell'
import { resolveDeviceKindDefinition } from '@iot/web-platform'

export interface PrimaryValueDisplayProps {
  device: NodeSummary
  size?: PrimaryValueSize
/**
   * The row's kind view model, when the list has loaded one. `unknown` because
   * this is the exact payload `DeviceKindPrimaryValueCellProps.vm` declares:
   * the shape belongs to whichever kind renders the cell, and it is that kind's
   * `primaryValueCell` — not this generic surface — that narrows it.
   */
  kindViewModel?: unknown
}

/**
 * Display primary value for a device.
 */
export function PrimaryValueDisplay({
  device,
  size = 'sm',
  kindViewModel,
}: PrimaryValueDisplayProps) {
  const Cell = resolveDeviceKindDefinition(device)?.primaryValueCell
  if (!Cell) return <DimmedDash size={size} />
  // A kind's cell may be a lazy slot payload. The dash is the same thing an
  // absent reading renders, so a chunk still in flight reads as "no value yet"
  // rather than as a gap in the column.
  return (
    <Suspense fallback={<DimmedDash size={size} />}>
      <Cell device={device} vm={kindViewModel} size={size} />
    </Suspense>
  )
}
