// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Gateway answers for the firmware screens' tests, typed as the platform
 * parses them.
 */

import { Timestamp } from '@iot/ui/shared/lib/timestamp'

import type {
  DeviceRolloutResponse,
  FirmwareInfo,
  FirmwareTarget,
  MulticastCampaignView,
  MulticastCandidate,
  MulticastNode,
  MulticastUpdateNode,
  MulticastUpdateStep,
  MulticastUpdateView,
  ProcessorRolloutDetail,
  RolloutResponse,
  RolloutSummary,
} from '../../../shared/api/generated/types.gen'
import type { PlanNode } from '../model/update-plan'
import { NODE_SET } from '../../../shared/config'

export const NOW = new Timestamp('2026-10-10T12:00:00Z')

function imageTarget(
  overrides: Partial<FirmwareTarget> & Pick<FirmwareTarget, 'id' | 'label'>
): FirmwareTarget {
  return {
    description: '',
    kind: 'image',
    apply: 'fed',
    applyOrder: 0,
    multicast: true,
    properties: null,
    ...overrides,
  }
}

const APP_TARGET: FirmwareTarget = {
  id: 'app',
  label: 'App',
  description: 'The program the node runs on its core.',
  kind: 'bundle',
  apply: 'bundle',
  applyOrder: 2,
  multicast: true,
  properties: null,
}

/** The served list of a two-chip board: `main` runs the core, `coproc` it feeds. */
export function targets(): FirmwareTarget[] {
  return [
    imageTarget({ id: 'main', label: 'Main SoC', description: 'The main processor’s core.', apply: 'self', applyOrder: 1 }),
    imageTarget({ id: 'coproc', label: 'Coprocessor', description: 'The radio coprocessor.', applyOrder: 0 }),
    APP_TARGET,
  ]
}

/** The served list of a made-up one-chip board: `mainchip` runs the core. */
export function mainchipTargets(): FirmwareTarget[] {
  return [
    imageTarget({ id: 'mainchip', label: 'Main chip', description: 'The board’s only chip.', apply: 'self', applyOrder: 0 }),
    { ...APP_TARGET, applyOrder: 1 },
  ]
}

export function node(overrides: Partial<PlanNode> & Pick<PlanNode, 'id'>): PlanNode {
  return {
    name: overrides.id,
    online: true,
    mesh: '2p4ghz',
    firmwareVersions: { main: 0.9, coproc: 0.4 },
    appCur: null,
    featureSets: [NODE_SET],
    kind: 'env_sensor',
    ...overrides,
  }
}

export const ENV_NODE = node({
  id: 'wp2',
  name: 'Env 1',
  firmwareVersions: { main: 1, coproc: 0.4 },
  appCur: 'envsensor@0.2.0',
  featureSets: ['app', 'envsns', NODE_SET],
})
export const PUMP_NODE = node({ id: 'wp1', name: 'Row 7', firmwareVersions: { main: 7.5, coproc: 0.4 }, kind: 'pump' })

export function library(): FirmwareInfo[] {
  const at = NOW
  return [
    { processor: 'main', version: '0.9', filename: 'main-v0_9.gbl', sizeBytes: 496804, checksum: null, uploadedAt: at },
    { processor: 'main', version: '1.0', filename: 'main-v1_0.gbl', sizeBytes: 498612, checksum: null, uploadedAt: at },
    { processor: 'coproc', version: '0.5', filename: 'coproc-v0_5.gbl', sizeBytes: 310288, checksum: null, uploadedAt: at },
    { processor: 'app', version: 'envsensor@0.3.0', filename: 'envsensor-0.3.0.fpk', sizeBytes: 6100, checksum: null, uploadedAt: at },
  ]
}

export function candidate(
  overrides: Partial<MulticastCandidate> & Pick<MulticastCandidate, 'nodeId'>
): MulticastCandidate {
  return {
    name: overrides.nodeId,
    deviceType: 'envsensor',
    eligible: true,
    selectable: true,
    online: true,
    meshId: '2p4ghz',
    mainCur: 0.9,
    coprocCur: 0.4,
    versions: { main: 0.9, coproc: 0.4 },
    appCur: null,
    reason: null,
    ...overrides,
  }
}

export function summary(overrides: Partial<RolloutSummary> = {}): RolloutSummary {
  return {
    rolloutId: 'r1',
    status: 'active',
    totalDevices: 2,
    devicesCompleted: 1,
    devicesFailed: 0,
    devicesAwaitingRejoin: 0,
    currentStage: 0,
    totalStages: 1,
    overallProgress: 50,
    firmwareTargets: { main: '1.0' },
    createdAt: NOW,
    hadFailures: false,
    awaitingApproval: false,
    holdingSince: null,
    ...overrides,
  }
}

