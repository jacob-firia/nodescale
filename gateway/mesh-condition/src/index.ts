// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * @iot/mesh-condition — the one definition of how good a mesh is.
 *
 * Every surface that grades a mesh — the gateway's Mesh Network badge, its
 * fleet poll dot, the bars on its mesh card, the cloud's gateway chip and its
 * reachability chart — reads the cut-offs and the words from here, so a site
 * that reads Fair in front of an operator cannot read Degraded one screen
 * away. The cut-offs live in `mesh-condition.json` so the gateway server's
 * Python copy can be checked against the same file (its parity test reads it
 * and `scenarios.json` directly).
 *
 * `deriveMeshVerdict` mirrors the gateway server's `build_mesh_health`
 * (gateway-server/src/core/gateway/rules/build_mesh_health.py) step for step,
 * strings included, so the cloud can say what the gateway would say from the
 * same inputs. It does not port the itemised `issues` list: that is the
 * gateway card's own drill-down, and no other surface renders it.
 */
import meshCondition from './mesh-condition.json' with { type: 'json' }

/**
 * Share of active devices (0 to 1) that must answer, strictly above, for the
 * mesh to read Healthy. Exactly this share reads Fair.
 *
 * Chosen by hand by the product owners, not measured — moving it is a product
 * decision, and the Python copy (`REACHABLE_GREEN_ABOVE_PCT`) moves with it.
 */
export const MESH_HEALTHY_ABOVE_SHARE: number = meshCondition.healthyAboveShare

/** Strictly above this share, up to the Healthy line, the mesh reads Fair.
 *  At or below it the mesh reads Degraded. */
export const MESH_FAIR_ABOVE_SHARE: number = meshCondition.fairAboveShare

/**
 * Transport resets in the gateway's rolling 24 h window at or above which the
 * mesh reads Unstable. One or two are recoveries the mesh made by itself;
 * three in a day is a transport that keeps failing, even if every device answers
 * between failures.
 */
export const MESH_RESETS_UNSTABLE_24H: number = meshCondition.resetsUnstable24h

/**
 * Consecutive poll cycles in which every device timed out, at which the gateway
 * resets its CoAP transport. A surface counting a stall shows it against this
 * limit ("3/5"), so the reader sees how close the next reset is. The gateway
 * server's `FLEET_TIMEOUT_RESET_THRESHOLD` is the copy that acts on it.
 */
export const MESH_STALL_RESET_CYCLES: number = meshCondition.stallResetCycles

/** The grade a share of answering devices earns on its own. */
export type ShareGrade = 'healthy' | 'fair' | 'degraded'

/**
 * Grade a share of active devices answering (0 to 1): above 90% healthy, above
 * 60% fair, the rest degraded. Both lines are strict, so exactly 90% is fair
 * and exactly 60% is degraded. Grade the raw ratio, never a rounded one:
 * 0.898 displays as 90% and must still read fair.
 */
export function gradeShare(share: number): ShareGrade {
  if (share > MESH_HEALTHY_ABOVE_SHARE) return 'healthy'
  if (share > MESH_FAIR_ABOVE_SHARE) return 'fair'
  return 'degraded'
}

/** True when a 24 h reset count marks the transport as unstable. */
export function isResetUnstable(count: number): boolean {
  return count >= MESH_RESETS_UNSTABLE_24H
}

/** The gateway's mesh verdict keys, as its API and heartbeat carry them. */
export type MeshVerdict =
  | 'ok'
  | 'fair'
  | 'degraded'
  | 'unstable'
  | 'down'
  | 'unknown'

/** The badge word for each verdict — the label half of colour+icon+label. */
export const MESH_VERDICT_LABEL: Readonly<Record<MeshVerdict, string>> = {
  ok: 'Healthy',
  fair: 'Fair',
  degraded: 'Degraded',
  unstable: 'Unstable',
  down: 'Down',
  unknown: 'Unknown',
}

/**
 * Semantic tone per verdict. Each app maps a tone to its own palette; the
 * colours are a render concern and stay with the app that renders them.
 * The gateway paints them green, yellow, red, orange, red and grey.
 */
