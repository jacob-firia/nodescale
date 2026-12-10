// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * System-health view model — the console dashboard's poller/mesh health card.
 * Source: `GET /gateway/status` (generic core surface). Surfaces each mesh's
 * link status in one word (Up / Down / Off, `meshLinkStatus`: whether its
 * border router runs) plus two bar metrics (poll success, node connectivity)
 * that say how well its nodes answer, and a couple of context rows, a mesh at
 * a time. Pure and unit-testable.
 */

import type {
  CoreGatewayStatus,
  MeshStatus,
} from '../../../shared/api/generated/types.gen'
import {
  MESH_LINK_LABEL,
  meshLabel,
  meshLinkStatus,
  type MeshLinkStatus,
} from '../../../shared/lib/mesh-protocol'
import type { Tone } from '../../ui/tones'

/** The gateway status fields this card reads. */
type GatewayStatusInput = Pick<CoreGatewayStatus, 'meshes'>

type MeshStatusInput = Pick<
  MeshStatus,
  | 'radio'
  | 'protocol'
  | 'state'
  | 'pollSuccessRatePct'
  | 'registeredNodeCount'
  | 'onlineNodeCount'
  | 'cyclePeriod'
  | 'expectedDownCount'
>

export interface HealthMetricVm {
  readonly label: string
  /** 0–100, or null for no-data. */
  readonly value: number | null
  readonly tone: Tone
}

export interface SystemHealthRow {
  readonly label: string
  readonly value: string
}

/** One radio's mesh, by itself: a gateway runs a mesh per radio. */
export interface MeshHealthVm {
  readonly key: string
  /** The mesh's name; null when it is the gateway's only mesh. */
  readonly title: string | null
  readonly overallLabel: string
  readonly overallTone: Tone
  readonly metrics: readonly HealthMetricVm[]
  readonly rows: readonly SystemHealthRow[]
}

export interface SystemHealthViewModel {
  /** Each running mesh; a radio that is off has no poller to report on. */
  readonly meshes: readonly MeshHealthVm[]
  readonly hasData: boolean
}

const LINK_TONE: Readonly<Record<MeshLinkStatus, Tone>> = {
  up: 'normal',
  down: 'critical',
  off: 'neutral',
}

/** Classify a 0–100 health percentage into a tone. */
function pctTone(value: number | null): Tone {
  if (value == null || !Number.isFinite(value)) return 'neutral'
  if (value >= 90) return 'normal'
  if (value >= 60) return 'warning'
  return 'critical'
}

function clampPct(value: number | null): number | null {
  if (value == null || !Number.isFinite(value)) return null
  return Math.max(0, Math.min(100, Math.round(value)))
}

function toMeshHealthVm(mesh: MeshStatusInput, named: boolean): MeshHealthVm {
  const link = meshLinkStatus(mesh.state)
  const pollSuccess = clampPct(mesh.pollSuccessRatePct ?? null)
  const registered = mesh.registeredNodeCount
  const online = mesh.onlineNodeCount
  const nodesOnlinePct =
    registered > 0 ? Math.round((online / registered) * 100) : null

  const rows: SystemHealthRow[] = []
  // The cycle as measured (the pause between cycles plus the sweep, over the
  // last three), not the configured pause.
  rows.push({
    label: 'Poll cycle',
    value:
      mesh.cyclePeriod == null
        ? 'Measuring'
        : `${Math.round(mesh.cyclePeriod)}s`,
  })
  rows.push({ label: 'Nodes', value: `${online} of ${registered}` })
  if (mesh.expectedDownCount > 0) {
    const n = mesh.expectedDownCount
    rows.push({
      label: 'Expected down',
      value: `${n} device${n === 1 ? '' : 's'}`,
    })
  }

  return {
    key: mesh.radio,
    title: named ? meshLabel(mesh.radio, mesh.protocol) : null,
    overallLabel: MESH_LINK_LABEL[link],
    overallTone: LINK_TONE[link],
    metrics: [
      { label: 'Poll success', value: pollSuccess, tone: pctTone(pollSuccess) },
      {
        label: 'Nodes online',
        value: nodesOnlinePct,
        tone: pctTone(nodesOnlinePct),
      },
    ],
    rows,
  }
}

export function toSystemHealthViewModel(
  status: GatewayStatusInput | undefined
): SystemHealthViewModel {
  const running = (status?.meshes ?? []).filter(mesh => mesh.protocol != null)
  return {
    meshes: running.map(mesh => toMeshHealthVm(mesh, running.length > 1)),
    hasData: status !== undefined,
  }
}
