// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * An update, planned: what is sent, how, and to which nodes.
 *
 * Pure: no React, no API. The new-update screen holds a plan's choices and
 * renders what these functions make of them. The kinds, their labels and
 * their order are the gateway's served target list (`ServedTargets`), which
 * every function that names or orders a kind takes.
 *
 * Two ways to send:
 * - **Broadcast** (a multicast update): any mix of the served kinds (each
 *   chip's image, an application bundle), each sent once to the
 *   chosen nodes on one mesh and installed on the nodes that received it,
 *   before the next goes out. A node that does not receive one is left not
 *   updated, with the reason, and is sent again later. The way to update a
 *   network, and the default.
 * - **Direct** (a rollout): node by node, each fetching what it needs over
 *   TFTP. The operator's explicit choice, for a node or two, or for the nodes
 *   a broadcast could not reach.
 */

import {
  APP_PROCESSOR,
  byDisplayOrder,
  formatDeviceVersion,
  formatTargetLabel,
  formatTargetsLabel,
  processorLabel,
  runsVersion,
  targetStepOrder,
  type ServedTargets,
} from '../../../entities/firmware'
import type {
  MulticastCandidate,
  NodeSummaryFlat,
} from '../../../shared/api/generated/types.gen'

export type SendMethod = 'broadcast' | 'direct'

/**
 * The version chosen for each kind, by the served target's id; a kind absent
 * or null is left as it is.
 */
export type UpdateTargets = Readonly<Record<string, string | null>>

/** The kinds chosen, in the order the screens list them (the served order). */
function chosen(targets: UpdateTargets, served: ServedTargets): string[] {
  return Object.keys(targets)
    .filter(p => targets[p] !== null && targets[p] !== undefined)
    .sort(byDisplayOrder(served))
}

/** "Radio v0.6, Main chip v1.3", in the order an update applies them (`applyOrder`). */
export function describeSteps(
  targets: UpdateTargets,
  served: ServedTargets
): string {
  const order = targetStepOrder(served)
  const rank = (p: string): number => {
    const i = order.indexOf(p)
    return i === -1 ? order.length : i
  }
  return chosen(targets, served)
    .sort((a, b) => rank(a) - rank(b))
    .map(p => formatTargetLabel(p, targets[p]!, served))
    .join(', ')
}

/** The chosen targets as the gateway takes them, `{ mainchip: "1.0", app: "envsensor@0.3.0" }`. */
export function toFirmwareTargets(
  targets: UpdateTargets
): Record<string, string> {
  const result: Record<string, string> = {}
  for (const processor of Object.keys(targets).sort()) {
    const version = targets[processor]
    if (version !== null && version !== undefined) result[processor] = version
  }
  return result
}

export function hasTargets(targets: UpdateTargets): boolean {
  return Object.values(targets).some(v => v !== null && v !== undefined)
}

/** "Main chip v1.0, App envsensor v0.3.0", in the served order. */
export function describeTargets(
  targets: UpdateTargets,
  served: ServedTargets
): string {
  return formatTargetsLabel(toFirmwareTargets(targets), ', ', served)
}

export type BroadcastAvailability =
  | { readonly available: true; readonly processors: readonly string[] }
  | { readonly available: false; readonly reason: string }

/** Whether a broadcast can carry these targets, and why not when it cannot. */
export function broadcastAvailability(
  targets: UpdateTargets,
  served: ServedTargets
): BroadcastAvailability {
  const chosenKinds = chosen(targets, served)
  if (chosenKinds.length === 0) {
    return {
      available: false,
      reason: 'Choose a firmware image or an application to broadcast.',
    }
  }
  return { available: true, processors: chosenKinds }
}

/** Broadcast whenever there is something to send; TFTP is the operator's choice. */
export function defaultMethod(targets: UpdateTargets): SendMethod {
  return hasTargets(targets) ? 'broadcast' : 'direct'
}

/** One node as the plan offers it. */
export interface PlanNodeRow {
  readonly id: string
  readonly name: string
  readonly online: boolean
  readonly mesh: string | null
  /** The device's kind (`env_sensor`, `pump`); null when the gateway did not say. */
  readonly kind: string | null
  /** What it runs now, for the kinds being sent: "Main chip 0.9", "envsensor 0.2.0". */
  readonly versionsLabel: string
  /** False when the node cannot take this update (shown, not offered). */
  readonly selectable: boolean
  /** Ticked when the plan opens: every node that can take it and needs it. */
  readonly preselected: boolean
  /** Why it is not offered, or what to know about it; null when nothing. */
  readonly note: string | null
}

export type PlanNode = Pick<
  NodeSummaryFlat,
  'id' | 'name' | 'online' | 'mesh' | 'firmwareVersions' | 'appCur' | 'featureSets'
> & { readonly kind: string | null }

/** What a node runs: each image target's version by its id, and its application. */
type Running = Pick<PlanNode, 'firmwareVersions' | 'appCur'>

function reported(node: Running, processor: string): string | number | null {
  if (processor === APP_PROCESSOR) return node.appCur
  return node.firmwareVersions[processor] ?? null
}

/**
 * A reported version as the library writes it: an image's number reads "1.0"
 * for 1 (the node reports a float), a bundle's string as it is.
 */
function versionText(current: string | number): string {
  if (typeof current === 'string') return current
  return Number.isInteger(current) ? current.toFixed(1) : String(current)
}

function versionsLabel(
  node: Running,
  processors: readonly string[],
  served: ServedTargets
): string {
  return processors
    .map(p => {
      const current = reported(node, p)
      const shown =
        current === null ? null : formatDeviceVersion(p, versionText(current))
      if (p === APP_PROCESSOR) return shown ?? 'no app'
      return `${processorLabel(p, served)} ${shown ?? '?'}`
    })
    .join(' · ')
}

function runsAll(
  node: Running,
  targets: UpdateTargets,
  served: ServedTargets
): boolean {
  return chosen(targets, served).every(p =>
    runsVersion(reported(node, p), targets[p]!)
  )
}

/**
 * The nodes a direct update can go to. A node that does not carry the `app`
 * feature set runs no application and is not offered one; a node not read
 * yet is offered, and the gateway judges it when the rollout reaches it.
 */
export function toDirectNodeRows(
  nodes: readonly PlanNode[],
  targets: UpdateTargets,
  served: ServedTargets
): PlanNodeRow[] {
  const processors = chosen(targets, served)
  return [...nodes]
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
    .map(node => {
      const known = node.featureSets.length > 0
      const noApps =
        (targets[APP_PROCESSOR] ?? null) !== null &&
        known &&
        !node.featureSets.includes(APP_PROCESSOR)
      const upToDate = runsAll(node, targets, served)
      const note = noApps
        ? 'Runs no applications'
        : upToDate
          ? 'Already up to date'
          : !known
            ? 'Not read yet: the gateway checks it when the update reaches it'
            : !node.online
              ? 'Offline: updates when it is back'
              : null
      return {
        id: node.id,
        name: node.name,
        online: node.online,
        mesh: node.mesh,
        kind: node.kind,
        versionsLabel: versionsLabel(node, processors, served),
        selectable: !noApps,
        preselected: !noApps && !upToDate,
        note,
      }
    })
}

/**
 * The nodes a broadcast can take, as the gateway judges them for these targets
 * on this mesh: eligible ones ticked, others shown with the gateway's reason
 * (a node on another mesh named by that mesh's protocol). `only`, when given,
 * is the nodes to tick instead (a send-again of the nodes an update left).
 */
export function toBroadcastNodeRows(
  candidates: readonly MulticastCandidate[],
  processors: readonly string[],
  campaignMesh: string,
  meshLabelOf: (meshId: string) => string,
  served: ServedTargets
): PlanNodeRow[] {
  return [...candidates]
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
    .map(c => ({
      id: c.nodeId,
      name: c.name,
      online: c.online,
      mesh: c.meshId,
      kind: c.deviceType,
      versionsLabel: versionsLabel(
        { firmwareVersions: c.versions, appCur: c.appCur ?? null },
        processors,
        served
      ),
      selectable: c.selectable,
      preselected: c.eligible && c.selectable,
      note:
        c.meshId !== null && c.meshId !== campaignMesh
          ? `On the ${meshLabelOf(c.meshId)} mesh`
          : (c.reason ??
            (c.online ? null : 'Offline: enrolls when it is back')),
    }))
}

/** Which nodes the target table shows: one mesh (or all), online or not, one kind (or all). */
export interface TargetFilter {
  /** A mesh id; null shows every mesh (a direct update only). */
  readonly mesh: string | null
  readonly online: 'all' | 'online' | 'offline'
  /** A device kind; null shows every kind. */
  readonly kind: string | null
}

export const NO_FILTER: TargetFilter = { mesh: null, online: 'all', kind: null }

/**
 * The rows a filter shows. A node whose mesh is not known yet shows under
 * any mesh: it has not been polled, and hiding it would hide it everywhere.
 */
export function filterRows(
  rows: readonly PlanNodeRow[],
  filter: TargetFilter
): PlanNodeRow[] {
  return rows.filter(
    r =>
      (filter.mesh === null || r.mesh === null || r.mesh === filter.mesh) &&
      (filter.online === 'all' || r.online === (filter.online === 'online')) &&
      (filter.kind === null || r.kind === filter.kind)
  )
}

/** The distinct non-null values of one field, sorted, for a filter's choices. */
export function distinctOf(
  rows: readonly PlanNodeRow[],
  field: 'mesh' | 'kind'
): string[] {
  const values = new Set<string>()
  for (const r of rows) {
    const v = r[field]
    if (v !== null) values.add(v)
  }
  return [...values].sort()
}

/** One page of a list, clamped so a shrinking list never strands the view. */
export interface Paged<T> {
  readonly items: readonly T[]
  readonly page: number
  readonly totalPages: number
  /** "1–25 of 40". */
  readonly rangeLabel: string
}

export function pageOf<T>(
  items: readonly T[],
  page: number,
  pageSize: number
): Paged<T> {
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize))
  const current = Math.min(Math.max(1, page), totalPages)
  const start = (current - 1) * pageSize
  const shown = items.slice(start, start + pageSize)
  return {
    items: shown,
    page: current,
    totalPages,
    rangeLabel:
      items.length === 0
        ? '0 of 0'
        : `${start + 1}–${start + shown.length} of ${items.length}`,
  }
}