export type MeshTone =
  | 'healthy'
  | 'fair'
  | 'degraded'
  | 'unstable'
  | 'down'
  | 'unknown'

export const MESH_VERDICT_TONE: Readonly<Record<MeshVerdict, MeshTone>> = {
  ok: 'healthy',
  fair: 'fair',
  degraded: 'degraded',
  unstable: 'unstable',
  down: 'down',
  unknown: 'unknown',
}

/** The gateway's aggregate poller verdict. */
export type PollerHealth = 'ok' | 'down' | 'unknown'

/**
 * Everything the verdict is derived from, in the camelCase this code uses.
 *
 * One set grades one mesh: a gateway with a mesh on each of two radios sends
 * one set per radio. A gateway whose mesh service never started has no CoAP
 * context; that is the same as `txWedgeActive: false`, `resetInProgress: false`,
 * `resetCount24h: 0`, `resetDowntimeMs24h: 0` and `lastResetTrigger: null`.
 */
export interface MeshHealthInputs {
  /** Devices the gateway knows about. */
  readonly registered: number
  /** Devices currently answering polls. */
  readonly online: number
  /** Devices inside a gateway-initiated reboot or firmware-install window. */
  readonly expectedDown: number
  /**
   * Fleet-wide poll success, 0-100, or null with no data. Carried for the
   * wire contract; the verdict does not read it (on the gateway it only
   * feeds the itemised issues).
   */
  readonly pollSuccessPct: number | null
  readonly pollerHealth: PollerHealth
  /** The gateway has lost its route to the mesh: every node polled failed with no route to host. */
  readonly noRouteToMesh: boolean
  /** The border router's transmitter is stalled; only a wsbrd restart clears it. */
  readonly txWedgeActive: boolean
  /** A CoAP context reset is mid-flight. */
  readonly resetInProgress: boolean
  /** Completed context resets in the rolling 24 h window. */
  readonly resetCount24h: number
  /** Measured polling time those resets cost, in ms. */
  readonly resetDowntimeMs24h: number
  /** Trigger recorded for the last reset (`recvq_stall`, `recvq_growth`, …). */
  readonly lastResetTrigger: string | null
}

/**
 * The same inputs as they travel between processes — the gateway route, the
 * heartbeat and `scenarios.json` all use these snake_case keys. This shape is
 * a contract: renaming a key breaks every producer and consumer at once.
 */
export interface MeshHealthWireInputs {
  readonly registered: number
  readonly online: number
  readonly expected_down: number
  readonly poll_success_pct: number | null
  readonly poller_health: PollerHealth
  /** Absent from gateways that report one mesh for the whole gateway; they do not grade it. */
  readonly no_route_to_mesh?: boolean
  readonly tx_wedge_active: boolean
  readonly reset_in_progress: boolean
  readonly reset_count_24h: number
  readonly reset_downtime_ms_24h: number
  readonly last_reset_trigger: string | null
}

export function fromWireInputs(wire: MeshHealthWireInputs): MeshHealthInputs {
  return {
    registered: wire.registered,
    online: wire.online,
    expectedDown: wire.expected_down,
    pollSuccessPct: wire.poll_success_pct,
    pollerHealth: wire.poller_health,
    noRouteToMesh: wire.no_route_to_mesh ?? false,
    txWedgeActive: wire.tx_wedge_active,
    resetInProgress: wire.reset_in_progress,
    resetCount24h: wire.reset_count_24h,
    resetDowntimeMs24h: wire.reset_downtime_ms_24h,
    lastResetTrigger: wire.last_reset_trigger,
  }
}

/** The core's word for many devices, as the gateway's own sentences use it. */
export const CORE_DEVICE_NOUN = 'devices'

/** How a product words the verdict's sentences. */
export interface MeshVerdictOptions {
  /**
   * The product's plural word for its devices, the same word its gateway
   * names (`PackRegistration.device_noun`). Defaults to `devices`.
   */
  readonly deviceNoun?: string
}

/** The verdict and the sentences an operator reads beside it. */
export interface MeshVerdictResult {
  readonly verdict: MeshVerdict
  readonly headline: string
  readonly detail: string | null
  readonly action: string | null
}

