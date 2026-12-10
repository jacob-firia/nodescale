// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm-type slot mechanism — how the console draws the alarm types a pack's
 * devices raise (`WebPack.alarmTypes`).
 *
 * The gateway treats alarm types as an open vocabulary: a pack registers its
 * own, with their criticality and catalog. The console follows it. The
 * framework draws its own types, and the alarm pill, the recovery hint and the
 * Type filter ask here for any other, falling back to a neutral rendering for
 * a type no pack describes.
 *
 * Registration happens at app boot (`composeWebPack`), before any route can
 * render.
 */
import type { AlarmTypePresentation } from '../../device-registry/contract'

const typesByPack = new Map<
  string,
  Readonly<Record<string, AlarmTypePresentation>>
>()

/**
 * Register one pack's alarm types.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry.
 */
export function registerAlarmTypes(
  packId: string,
  types: Readonly<Record<string, AlarmTypePresentation>>
): void {
  typesByPack.set(packId, types)
}

/**
 * Every registered alarm type, packs in registration order. A type two packs
 * describe is listed once, as the later pack describes it.
 */
export function registeredAlarmTypes(): ReadonlyMap<
  string,
  AlarmTypePresentation
> {
  const merged = new Map<string, AlarmTypePresentation>()
  for (const types of typesByPack.values()) {
    for (const [type, presentation] of Object.entries(types)) {
      merged.set(type, presentation)
    }
  }
  return merged
}

/** How a pack draws `type`, or `undefined` when no pack describes it. */
export function registeredAlarmType(
  type: string
): AlarmTypePresentation | undefined {
  let found: AlarmTypePresentation | undefined
  for (const types of typesByPack.values()) {
    if (Object.prototype.hasOwnProperty.call(types, type)) found = types[type]
  }
  return found
}

/** Test seam — drops every registration. */
export function clearAlarmTypes(): void {
  typesByPack.clear()
}
