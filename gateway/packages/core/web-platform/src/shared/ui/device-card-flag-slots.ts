// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device-card flag slot mechanism — the conditions a pack's devices are in
 * that their list card calls out beside their alarms
 * (`WebPack.deviceCardFlags`).
 *
 * The framework's card knows a device's alarms; a pack whose devices have
 * switches or states of their own worth seeing from the list (a valve left
 * open, a guard removed) names them here, read off the device's row.
 *
 * Registration happens at app boot (`composeWebPack`), before any route can
 * render.
 */
import type {
  DeviceCardFlag,
  DeviceCardRecord,
} from '../../device-registry/contract'

type FlagsOf = (device: DeviceCardRecord) => readonly DeviceCardFlag[]

const flagsByPack = new Map<string, FlagsOf>()

/**
 * Register one pack's flags, or drop them when the pack has none.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry.
 */
export function registerDeviceCardFlags(
  packId: string,
  flagsOf: FlagsOf | undefined
): void {
  if (flagsOf) flagsByPack.set(packId, flagsOf)
  else flagsByPack.delete(packId)
}

/** Every registered pack's flags for a device, packs in registration order. */
export function deviceCardFlags(
  device: DeviceCardRecord
): readonly DeviceCardFlag[] {
  return [...flagsByPack.values()].flatMap(flagsOf => flagsOf(device))
}

/** Test seam — drops every registration. */
export function clearDeviceCardFlags(): void {
  flagsByPack.clear()
}
