// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the firmware screens read, through the app's `FirmwareApi`.
 *
 * Live screens poll: a rollout or a multicast update changes every few seconds
 * while it runs, and the gateway pushes nothing for them.
 */

import { useQueries, useQuery } from '@tanstack/react-query'
import { z } from 'zod'

import type {
  DeviceRolloutResponse,
  FirmwareInfo,
  FirmwareSettingsResponse,
  MulticastCampaignView,
  MulticastNode,
  MulticastUpdateNode,
  MulticastUpdateView,
  RolloutResponse,
  RolloutSummary,
  UpdateCandidatesResponse,
} from '../../../shared/api/generated/types.gen'
import {
  zAvailableFirmwareResponse,
  zDeviceRolloutResponse,
  zFirmwareSettingsResponse,
  zMulticastNode,
  zMulticastStatusResponse,
  zMulticastUpdateNode,
  zMulticastUpdateStatusResponse,
  zRolloutListResponse,
  zRolloutResponse,
  zUpdateCandidatesResponse,
} from '../../../shared/api/generated/zod.gen'
import { firmwareTargetsQuery } from '../../../entities/firmware'
import type { PlanNode } from '../model/update-plan'
import { useFirmwareApi } from './firmware-api'

export const firmwareUpdatesKeys = {
  all: ['firmware-updates'] as const,
  library: () => [...firmwareUpdatesKeys.all, 'library'] as const,
  settings: () => [...firmwareUpdatesKeys.all, 'settings'] as const,
  nodes: () => [...firmwareUpdatesKeys.all, 'nodes'] as const,
  rollouts: () => [...firmwareUpdatesKeys.all, 'rollouts'] as const,
  rollout: (id: string) => [...firmwareUpdatesKeys.rollouts(), id] as const,
  rolloutDevices: (id: string) =>
    [...firmwareUpdatesKeys.rollouts(), id, 'devices'] as const,
  broadcast: () => [...firmwareUpdatesKeys.all, 'broadcast'] as const,
  broadcastNodes: () =>
    [...firmwareUpdatesKeys.broadcast(), 'nodes'] as const,
  update: () => [...firmwareUpdatesKeys.broadcast(), 'update'] as const,
  updateNodes: () => [...firmwareUpdatesKeys.update(), 'nodes'] as const,
  candidates: (query: string, mesh: string) =>
    [...firmwareUpdatesKeys.broadcast(), 'candidates', query, mesh] as const,
}

const LIVE_MS = 5_000
const LIST_MS = 10_000

/**
 * The kinds a rollout targets, as the gateway serves them: each image target
 * the product's packs list, then the application bundles. The screens name,
 * list and order every kind by it. Shares the platform hook's key.
 */
export function useServedTargets() {
  const api = useFirmwareApi()
  return useQuery(firmwareTargetsQuery(api.get))
}

/** The library: every image and bundle the gateway holds. */
export function useFirmwareLibrary() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.library(),
    queryFn: async (): Promise<FirmwareInfo[]> =>
      zAvailableFirmwareResponse.parse(await api.get('/firmware/available'))
        .firmware,
  })
}

/**
 * The gateway's firmware settings, every update's pace and retries (TFTP) and
 * each mesh's rate and fragment (multicast), with each one's default.
 */
export function useFirmwareSettings() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.settings(),
    queryFn: async (): Promise<FirmwareSettingsResponse> =>
      zFirmwareSettingsResponse.parse(await api.get('/firmware/settings')),
  })
}

/**
 * The node list's fields a plan reads, and only those: the list carries
 * fifty more that this page has no use for and should not break on. A gateway
 * older than the list's feature sets reads as nodes not read yet.
 */
const zPlanNodes = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      online: z.boolean(),
      mesh: z.string().nullable().default(null),
      firmwareVersions: z.record(z.string(), z.number().nullable()).default({}),
      appCur: z.string().nullable().default(null),
      featureSets: z.array(z.string()).default([]),
      kind: z.string().nullable().default(null),
    })
  ),
})

/** Every node, with its versions, feature sets and mesh. */
export function useFirmwareNodes() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.nodes(),
    queryFn: async (): Promise<PlanNode[]> =>
      zPlanNodes.parse(await api.get('/nodes?pageSize=9999')).items,
    refetchInterval: LIST_MS,
  })
}

/** Every rollout the gateway keeps, newest first. */
export function useRollouts() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.rollouts(),
    queryFn: async (): Promise<RolloutSummary[]> =>
      zRolloutListResponse.parse(await api.get('/firmware/rollouts')).items,
    refetchInterval: LIST_MS,
  })
}

export function useRollout(rolloutId: string) {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.rollout(rolloutId),
    queryFn: async (): Promise<RolloutResponse> =>
      zRolloutResponse.parse(
        await api.get(`/firmware/rollouts/${encodeURIComponent(rolloutId)}`)
      ),
    refetchInterval: LIVE_MS,
  })
}

