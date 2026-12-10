// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Gateway-identity view model — the console dashboard's "who/where am I" context
 * card. Composes three generic core surfaces: `GET /gateway/status` (site,
 * uptime, location), `GET /system/version`, and the site notes from
 * `GET /gateway/settings`. Pure and unit-testable.
 */

import type {
  CoreGatewayStatus,
  SystemVersionResponse,
} from '../../../shared/api/generated/types.gen'

/** The status/version fields this card reads. */
type GatewayStatusInput = Pick<
  CoreGatewayStatus,
  'uptime' | 'timeZone' | 'lat' | 'lng' | 'siteName'
>
type SystemVersionInput = Pick<SystemVersionResponse, 'version'>

export interface GatewayInfoRow {
  readonly label: string
  readonly value: string
  /** Render the value in a monospace face (ids, versions, coordinates). */
  readonly mono?: boolean
}

export interface GatewayInfoViewModel {
  readonly siteName: string
  readonly rows: readonly GatewayInfoRow[]
  /** The site's notes, or null when it has none. */
  readonly notes: string | null
}

/** Seconds → compact uptime string: `3d 4h`, `5h 12m`, `42m`, `<1m`. */
export function formatUptime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '—'
  const total = Math.floor(seconds)
  const days = Math.floor(total / 86_400)
  const hours = Math.floor((total % 86_400) / 3_600)
  const minutes = Math.floor((total % 3_600) / 60)
  if (days > 0) return `${days}d ${hours}h`
  if (hours > 0) return `${hours}h ${minutes}m`
  if (minutes > 0) return `${minutes}m`
  return '<1m'
}

function coordinateLabel(
  lat: number | null,
  lng: number | null
): string | null {
  if (
    lat == null ||
    lng == null ||
    !Number.isFinite(lat) ||
    !Number.isFinite(lng)
  ) {
    return null
  }
  return `${lat.toFixed(4)}, ${lng.toFixed(4)}`
}

export function toGatewayInfoViewModel(
  status: GatewayStatusInput | undefined,
  version: SystemVersionInput | undefined,
  notes?: string | null
): GatewayInfoViewModel {
  const rows: GatewayInfoRow[] = []

  if (version?.version) {
    rows.push({ label: 'Version', value: `v${version.version}`, mono: true })
  }
  if (status) {
    rows.push({ label: 'Uptime', value: formatUptime(status.uptime) })
  }
  if (status?.timeZone) {
    rows.push({ label: 'Time zone', value: status.timeZone })
  }
  const coords = status ? coordinateLabel(status.lat, status.lng) : null
  if (coords) {
    rows.push({ label: 'Location', value: coords, mono: true })
  }

  return {
    siteName: status?.siteName?.trim() || 'Demo site',
    rows,
    notes: notes?.trim() || null,
  }
}
