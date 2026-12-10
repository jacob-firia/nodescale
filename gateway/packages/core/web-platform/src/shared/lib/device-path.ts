// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where a console shows one device.
 *
 * Shared links lead to a device's page: the device name in a table, an
 * alarm's "view device", the asset list's panel, the rail's device entry. Each
 * console mounts that page at its own path and names its tabs its own way, so
 * the paths are the console's setting, made once at boot with
 * `setDevicePaths`, before the first render. Unset, a device's page is
 * `/assets/devices/<id>` and a tab `/assets/devices/<id>/<tab>`.
 */

/** A console's device page paths. */
export interface DevicePaths {
  /** The path every device's page sits under, such as `/devices`. */
  readonly base: string
  /** One device's page, or one of its tabs; no tab is the page as it opens. */
  readonly page: (deviceId: string, tab?: string) => string
}

const DEFAULT_BASE = '/assets/devices'

const DEFAULT_PATHS: DevicePaths = {
  base: DEFAULT_BASE,
  page: (deviceId, tab) =>
    tab ? `${DEFAULT_BASE}/${deviceId}/${tab}` : `${DEFAULT_BASE}/${deviceId}`,
}

let current: DevicePaths = DEFAULT_PATHS

/** Set this console's device page paths. */
export function setDevicePaths(paths: DevicePaths): void {
  current = { ...paths, base: paths.base.replace(/\/+$/, '') }
}

/** Return to the default paths (for tests). */
export function resetDevicePaths(): void {
  current = DEFAULT_PATHS
}

/** The path of one device's page, or of one of its tabs. */
export function devicePath(deviceId: string, tab?: string): string {
  return current.page(deviceId, tab)
}

/** The device a path shows, or null when it is not a device's page. */
export function deviceIdFromPath(pathname: string): string | null {
  const prefix = `${current.base}/`
  if (!pathname.startsWith(prefix)) return null
  const segment = pathname.slice(prefix.length).split('/')[0]
  if (!segment) return null
  try {
    return decodeURIComponent(segment)
  } catch {
    return segment
  }
}
