// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A multicast update, as the screens show it. Pure.
 *
 * An update runs a step per kind it carries, in the order the gateway applies
 * them (each fed chip, then the chip the node's core runs on, then the
 * application). Each kind is named by the served target list. Each step sends its image to the step's nodes and
 * installs it on the ones that received it; a node that did not, or whose
 * install failed, leaves the update not updated, with the reason the gateway
 * gives, and is sent again from here once whatever stopped it is fixed.
 */

import {
  formatTargetLabel,
  processorLabel,
  type ServedTargets,
} from '../../../entities/firmware'
import type {
  MulticastUpdateNode,
  MulticastUpdateStep,
  MulticastUpdateView,
} from '../../../shared/api/generated/types.gen'
import { broadcastMeshLabel } from './broadcast-view'
import type { StatusView } from './rollout-view'

type Update = MulticastUpdateView

export function isLiveUpdate(u: Pick<Update, 'status'>): boolean {
  return u.status === 'running' || u.status === 'paused'
}

function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

const PAUSE_WORDS: Readonly<Record<string, string>> = {
  operator: 'Paused.',
  gateway_restart: 'Paused by a gateway restart. Resume to carry on from where it was.',
  sender: 'Paused: sending failed.',
}

export function updateStatus(
  u: Pick<Update, 'status' | 'steps' | 'stepIndex' | 'updated' | 'notUpdated'>
): StatusView {
  switch (u.status) {
    case 'running': {
      const phase = u.steps[u.stepIndex]?.phase
      return phase === 'applying'
        ? { label: 'Applying', color: 'blue' }
        : { label: 'Sending', color: 'cyan' }
    }
    case 'paused':
      return { label: 'Paused', color: 'yellow' }
    case 'done':
      return u.notUpdated === 0
        ? { label: 'Done', color: 'green' }
        : u.updated === 0
          ? { label: 'Not updated', color: 'red' }
          : { label: 'Partly done', color: 'orange' }
    case 'cancelled':
      return { label: 'Cancelled', color: 'gray' }
    default:
      return { label: u.status, color: 'gray' }
  }
}

export interface StepRow {
  readonly key: string
  /** "Main chip v0.5". */
  readonly label: string
  readonly phase: MulticastUpdateStep['phase']
  readonly status: StatusView
  /** "Sending to 3 nodes", "Applying: 2 of 3 done", "3 updated · 1 failed". */
  readonly words: string
  readonly current: boolean
}

function stepWords(s: MulticastUpdateStep): string {
  switch (s.phase) {
    case 'pending':
      return 'Waiting for the step before it'
    case 'skipped':
      return 'Every node already runs it'
    case 'sending':
      return `Sending to ${plural(s.nodes, 'node')}`
    case 'applying':
      return `Installing on the ${s.staged} that received it: ${s.applied + s.failed} of ${s.staged} done`
    case 'done': {
      const lost = s.nodes - s.applied
      return `${s.applied} of ${plural(s.nodes, 'node')} installed it` + (lost > 0 ? ` · ${lost} not` : '')
    }
    default:
      return s.phase
  }
}

const STEP_STATUS: Readonly<Record<string, StatusView>> = {
  pending: { label: 'Waiting', color: 'gray' },
  sending: { label: 'Sending', color: 'cyan' },
  applying: { label: 'Applying', color: 'blue' },
  done: { label: 'Done', color: 'green' },
  skipped: { label: 'Not needed', color: 'gray' },
}

function stepStatus(s: MulticastUpdateStep): StatusView {
  if (s.phase === 'done' && s.applied < s.nodes) {
    return s.applied === 0
      ? { label: 'Not installed', color: 'red' }
      : { label: 'Partly done', color: 'orange' }
  }
  return STEP_STATUS[s.phase] ?? { label: s.phase, color: 'gray' }
}

export function toStepRows(u: Update, served: ServedTargets): StepRow[] {
  return u.steps.map((s, i) => ({
    key: s.processor,
    label: formatTargetLabel(s.processor, s.version, served),
    phase: s.phase,
    status: stepStatus(s),
    words: stepWords(s),
    current: isLiveUpdate(u) && i === u.stepIndex,
  }))
}

/** What an update installs, in the order its steps run. */
export function stepsLabel(
  u: Pick<Update, 'steps'>,
  served: ServedTargets
): string {
  return u.steps
    .map(s => formatTargetLabel(s.processor, s.version, served))
    .join(', ')
}

export interface UpdateSummary {
  /** "Radio v0.6, Main chip v1.3, App envsensor v0.3.3 to 3 nodes on Thread", in the order the steps run. */
  readonly title: string
  readonly status: StatusView
  readonly live: boolean
  /** The current step, while one sends; its campaign is the broadcast. */
  readonly sendingStep: MulticastUpdateStep | null
  readonly pauseWords: string | null
  /** "2 updated · 1 not updated · 0 in progress". */
  readonly countsLabel: string
  /** The share of the update's nodes that have finished, 0–100. */
  readonly progress: number
  readonly gatewaySummary: string
}

export function toUpdateSummary(
  u: Update,
  served: ServedTargets
): UpdateSummary {
  const live = isLiveUpdate(u)
  const step = live ? (u.steps[u.stepIndex] ?? null) : null
  const finished = u.updated + u.notUpdated
  return {
    title: `${stepsLabel(u, served)} to ${plural(u.nodes, 'node')} on ${broadcastMeshLabel(u.meshId)}`,
    status: updateStatus(u),
    live,
    sendingStep: step !== null && step.phase === 'sending' ? step : null,
    pauseWords:
      u.status === 'paused' && u.pauseReason
        ? [PAUSE_WORDS[u.pauseReason] ?? 'Paused.', u.pauseDetail].filter(Boolean).join(' ')
        : null,
    countsLabel:
      `${u.updated} updated · ${u.notUpdated} not updated` + (live ? ` · ${u.inProgress} in progress` : ''),
    progress: u.nodes === 0 ? 0 : Math.round((finished / u.nodes) * 100),
    gatewaySummary: u.summary,
  }
}

/** The nodes an update left not updated: a send-again's targets. */
export function notUpdatedIds(nodes: readonly MulticastUpdateNode[]): string[] {
  return nodes.filter(n => n.state === 'not_updated').map(n => n.nodeId)
}

export interface UpdateNodeRow {
  readonly id: string
  readonly name: string
  readonly online: boolean
  /** The step's served label ("Main chip", "App"), or "—" once updated. */
  readonly step: string
  readonly state: MulticastUpdateNode['state']
  readonly label: string
  readonly color: string
  readonly pct: number | null
}

const STATE_COLOR: Readonly<Record<MulticastUpdateNode['state'], string>> = {
  waiting: 'gray',
  sending: 'cyan',
  staged: 'indigo',
  applying: 'blue',
  updated: 'green',
  not_updated: 'red',
}

export function toUpdateNodeRows(
  nodes: readonly MulticastUpdateNode[],
  served: ServedTargets
): UpdateNodeRow[] {
  return [...nodes]
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
    .map(n => ({
      id: n.nodeId,
      name: n.name,
      online: n.online,
      step: n.step === null ? '—' : processorLabel(n.step, served),
      state: n.state,
      label: n.stateLabel,
      color: STATE_COLOR[n.state],
      pct: n.pct,
    }))
}

/** What a send-again opens the Update tab with: the same targets and mesh, these nodes. */
export interface SendAgain {
  readonly targets: Readonly<Record<string, string>>
  readonly mesh: string
  readonly ids: readonly string[]
}
