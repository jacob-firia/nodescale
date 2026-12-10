// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Property save-guard slot mechanism — a sibling of `property-annotation-slots`,
 * for the device Properties tab's edit controls.
 *
 * The tab is property-agnostic: it offers an edit on every writable property
 * and saves it directly. A product can still know that writing one of them is
 * an act that needs a question first — reversing an actuator's direction makes
 * it drive the other way on its next move, so its save asks the operator to
 * confirm the way is clear, and warns while a related repair is in flight. The
 * pack contributes a guard per feature set; the tab asks it and, when it
 * answers with a wrapper, routes the save through it instead of writing
 * straight away.
 *
 * A guard is a React hook, not a predicate, because what it reads is live
 * server state (the calibration history the warning comes from) and the row
 * has to re-render when that moves. It warns and confirms; it never blocks the
 * edit itself. Keyed by feature set like the annotations, and for the same
 * reason: that is the axis the rule varies on.
 *
 * Registration happens at app boot, before any device route can render.
 */

/**
 * Wraps a row's save. Called with the write the row would have made; it
 * decides when (and whether, after asking) to run it.
 */
export type PropertySaveWrapper = (save: () => void) => void

/**
 * A pack's save guard for one feature set. Called as a hook on every render
 * of a row in that set, with the row's node, property name and reported
 * value; returns a wrapper for that property's save, or `null` to save
 * directly.
 */
export type PropertySaveGuard = (
  nodeId: string,
  propertyName: string,
  reported: unknown
) => PropertySaveWrapper | null

const guards = new Map<string, PropertySaveGuard>()

const noGuard: PropertySaveGuard = () => null

/**
 * Register a pack's save guards, keyed by the feature set each guards.
 * Idempotent by feature-set name: re-registering replaces the previous entry.
 */
export function registerPropertySaveGuards(
  contributed: Readonly<Record<string, PropertySaveGuard>>
): void {
  for (const [featureSet, guard] of Object.entries(contributed)) {
    guards.set(featureSet, guard)
  }
}

/**
 * How this property's save has to run right now: a wrapper to route it
 * through, or `null` to save directly.
 *
 * The hook called is chosen by `featureSet`, which a row never changes, so the
 * hook order stays stable across renders.
 */
export function usePropertySaveGuard(
  featureSet: string,
  nodeId: string,
  propertyName: string,
  reported: unknown
): PropertySaveWrapper | null {
  const useGuard = guards.get(featureSet) ?? noGuard
  return useGuard(nodeId, propertyName, reported)
}

/** Test seam — drops every registration. */
export function clearPropertySaveGuards(): void {
  guards.clear()
}
