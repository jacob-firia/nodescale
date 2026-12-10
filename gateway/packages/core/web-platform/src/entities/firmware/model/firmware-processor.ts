// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware Library Kinds
 *
 * Pure TypeScript: zero React, zero Zod, zero npm imports.
 *
 * The library holds kinds ("processors" on the wire). The gateway serves the
 * ones a rollout targets (GET /api/v1/firmware/targets): each chip image the
 * product's packs list (.gbl, versions "1.2"), in the packs' order, then
 * `app`, the application bundles (.fpk) a node runs on its core. A bundle's
 * version is "<app>@<version>" ("envsensor@0.3.0"): the same string the node
 * reports in `app.cur` and the gateway writes to `app.set`. Any other kind is
 * one a pack registers (.bin, versions "1.4"): the library stores it, for a
 * device to fetch by name, and no rollout ever targets it.
 *
 * Every function here that names, orders or classifies a kind takes the
 * served list. Without it (an app that has not read it yet) a kind reads as
 * its id in capitals, and orders alphabetically with the application last.
 *
 * Backend source of truth:
 *   gateway-server/src/core/firmware/rules/image_targets.py (the image targets)
 *   gateway-server/src/core/firmware/constants/firmware_constants.py
 *   (APP_PROCESSOR, BUNDLE_ID_PATTERN)
 */

export const APP_PROCESSOR = 'app'

/** One kind a rollout targets, as the gateway serves it. */
export interface ServedTarget {
  readonly id: string
  /** The kind as an operator reads it ("Main chip"). */
  readonly label: string
  /** One sentence on what it is. */
  readonly description: string
  readonly kind: 'image' | 'bundle'
  /** Where an update applies it among the kinds it carries, 0 first. */
  readonly applyOrder: number
}

/** The served list: the images in the packs' order, then the bundles. */
export type ServedTargets = readonly ServedTarget[]

const NO_TARGETS: ServedTargets = []

const BUNDLE_ID_REGEX = /^([a-z0-9_]{1,23})@([A-Za-z0-9.+-]{1,15})$/

type BundleId = {
  readonly app: string
  readonly version: string
}

export function isAppProcessor(processor: string): boolean {
  return processor === APP_PROCESSOR
}

function find(
  processor: string,
  targets: ServedTargets
): ServedTarget | undefined {
  return targets.find(t => t.id === processor)
}

/** The image targets (the chips), in the order the gateway serves them. */
export function imageTargets(targets: ServedTargets): ServedTarget[] {
  return targets.filter(t => t.kind === 'image')
}

/** The kinds in the order the screens list them: the served order. */
export function targetDisplayOrder(targets: ServedTargets): string[] {
  return targets.map(t => t.id)
}

/** The kinds in the order an update applies them (`applyOrder`). */
export function targetStepOrder(targets: ServedTargets): string[] {
  return [...targets].sort((a, b) => a.applyOrder - b.applyOrder).map(t => t.id)
}

/** A kind a rollout can target: one the gateway serves, or the bundles. */
export function isRolloutTarget(
  processor: string,
  targets: ServedTargets
): boolean {
  return isAppProcessor(processor) || find(processor, targets) !== undefined
}

/** A kind the library holds but no rollout can target (the gateway refuses it). */
export function isLibraryOnlyProcessor(
  processor: string,
  targets: ServedTargets
): boolean {
  return !isRolloutTarget(processor, targets)
}

/** Split "<app>@<version>" into its two halves; null when it is not one. */
export function parseBundleId(value: string): BundleId | null {
  const match = BUNDLE_ID_REGEX.exec(value)
  if (!match) return null
  return { app: match[1]!, version: match[2]! }
}

/** The kind as a heading word: the served label, else "App" or the id in capitals. */
export function processorLabel(
  processor: string,
  targets: ServedTargets = NO_TARGETS
): string {
  const served = find(processor, targets)
  if (served) return served.label
  return isAppProcessor(processor) ? 'App' : processor.toUpperCase()
}

/** The served sentence on what a kind is; null when the list does not name it. */
export function processorDescription(
  processor: string,
  targets: ServedTargets
): string | null {
  return find(processor, targets)?.description || null
}

/** The heading a library or wizard group carries. */
export function processorGroupTitle(
  processor: string,
  targets: ServedTargets = NO_TARGETS
): string {
  return isAppProcessor(processor)
    ? 'Applications'
    : `${processorLabel(processor, targets)} Firmware`
}

/**
 * A version as the operator reads it beside its kind: "v1.2" for an image,
 * "envsensor v0.3.0" for a bundle (the raw string when it is not a bundle id).
 */
export function formatVersionLabel(processor: string, version: string): string {
  if (isAppProcessor(processor)) {
    const id = parseBundleId(version)
    return id ? `${id.app} v${id.version}` : version
  }
  return `v${version}`
}

/** One target in a sentence: "Main chip v1.2", "App envsensor v0.3.0". */
export function formatTargetLabel(
  processor: string,
  version: string,
  targets: ServedTargets = NO_TARGETS
): string {
  return `${processorLabel(processor, targets)} ${formatVersionLabel(processor, version)}`
}

/**
 * A reported or target version for the per-device rollout table, where images
 * read bare ("0.3"). A bundle reads "envsensor 0.3.0"; a node running no
 * application reports "", which is no version at all.
 */
export function formatDeviceVersion(
  processor: string,
  version: string | null | undefined
): string | null {
  if (version === null || version === undefined || version === '') return null
  if (!isAppProcessor(processor)) return version
  const id = parseBundleId(version)
  return id ? `${id.app} ${id.version}` : version
}

/**
 * Sort key for a list of kinds: the served ones in the served order, then the
 * rest alphabetically. Without the list, every other kind alphabetically,
 * then the bundles.
 */
export function compareProcessorsForDisplay(
  a: string,
  b: string,
  targets: ServedTargets = NO_TARGETS
): number {
  const order = targets.length > 0 ? targetDisplayOrder(targets) : [APP_PROCESSOR]
  const ia = order.indexOf(a)
  const ib = order.indexOf(b)
  if (ia !== -1 && ib !== -1) return ia - ib
  if (targets.length === 0) {
    // No list: every other kind sorts ahead of the bundles.
    if (ia !== -1) return 1
    if (ib !== -1) return -1
    return a.localeCompare(b)
  }
  if (ia !== -1) return -1
  if (ib !== -1) return 1
  return a.localeCompare(b)
}

/** `compareProcessorsForDisplay` for this list, as a sort's comparator. */
export function byDisplayOrder(
  targets: ServedTargets
): (a: string, b: string) => number {
  return (a, b) => compareProcessorsForDisplay(a, b, targets)
}

/** A rollout's targets as one line: "Main chip v1.2, App envsensor v0.3.0". */
export function formatTargetsLabel(
  firmwareTargets: Readonly<Record<string, string>>,
  separator = ', ',
  targets: ServedTargets = NO_TARGETS
): string {
  return Object.entries(firmwareTargets)
    .sort(([a], [b]) => compareProcessorsForDisplay(a, b, targets))
    .map(([processor, version]) => formatTargetLabel(processor, version, targets))
    .join(separator)
}
