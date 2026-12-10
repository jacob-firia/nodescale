// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device-identity fact slot mechanism — a sibling of `property-annotation-slots`,
 * for the Identity card on the device Config tab.
 *
 * The card is generic: a device's name and type. A pack can know one more fact
 * about every device it serves, such as a profile the device has been given,
 * read from an endpoint only that pack's backend serves. Keeping the registry
 * here lets the card show that fact without importing the pack, and keeps a
 * no-pack app from asking its backend for a route it has never heard of.
 *
 * A fact is propless: it reads the device off the router outlet context the
 * card renders inside, like a kind's `configCards`.
 *
 * Registration happens at app boot, before any device route can render.
 */
import type { ComponentType } from 'react'

const factsByPack = new Map<string, readonly ComponentType[]>()

/**
 * Register one pack's facts, in the order the pack lists them.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry rather than
 * showing each fact twice.
 */
export function registerDeviceIdentityFacts(
  packId: string,
  facts: readonly ComponentType[]
): void {
  factsByPack.set(packId, facts)
}

/** Every registered fact, packs in registration order. */
export function getDeviceIdentityFacts(): readonly ComponentType[] {
  return [...factsByPack.values()].flat()
}

/** Test seam — drops every registration. */
export function clearDeviceIdentityFacts(): void {
  factsByPack.clear()
}