/**
 * What each reset trigger means, and what to do about it. Keys are the exact
 * values a gateway can record. Anything else — including a trigger a newer
 * gateway records before this table learns it — reads as `unknown`, as it
 * does on the gateway.
 *
 * A current gateway records only `recvq_stall` and `recvq_growth`. The
 * `fleet_timeout` and `errno_*` rows are for gateways older than the release
 * that stopped resetting the CoAP context on silence and on node errnos: the
 * cloud still hears from them, so their wording stays until none do.
 */
const UNKNOWN_TRIGGER_COPY: readonly [cause: string, action: string] = [
  'the gateway rebuilt its mesh transport for an unrecorded reason',
  'Watch for a repeat; check the gateway logs if it recurs.',
]

const TRIGGER_COPY: ReadonlyMap<
  string,
  readonly [cause: string, action: string]
> = new Map([
  [
    'fleet_timeout',
    [
      'every node stopped answering for several consecutive poll cycles',
      'Check the antenna feed, the border router, and site power.',
    ],
  ],
  [
    'recvq_stall',
    [
      "the gateway's socket reader stopped draining, so the mesh transport was rebuilt",
      'Check the RCP module and the wsbrd container.',
    ],
  ],
  [
    'recvq_growth',
    [
      "a node's transport error left the gateway's socket reader stalled, so the mesh transport was rebuilt",
      'Check the RCP module and the wsbrd container.',
    ],
  ],
  [
    'errno_econnrefused',
    [
      'nodes refused the CoAP connection',
      'Check whether nodes are rebooting or running mismatched firmware.',
    ],
  ],
  [
    'errno_ehostunreach',
    [
      'the Wi-SUN route to the mesh went stale',
      "Check the border router's routing table.",
    ],
  ],
  [
    'errno_enetunreach',
    [
      'IPv6 routing to the mesh is broken on the gateway host',
      'Check the Wi-SUN network interface on the gateway.',
    ],
  ],
  [
    'errno_ebadf',
    [
      'the mesh socket was closed unexpectedly',
      'Restart the gateway server if this repeats.',
    ],
  ],
  ['unknown', UNKNOWN_TRIGGER_COPY],
])

const NO_ROUTE_HEADLINE =
  'The gateway has no route to the mesh: every node polled failed with no route to host.'
const NO_ROUTE_DETAIL =
  "Nothing is being monitored while this persists, and rebuilding the gateway's socket will not help."
const NO_ROUTE_ACTION =
  'Check the radio co-processor and the border router (wsbrd): the mesh interface or its route is gone.'

const TX_WEDGE_HEADLINE =
  'The border router has stopped transmitting — the mesh cannot recover on its own.'
const TX_WEDGE_ACTION =
  'Restart the border router (wsbrd). A context reset will not clear a TX wedge.'

/**
 * Python's `round()`: halves go to the even neighbour (22.5 → 22), where
 * `Math.round` goes up (22.5 → 23). The copy must print the number the
 * gateway prints, so the rate and downtime phrases round the Python way.
 * `x - floor(x)` is exact for any double this code sees, so the half test is
 * exact too.
 */
function roundHalfEven(x: number): number {
  const floor = Math.floor(x)
  const fraction = x - floor
  if (fraction < 0.5) return floor
  if (fraction > 0.5) return floor + 1
  return floor % 2 === 0 ? floor : floor + 1
}

/** Reset count with its rate, because a bare count has no denominator. */
function resetPhrase(resetCount24h: number): string {
  if (resetCount24h <= 1)
    return `${String(resetCount24h)} transport reset in 24h`
  const minutes = roundHalfEven((24 * 60) / resetCount24h)
  return `${String(resetCount24h)} transport resets in 24h — about one every ${String(minutes)} min`
}

/** Measured polling time lost to resets, or null when nothing was lost. */
function downtimePhrase(downtimeMs: number): string | null {
  if (downtimeMs <= 0) return null
  const seconds = downtimeMs / 1000
  if (seconds < 90)
    return `about ${String(roundHalfEven(seconds))}s of polling lost in 24h`
  return `about ${String(roundHalfEven(seconds / 60))} min of polling lost in 24h`
}