/** The ids a plan opens with ticked. */
export function preselectedIds(rows: readonly PlanNodeRow[]): Set<string> {
  return new Set(rows.filter(r => r.preselected).map(r => r.id))
}

/** The ticked ids that are still offered (a row can stop being offered as targets change). */
export function selectedOffered(
  rows: readonly PlanNodeRow[],
  selected: ReadonlySet<string>
): string[] {
  return rows.filter(r => r.selectable && selected.has(r.id)).map(r => r.id)
}

/**
 * POST /firmware/rollouts, as these screens send it: every node at once, no
 * approval gates. Nodes at a time and retries are left to the gateway's
 * firmware settings (the Config tab).
 */
export interface RolloutRequest {
  readonly nodeIds: readonly string[]
  readonly firmwareTargets: Readonly<Record<string, string>>
  readonly stagePercentages: readonly number[]
  readonly autoAdvanceStages: boolean
}

export function toRolloutRequest(
  targets: Readonly<Record<string, string>>,
  nodeIds: readonly string[]
): RolloutRequest {
  return {
    nodeIds,
    firmwareTargets: targets,
    // The gateway's own default is three staged waves behind approval gates;
    // these screens send to every chosen node at once.
    stagePercentages: [100],
    autoAdvanceStages: true,
  }
}