export function rollout(overrides: Partial<RolloutResponse> = {}): RolloutResponse {
  return {
    rolloutId: 'r1',
    status: 'active',
    firmwareTargets: { app: 'envsensor@0.3.0' },
    nodeIds: ['wp2', 'wp3'],
    stagePercentages: [100],
    currentStage: 0,
    stages: [],
    autoAdvanceStages: true,
    awaitingApproval: false,
    holdingSince: null,
    devicesCompleted: 1,
    devicesFailed: 1,
    devicesInProgress: 0,
    devicesAwaitingRejoin: 0,
    overallProgress: 100,
    failureRate: 50,
    hadFailures: true,
    errorSummary: {},
    createdAt: NOW,
    createdBy: 'admin',
    maxConcurrent: 10,
    maxRetries: 3,
    soakTimeMinutes: 0,
    minSuccessRate: null,
    triggerTimeoutSec: 30,
    stallTimeoutSec: 1800,
    armTimeoutSec: 600,
    ...overrides,
  }
}

export function step(
  overrides: Partial<ProcessorRolloutDetail> & Pick<ProcessorRolloutDetail, 'processor'>
): ProcessorRolloutDetail {
  return {
    status: 'in_progress',
    targetVersion: '1.0',
    currentVersion: null,
    fromVersion: null,
    progressPercent: 0,
    errorCode: null,
    errorMessage: null,
    retryCount: 0,
    targetAcked: false,
    isRebooting: false,
    nextRetryAt: null,
    mainPhase: null,
    commitSentAt: null,
    ...overrides,
  }
}

export function device(
  overrides: Partial<DeviceRolloutResponse> & Pick<DeviceRolloutResponse, 'nodeId'>
): DeviceRolloutResponse {
  return {
    name: overrides.nodeId,
    stageNumber: 0,
    overallStatus: 'in_progress',
    overallProgress: 0,
    currentProcessor: null,
    processors: [],
    ...overrides,
  }
}

export function campaign(
  overrides: Partial<MulticastCampaignView> = {}
): MulticastCampaignView {
  return {
    campaignId: 'c1',
    status: 'running',
    processor: 'main',
    version: '1.0',
    imageId: 'abc',
    imageSize: 498612,
    meshId: '2p4ghz',
    enrolled: 3,
    fleetFraction: 0.5,
    fragCount: 780,
    fragSize: 640,
    parity: true,
    passNumber: 1,
    nextPacket: 120,
    packetsPerPass: 800,
    packetsSent: 120,
    ratePps: 2,
    sentPps: 2,
    gaining: 2,
    stalled: 0,
    buckets: { applied: 0, staged: 1, high: 0, mid: 1, low: 1, silent: 0, pending: 0, error: 0 },
    guardrails: { baselinePollSuccess: 0.98, currentPollSuccess: 0.97, degraded: false, txDuration: null },
    curve: [],
    depthTiers: [],
    passes: [],
    oldestReportS: 4,
    pauseReason: null,
    pauseDetail: null,
    createdAt: NOW,
    createdBy: 'admin',
    stoppedAt: null,
    summary: 'Keep sending: 2 nodes are still gaining.',
    ...overrides,
  }
}

export function castNode(
  overrides: Partial<MulticastNode> & Pick<MulticastNode, 'nodeId'>
): MulticastNode {
  return {
    name: overrides.nodeId,
    online: true,
    bucket: 'mid',
    pct: 60,
    state: 2,
    stateLabel: 'Receiving',
    error: null,
    depth: 1,
    gainedLastPass: true,
    stalled: false,
    lastSeen: NOW,
    ...overrides,
  }
}

export function updateStep(
  overrides: Partial<MulticastUpdateStep> & Pick<MulticastUpdateStep, 'processor' | 'version'>
): MulticastUpdateStep {
  return {
    phase: 'pending',
    campaignId: null,
    nodes: 0,
    staged: 0,
    applying: 0,
    applied: 0,
    failed: 0,
    startedAt: null,
    applyStartedAt: null,
    endedAt: null,
    ...overrides,
  }
}

/** An update of `main` 1.2 and envsensor 0.3.0 to three nodes on Thread, sending its first step. */
export function multicastUpdate(
  overrides: Partial<MulticastUpdateView> = {}
): MulticastUpdateView {
  return {
    updateId: 'u1',
    status: 'running',
    pauseReason: null,
    pauseDetail: null,
    meshId: '2p4ghz',
    targets: { main: '1.2', app: 'envsensor@0.3.0' },
    createdBy: 'admin',
    createdAt: NOW,
    endedAt: null,
    nodes: 3,
    stepIndex: 0,
    steps: [
      updateStep({ processor: 'main', version: '1.2', phase: 'sending', campaignId: 'c1', nodes: 3 }),
      updateStep({ processor: 'app', version: 'envsensor@0.3.0' }),
    ],
    updated: 1,
    notUpdated: 1,
    inProgress: 1,
    summary: 'Sending step 1 of 2, main 1.2 to 3 node(s).',
    ...overrides,
  }
}

export function updateNode(
  overrides: Partial<MulticastUpdateNode> & Pick<MulticastUpdateNode, 'nodeId'>
): MulticastUpdateNode {
  return {
    name: overrides.nodeId,
    online: true,
    step: 'main',
    state: 'sending',
    stateLabel: 'Receiving · 60 %',
    pct: 60,
    reason: null,
    detail: null,
    ...overrides,
  }
}
