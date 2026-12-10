// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Firmware Library, Grouped
 *
 * Pure TypeScript: zero React, zero Zod, zero npm imports.
 */

import {
  compareProcessorsForDisplay,
  isAppProcessor,
  parseBundleId,
  processorGroupTitle,
  type ServedTargets,
} from './firmware-processor'

export type ProcessorGroupViewModel<
  T extends { readonly processor: string; readonly version: string },
> = {
  readonly processor: string
  /** "Main chip Firmware", "Applications": the served label (`processorGroupTitle`). */
  readonly title: string
  readonly entries: readonly T[]
  /** Newest version in the group (for bundles: of the first application). */
  readonly latestVersion: string | null
  /** The versions that carry the "Latest" badge: one per group for images,
   *  one per application for bundles (envsensor and logger each have one). */
  readonly latestVersions: readonly string[]
}

/** The application a bundle version names, or the whole string. */
function bundleApp(version: string): string {
  return parseBundleId(version)?.app ?? version
}

/**
 * Group firmware entries by processor, in the served list's order (the chip
 * images, then the application bundles, then any kind a pack adds to the
 * library), titled by its labels. Within an image group,
 * versions run newest first; the bundles are grouped by application name, each
 * application newest first.
 */
export function toGroupedLibraryViewModel<
  T extends { readonly processor: string; readonly version: string },
>(
  items: readonly T[],
  compareVersionsFn: (a: string, b: string) => number,
  targets: ServedTargets = []
): ProcessorGroupViewModel<T>[] {
  const groups = new Map<string, T[]>()
  for (const item of items) {
    const existing = groups.get(item.processor)
    if (existing) {
      existing.push(item)
    } else {
      groups.set(item.processor, [item])
    }
  }

  const result: ProcessorGroupViewModel<T>[] = []
  const sortedProcessors = [...groups.keys()].sort((a, b) =>
    compareProcessorsForDisplay(a, b, targets)
  )

  for (const processor of sortedProcessors) {
    const entries = groups.get(processor)!
    const isApp = isAppProcessor(processor)
    entries.sort((a, b) => {
      if (isApp) {
        const appCmp = bundleApp(a.version).localeCompare(bundleApp(b.version))
        if (appCmp !== 0) return appCmp
      }
      return compareVersionsFn(b.version, a.version)
    })
    const latestVersion = entries.length > 0 ? entries[0]!.version : null
    const latestVersions: string[] = []
    const seenApps = new Set<string>()
    for (const entry of entries) {
      const key = isApp ? bundleApp(entry.version) : processor
      if (!seenApps.has(key)) {
        seenApps.add(key)
        latestVersions.push(entry.version)
      }
    }
    result.push({
      processor,
      title: processorGroupTitle(processor, targets),
      entries,
      latestVersion,
      latestVersions,
    })
  }

  return result
}

