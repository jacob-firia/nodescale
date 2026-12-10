// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Live poll-schedule read for one node.
 *
 * A read of its own because the panel that shows it needs the schedule to the
 * second, far faster than the device view models are polled.
 *
 * A one-second cadence is affordable here only because of where this is called.
 * The panel that uses it lives inside a HoverCard dropdown, which mounts on
 * open and unmounts on close, so the request exists for one device while
 * someone is actually reading it and not at all otherwise. Calling this from a
 * page-level component would turn a scoped read into a permanent one.
 */
import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { fetchResource } from '../../../shared/lib/api-client'
import { zNodePollSchedule } from '../../../shared/api/generated/zod.gen'
import type { NodePollSchedule } from '../../../shared/api/generated/types.gen'
import { pollScheduleKeys } from './poll-schedule.keys'

/** Matches the tick rate of the countdown it feeds. */
const POLL_SCHEDULE_REFETCH_MS = 1000

export function usePollSchedule(
  nodeId: string | undefined,
  enabled = true
): UseQueryResult<NodePollSchedule> {
  return useQuery({
    queryKey: pollScheduleKeys.detail(nodeId ?? ''),
    queryFn: () =>
      fetchResource(
        // No `/api/v1` prefix: fetchResource prepends it.
        `/nodes/${encodeURIComponent(nodeId ?? '')}/poll-schedule`,
        zNodePollSchedule
      ),
    enabled: enabled && Boolean(nodeId),
    refetchInterval: POLL_SCHEDULE_REFETCH_MS,
    // The value's whole purpose is to be current; a cached one is a wrong one.
    staleTime: 0,
    gcTime: 0,
    // Keeps the countdown from blanking on a single dropped request — the
    // previous answer plus local ticking is a far better approximation than
    // an empty panel, and the next second's response corrects it anyway.
    placeholderData: prev => prev,
    retry: false,
  })
}
