// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How a screen that counts the fleet words what it counted.
 *
 * The gateway decides what a fleet count includes (`operational_rules` and
 * `alarm_scope` on the server): a device the operator took out of service is
 * left out of every count that answers "how is the site doing?" (devices
 * online, totals by device kind, alarm counts), and stays in every list and on
 * the map. The screens only report the numbers. What they owe the operator is
 * to say when rows were left out, so "5 devices" beside a list of 8 reads as a
 * rule and not a bug; these helpers are that sentence, written once.
 */

/**
 * `+3 out of service` beside a count that left three devices out, or null when
 * it left none out (the note would be noise).
 */
export function outOfServiceNote(
  count: number | null | undefined
): string | null {
  return count != null && count > 0 ? `+${count} out of service` : null
}

/** Join the parts of a count line that are present with a middle dot. */
export function joinCountParts(
  ...parts: ReadonlyArray<string | null | undefined>
): string {
  return parts.filter((p): p is string => !!p).join(' · ')
}

/** The fields a tag scanning count reads off a device in the node list. */
export interface TagScanningDevice {
  readonly isTagNode?: boolean | null
  readonly tagScanEnabled?: boolean | null
}

export interface TagScanningCount {
  /** Devices that can scan for tags (they carry `tagctl`). */
  readonly capable: number
  /** Of those, the ones reporting scanning on. */
  readonly scanning: number
}

/**
 * The one count of tag scanning. Every tag-capable device is in it, in service
 * or not: scanning is a radio setting the operator changes fleet-wide with a
 * fleet command, which acts on parked rows too, so every screen that shows it
 * (the fleet commands screen, the tags overview) counts the same set.
 */
export function countTagScanning(
  devices: ReadonlyArray<TagScanningDevice>
): TagScanningCount {
  const capable = devices.filter(d => d.isTagNode === true)
  return {
    capable: capable.length,
    scanning: capable.filter(d => d.tagScanEnabled === true).length,
  }
}