/**
 * POST /firmware/multicast/update/start. The pace (rate, fragment, nodes
 * applying at once) is the gateway's firmware settings'.
 */
export interface BroadcastRequest {
  readonly targets: Readonly<Record<string, string>>
  readonly nodeIds: readonly string[]
  readonly mesh: string | null
}

export function toBroadcastRequest(
  targets: UpdateTargets,
  nodeIds: readonly string[],
  mesh: string | null
): BroadcastRequest {
  return { targets: toFirmwareTargets(targets), nodeIds, mesh }
}

/** The targets an update carried, as the plan holds them (for a send-again). */
export function toUpdateTargets(
  targets: Readonly<Record<string, string>>
): UpdateTargets {
  return { ...targets }
}

/**
 * The mesh a broadcast opens on: the one with the most eligible nodes, the
 * gateway's own default on a tie (or before any answer).
 */
export function bestBroadcastMesh(
  byMesh: ReadonlyMap<string, { readonly items: readonly MulticastCandidate[] }>,
  gatewayDefault: string | null
): string | null {
  let best = gatewayDefault
  let bestCount =
    gatewayDefault === null
      ? -1
      : (byMesh.get(gatewayDefault)?.items.filter(c => c.eligible).length ?? -1)
  for (const [mesh, answer] of byMesh) {
    const count = answer.items.filter(c => c.eligible).length
    if (count > bestCount) {
      best = mesh
      bestCount = count
    }
  }
  return best
}
