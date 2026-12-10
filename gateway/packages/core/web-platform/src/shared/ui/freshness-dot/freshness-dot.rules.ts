// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { FreshnessColor, FreshnessEntry } from '../../lib/freshness'

/** Key the device-contact source registers under. */
export const DEVICE_CONTACT_KEY = 'device-contact'

export interface DotStateInputs {
  /**
   * The device's own mesh-contact entry, when the page has one. Its presence
   * is what switches the dot between its two scopes.
   */
  contact?: FreshnessEntry | null
  /** Each mesh's last finished cycle, for a page with no device in view. */
  meshes: readonly MeshCycle[]
}

export interface MeshCycle {
  /** The mesh's name for an operator (`meshLabel`). */
  label: string
  color: FreshnessColor
  /** Replies and targets in the cycle the colour was graded on, for the spoken form. */
  replies: number
  targets: number
}

export interface Dot {
  color: FreshnessColor
  ariaLabel: string
}

export interface DotState {
  /**
   * One dot on a device page; one per mesh elsewhere, because each mesh is
   * polled by itself and a colour read across two would describe neither.
   */
  dots: Dot[]
  /** True when the dot is reporting one device's mesh contact and nothing else. */
  isDeviceScoped: boolean
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/** Spoken form of one device's mesh contact — the only fact the dot carries
 *  on a device page, so it stands alone rather than qualifying anything. */
function contactSummary(entry: FreshnessEntry): string {
  const poll = entry.poll
  // Offline and never-contacted are both grey, so only the words tell them
  // apart: the gateway's own offline verdict decides which.
  if (entry.online === false) return 'Mesh: device offline'
  if (entry.color === 'gray') return 'Mesh: never contacted'
  if (poll && poll.failedPolls > 0) {
    return `Mesh: ${poll.failedPolls} of ${poll.maxFailedPolls} polls dropped`
  }
  return 'Mesh: device responding'
}

/**
 * Spoken form of a mesh's dot colour, so the two cannot describe different cycles.
 * Both are the last *finished* cycle: a screen reader hearing "4 of 100" while
 * a sweep is a fifth of the way through would be told the site is failing.
 * Zero targets is "nothing was asked", which is a different statement from
 * "nothing answered".
 */
function fleetSummary(label: string, replies: number, targets: number): string {
  if (targets <= 0) return `${label} poll cycle: no completed cycle yet`
  return `${label} last poll cycle: ${replies} of ${targets} devices responded`
}

// ---------------------------------------------------------------------------
// Main export
// ---------------------------------------------------------------------------

/**
 * The dot has exactly two scopes, and says one thing in each.
 *
 * On a device page it is JUST about that device's mesh connectivity.
 * The browser→gateway transport is a real fact but a different one, and letting
 * it tint the dot meant an operator could not tell "my tab is reconnecting"
 * from "the device stopped answering" — the two situations with the most
 * different responses.
 *
 * Everywhere else there is no single device to speak for, so the dots report
 * how each mesh's current poll cycle is going, one dot per mesh. That replaces an older ladder in
 * which transport degradation could outrank the page's registered data sources,
 * and the replacement is deliberate on the same grounds as the device rule: the
 * dot must be the colour of the thing its own popover is about, or the two
 * disagree and the operator has to work out which one to believe.
 *
 * The cost is that browser→gateway transport is now reported nowhere. That was
 * accepted rather than overlooked: a gateway a browser cannot reach shows it
 * across the whole page long before anyone hovers a dot, as every poll on it
 * fails at once.
 */
export function computeDotState(inputs: DotStateInputs): DotState {
  const { contact, meshes } = inputs

  if (contact) {
    return {
      dots: [{ color: contact.color, ariaLabel: contactSummary(contact) }],
      isDeviceScoped: true,
    }
  }

  if (meshes.length === 0) {
    return {
      dots: [{ color: 'gray', ariaLabel: 'Poll cycle: no mesh is running' }],
      isDeviceScoped: false,
    }
  }

  return {
    dots: meshes.map(mesh => ({
      color: mesh.color,
      ariaLabel: fleetSummary(mesh.label, mesh.replies, mesh.targets),
    })),
    isDeviceScoped: false,
  }
}

/**
 * The word beside the dot, when the caller asks for one: "Live" while every
 * dot is green, and nothing otherwise. A yellow, red or grey dot never reads
 * "Live"; it has no word of its own yet, so it stands alone and its hover card
 * and accessible name say what it means.
 */
export function freshnessLabel(dots: readonly Dot[]): string | null {
  return dots.length > 0 && dots.every(dot => dot.color === 'green')
    ? 'Live'
    : null
}
