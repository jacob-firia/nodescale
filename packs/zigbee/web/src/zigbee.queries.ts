// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The page's reads and writes, over React Query. Reads poll while the page is
 * open; a write refreshes every Zigbee read when it lands.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type Query,
} from '@tanstack/react-query'

import { ZigbeeApiError, type ZigbeeApi } from './api'

export const ZIGBEE_KEY = ['zigbee'] as const

/** How often the page re-reads: often while it answers, slower while Zigbee is unavailable. */
const POLL_MS = 5_000
const POLL_UNAVAILABLE_MS = 15_000

function interval<T>(query: Query<T, Error, T, readonly unknown[]>): number {
  return query.state.error ? POLL_UNAVAILABLE_MS : POLL_MS
}

/** An answer is the answer: a 4xx or 503 is not retried. */
function retry(failures: number, error: Error): boolean {
  return (
    !(error instanceof ZigbeeApiError && error.status < 504) && failures < 1
  )
}

export function useZigbeeDevices(api: ZigbeeApi) {
  return useQuery({
    queryKey: [...ZIGBEE_KEY, 'devices'],
    queryFn: () => api.devices(),
    refetchInterval: interval,
    retry,
  })
}

export function useZigbeeNetwork(api: ZigbeeApi) {
  return useQuery({
    queryKey: [...ZIGBEE_KEY, 'network'],
    queryFn: () => api.network(),
    refetchInterval: interval,
    retry,
  })
}

export function useZigbeeDevice(api: ZigbeeApi, ieee: string | null) {
  return useQuery({
    queryKey: [...ZIGBEE_KEY, 'device', ieee],
    queryFn: () => api.device(ieee ?? ''),
    enabled: ieee !== null,
    refetchInterval: interval,
    retry,
  })
}

/** A write, refreshing every Zigbee read when it lands. */
export function useZigbeeWrite<A, R>(write: (args: A) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: write,
    onSettled: () => client.invalidateQueries({ queryKey: ZIGBEE_KEY }),
  })
}