const SHARE_VERDICT: Readonly<Record<ShareGrade, MeshVerdict>> = {
  healthy: 'ok',
  fair: 'fair',
  degraded: 'degraded',
}

/**
 * Roll one mesh's state up into a verdict and the sentences behind it, most
 * severe state first: no devices at all, no route to the mesh, a TX wedge, a silent mesh, a reset in flight,
 * repeated resets, and only then the share of devices answering.
 */
export function deriveMeshVerdict(
  inputs: MeshHealthInputs,
  options: MeshVerdictOptions = {},
): MeshVerdictResult {
  const { registered, online, expectedDown, pollerHealth } = inputs
  const noun = options.deviceNoun ?? CORE_DEVICE_NOUN

  if (registered === 0) {
    return {
      verdict: 'unknown',
      headline: 'No nodes have registered with this gateway yet.',
      detail: null,
      action: 'Confirm the border router is running and nodes are powered.',
    }
  }

  // Planned silence is not a fault; clamped because the counters are sampled
  // independently and can briefly disagree.
  const unreachable = Math.max(0, registered - online - expectedDown)

  // No route to the mesh outranks everything: the host has lost its path to
  // the mesh, so no node can answer and nothing the gateway does to its
  // socket will bring one back.
  if (inputs.noRouteToMesh) {
    return {
      verdict: 'down',
      headline: NO_ROUTE_HEADLINE,
      detail: NO_ROUTE_DETAIL,
      action: NO_ROUTE_ACTION,
    }
  }

  // A TX wedge is the other state the gateway cannot fix by itself, so it
  // must never read as self-healing.
  if (inputs.txWedgeActive) {
    return {
      verdict: 'down',
      headline: TX_WEDGE_HEADLINE,
      detail: downtimePhrase(inputs.resetDowntimeMs24h),
      action: TX_WEDGE_ACTION,
    }
  }

  // Zero online does not mean down while the poller is still "unknown": devices
  // from a previous run are registered from boot, so nobody answering is the
  // normal state for the first poll cycle after a restart.
  if (pollerHealth === 'down' || (online === 0 && pollerHealth !== 'unknown')) {
    return {
      verdict: 'down',
      headline: `No node has answered a poll — all ${String(registered)} ${noun} are silent.`,
      detail: 'Nothing is being monitored while this persists.',
      action: 'Check the border router, the antenna feed, and site power.',
    }
  }

  if (inputs.resetInProgress) {
    return {
      verdict: 'unstable',
      headline: 'The gateway is rebuilding its mesh transport right now.',
      detail: 'Polls will resume within a few seconds.',
      action: null,
    }
  }

  if (isResetUnstable(inputs.resetCount24h)) {
    const [cause, action] =
      TRIGGER_COPY.get(inputs.lastResetTrigger ?? 'unknown') ??
      UNKNOWN_TRIGGER_COPY
    const downtime = downtimePhrase(inputs.resetDowntimeMs24h)
    const detail = downtime
      ? `Most recently, ${cause}. That is ${downtime} — the fleet recovers on its own, but the cause is not fixed.`
      : `Most recently, ${cause}.`
    return {
      verdict: 'unstable',
      headline: `The mesh transport keeps restarting itself — ${resetPhrase(inputs.resetCount24h)}.`,
      detail,
      action,
    }
  }

  // From here the verdict is reachability alone: the share of active devices
  // answering. Expected-down devices are planned silence and leave the
  // denominator; with no active devices there is nothing failing to answer.
  const active = Math.max(0, registered - expectedDown)
  const verdict = SHARE_VERDICT[gradeShare(active > 0 ? online / active : 1)]

  if (unreachable > 0) {
    return {
      verdict,
      headline: `${String(unreachable)} of ${String(registered)} ${noun} are not answering.`,
      detail: null,
      action: null,
    }
  }

  return {
    verdict,
    headline:
      expectedDown === 0
        ? `All ${String(registered)} ${noun} reachable.`
        : `All ${String(registered - expectedDown)} active ${noun} reachable.`,
    detail: null,
    action: null,
  }
}