export function useRolloutDevices(rolloutId: string) {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.rolloutDevices(rolloutId),
    queryFn: async (): Promise<DeviceRolloutResponse[]> =>
      z
        .array(zDeviceRolloutResponse)
        .parse(
          await api.get(
            `/firmware/rollouts/${encodeURIComponent(rolloutId)}/devices`
          )
        ),
    refetchInterval: LIVE_MS,
  })
}

/** The latest multicast campaign, running or stopped; null when none. An update's step is one. */
export function useBroadcast() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.broadcast(),
    queryFn: async (): Promise<MulticastCampaignView | null> =>
      zMulticastStatusResponse.parse(await api.get('/firmware/multicast'))
        .campaign,
    refetchInterval: LIVE_MS,
  })
}

/** Each enrolled node's progress in the latest campaign. */
export function useBroadcastNodes({ enabled }: { readonly enabled: boolean }) {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.broadcastNodes(),
    queryFn: async (): Promise<MulticastNode[]> =>
      z.array(zMulticastNode).parse(await api.get('/firmware/multicast/devices')),
    enabled,
    refetchInterval: LIVE_MS,
  })
}

/** The latest multicast update, running or finished; null when none has run. */
export function useMulticastUpdate() {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.update(),
    queryFn: async (): Promise<MulticastUpdateView | null> =>
      zMulticastUpdateStatusResponse.parse(
        await api.get('/firmware/multicast/update')
      ).update,
    refetchInterval: LIVE_MS,
  })
}

/** Where each of the latest update's nodes stands, or why it was not updated. */
export function useMulticastUpdateNodes({
  enabled,
}: {
  readonly enabled: boolean
}) {
  const api = useFirmwareApi()
  return useQuery({
    queryKey: firmwareUpdatesKeys.updateNodes(),
    queryFn: async (): Promise<MulticastUpdateNode[]> =>
      z
        .array(zMulticastUpdateNode)
        .parse(await api.get('/firmware/multicast/update/devices')),
    enabled,
    refetchInterval: LIVE_MS,
  })
}

/**
 * `mainchip=1.0&app=envsensor%400.3.0`: the targets as the candidates query
 * takes them, each kind a parameter named by its served id.
 */
function targetsQuery(targets: Readonly<Record<string, string>>): string {
  return Object.entries(targets)
    .map(([kind, version]) => `${kind}=${encodeURIComponent(version)}`)
    .join('&')
}

function candidatesPath(query: string, mesh: string | null): string {
  return (
    `/firmware/multicast/update/candidates?${query}` +
    (mesh === null ? '' : `&mesh=${encodeURIComponent(mesh)}`)
  )
}

export interface CandidatesByMesh {
  /** Every mesh the gateway runs, with its rates; empty until known. */
  readonly meshes: UpdateCandidatesResponse['meshes']
  /** The mesh the gateway picks when asked for none. */
  readonly gatewayDefault: string | null
  /** Each mesh's candidates, as they arrive. */
  readonly byMesh: ReadonlyMap<string, UpdateCandidatesResponse>
  readonly isPending: boolean
  readonly error: unknown
}

/**
 * Which nodes a multicast update of these targets could take, on every mesh
 * the gateway runs: the default mesh first, which names the others, then each
 * of them. The page opens on the mesh where the eligible nodes are, which
 * need not be the gateway's default.
 */
export function useBroadcastCandidatesByMesh({
  targets,
  enabled,
}: {
  readonly targets: Readonly<Record<string, string>>
  readonly enabled: boolean
}): CandidatesByMesh {
  const api = useFirmwareApi()
  const query = targetsQuery(targets)
  const parse = async (mesh: string | null): Promise<UpdateCandidatesResponse> =>
    zUpdateCandidatesResponse.parse(await api.get(candidatesPath(query, mesh)))
  const first = useQuery({
    queryKey: firmwareUpdatesKeys.candidates(query, ''),
    queryFn: () => parse(null),
    enabled: enabled && query !== '',
  })
  const others = (first.data?.meshes ?? [])
    .map(m => m.id)
    .filter(id => id !== first.data?.meshId)
  const rest = useQueries({
    queries: others.map(mesh => ({
      queryKey: firmwareUpdatesKeys.candidates(query, mesh),
      queryFn: () => parse(mesh),
      enabled: enabled && query !== '',
    })),
  })
  const byMesh = new Map<string, UpdateCandidatesResponse>()
  if (first.data) byMesh.set(first.data.meshId, first.data)
  for (const q of rest) if (q.data) byMesh.set(q.data.meshId, q.data)
  return {
    meshes: first.data?.meshes ?? [],
    gatewayDefault: first.data?.meshId ?? null,
    byMesh,
    isPending: first.isPending || rest.some(q => q.isPending),
    error: first.error ?? rest.find(q => q.error)?.error ?? null,
  }
}
