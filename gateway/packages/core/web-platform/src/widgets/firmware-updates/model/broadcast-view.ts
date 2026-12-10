// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A broadcast (a multicast campaign), as the screens show it. Pure.
 *
 * A campaign is one step of a multicast update (`update-view.ts`): the step's
 * image going out to its nodes, each of which stages it before the update
 * installs it on the ones that did.
 */

import {
  formatTargetLabel,
  type ServedTargets,
  isAppProcessor,
  type FirmwareStatusColor,
} from '../../../entities/firmware'
import type {
  MulticastBucketCounts,
  MulticastCampaignView,
} from '../../../shared/api/generated/types.gen'
import { meshLabel, type MeshProtocol } from '../../../shared/lib/mesh-protocol'
import type { StatusView } from './rollout-view'

type Campaign = MulticastCampaignView

export function isLiveBroadcast(c: Pick<Campaign, 'status'>): boolean {
  return c.status === 'running' || c.status === 'paused'
}

const PAUSE_WORDS: Readonly<Record<string, string>> = {
  operator: 'Paused.',
  idle_guard:
    'Paused by itself: a whole pass went by without any node gaining.',
  gateway_restart:
    'Paused by a gateway restart. It resumes from where it was.',
  enrollment_failed: 'Paused: the nodes could not be enrolled.',
  sender_failed: 'Paused: sending failed.',
}

export function broadcastStatus(c: Pick<Campaign, 'status'>): StatusView {
  switch (c.status) {
    case 'running':
      return { label: 'Broadcasting', color: 'cyan' }
    case 'paused':
      return { label: 'Paused', color: 'yellow' }
    case 'stopped':
      return { label: 'Stopped', color: 'gray' }
    default:
      return { label: c.status, color: 'gray' }
  }
}

function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** A 0..1 share as "84%"; "?" when unknown. */
function percent(share: number | null): string {
  return share === null ? '?' : `${Math.round(share * 100)}%`
}

/**
 * The mesh's name, from its radio id: each technology has one radio
 * (gateway-server's `RADIO_OF_TECHNOLOGY`, Wi-SUN on subghz, Thread on 2p4ghz).
 */
export function broadcastMeshLabel(meshId: string): string {
  const protocol: MeshProtocol | null =
    meshId === '2p4ghz' ? 'thread' : meshId === 'subghz' ? 'wisun' : null
  return meshLabel(meshId, protocol)
}

export interface BroadcastSummary {
  /** "Main chip v1.0 to 3 nodes on Thread", the chip by its served label. */
  readonly title: string
  readonly status: StatusView
  readonly live: boolean
  /** What is sent, in a word: "image", or "application" for a bundle. */
  readonly noun: 'image' | 'application'
  /** Share of the image the enrolled nodes hold, 0–100. */
  readonly heldPercent: number
  readonly staged: number
  readonly applied: number
  readonly enrolled: number
  /** "Whole image on 3 of 4 nodes". */
  readonly stagedLabel: string
  /** "Pass 2 · packet 120 of 460 · 0.5 packets/s". */
  readonly sendingLabel: string | null
  /** Why it paused, in words; null when it did not. */
  readonly pauseWords: string | null
  /** The meshes' polls suffer while it sends; null when they do not. */
  readonly guardrailWarning: string | null
  /** The gateway's own one-line read of the campaign. */
  readonly gatewaySummary: string
}

export function toBroadcastSummary(
  c: Campaign,
  served: ServedTargets
): BroadcastSummary {
  const staged = c.buckets.staged
  const applied = c.buckets.applied
  const ready = staged + applied
  const g = c.guardrails
  const noun = isAppProcessor(c.processor) ? 'application' : 'image'
  return {
    title: `${formatTargetLabel(c.processor, c.version, served)} to ${plural(c.enrolled, 'node')} on ${broadcastMeshLabel(c.meshId)}`,
    status: broadcastStatus(c),
    live: isLiveBroadcast(c),
    noun,
    heldPercent: Math.max(0, Math.min(100, Math.round(c.fleetFraction * 100))),
    staged,
    applied,
    enrolled: c.enrolled,
    stagedLabel: `Whole ${noun} on ${ready} of ${plural(c.enrolled, 'node')}`,
    sendingLabel:
      c.status === 'running'
        ? `Pass ${c.passNumber} · packet ${c.nextPacket} of ${c.packetsPerPass} · ${c.ratePps} packets/s`
        : null,
    pauseWords:
      c.status === 'paused' && c.pauseReason
        ? [PAUSE_WORDS[c.pauseReason] ?? 'Paused.', c.pauseDetail]
            .filter(Boolean)
            .join(' ')
        : null,
    guardrailWarning:
      isLiveBroadcast(c) && g.degraded
        ? `Polls are suffering: ${percent(g.currentPollSuccess)} answer now, against ${percent(g.baselinePollSuccess)} before the broadcast. Lower the rate or pause it.`
        : null,
    gatewaySummary: c.summary,
  }
}

/** The bar's segments, in order, the empty ones left out. */
export interface BucketSegment {
  readonly key: keyof MulticastBucketCounts
  readonly label: string
  readonly color: FirmwareStatusColor
  readonly count: number
}

const BUCKETS: ReadonlyArray<{
  readonly key: keyof MulticastBucketCounts
  readonly label: string
  readonly color: FirmwareStatusColor
}> = [
  { key: 'applied', label: 'Running it', color: 'green' },
  { key: 'staged', label: 'Staged', color: 'indigo' },
  { key: 'high', label: '90–99 % held', color: 'cyan' },
  { key: 'mid', label: '50–89 % held', color: 'cyan' },
  { key: 'low', label: '1–49 % held', color: 'blue' },
  { key: 'silent', label: 'Enrolled, nothing yet', color: 'gray' },
  { key: 'pending', label: 'Enrolling', color: 'gray' },
  { key: 'error', label: 'Error', color: 'red' },
]

export function toBucketSegments(
  buckets: MulticastBucketCounts
): BucketSegment[] {
  return BUCKETS.filter(b => buckets[b.key] > 0).map(b => ({
    ...b,
    count: buckets[b.key],
  }))
}

export function bucketLabel(bucket: string): string {
  return BUCKETS.find(b => b.key === bucket)?.label ?? bucket
}

export function bucketColor(bucket: string): FirmwareStatusColor {
  return BUCKETS.find(b => b.key === bucket)?.color ?? 'gray'
}
