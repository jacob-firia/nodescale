// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Sensor-channel label slot mechanism — what a pack calls a device's numbered
 * sensor channels (`WebPack.sensorChannelLabel`).
 *
 * An alarm names the channel it is on by number. How a board lays its
 * channels out, and what it prints beside each, is the pack's knowledge, so a
 * generic surface asks here for the name and falls back to the number when no
 * pack gives one.
 *
 * Registration happens at app boot (`composeWebPack`), before any route can
 * render.
 */

type SensorChannelLabeler = (channelId: number) => string | undefined

const labelersByPack = new Map<string, SensorChannelLabeler>()

/**
 * Register one pack's labeler, or drop it when the pack has none.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry.
 */
export function registerSensorChannelLabel(
  packId: string,
  labeler: SensorChannelLabeler | undefined
): void {
  if (labeler) labelersByPack.set(packId, labeler)
  else labelersByPack.delete(packId)
}

/**
 * The first name a registered pack gives the channel, packs in registration
 * order, or `undefined` when none names it.
 */
export function sensorChannelLabel(channelId: number): string | undefined {
  for (const labeler of labelersByPack.values()) {
    const label = labeler(channelId)
    if (label !== undefined) return label
  }
  return undefined
}

/** Test seam — drops every registration. */
export function clearSensorChannelLabels(): void {
  labelersByPack.clear()
}
