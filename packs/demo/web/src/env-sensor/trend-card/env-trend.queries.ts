// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Data hooks for the environmental-trend tile.
 *
 *   - GET /devices/view-models              — the roster, to pick the first
 *     environmental sensor; its view model carries the live reading and the
 *     alarm thresholds
 *   - GET /devices/{id}/environment-trends  — that sensor's recent samples
 */

import { useQuery } from '@tanstack/react-query'
import { fetchResource } from '@iot/web-platform/shared/lib'
import {
  zEnvironmentTrendsResponse,
  zPaginatedListAnnotatedUnionEnvSensorNodeViewModelGenericNodeViewModelFieldInfoAnnotationNoneTypeRequiredTrueDiscriminatorKind as zPaginatedListDeviceViewModel,
} from '@iot/web-platform/shared/api/generated/zod.gen'

const POLL_MS = 15_000

export function useDemoDevices() {
  return useQuery({
    queryKey: ['demo', 'devices', 'view-models'],
    queryFn: () =>
      fetchResource(
        '/devices/view-models?pageSize=50',
        zPaginatedListDeviceViewModel
      ),
    refetchInterval: POLL_MS,
    staleTime: POLL_MS - 1000,
  })
}

export function useDeviceEnvironmentTrends(deviceId: string) {
  return useQuery({
    queryKey: ['demo', 'device', deviceId, 'environment-trends', 'samples'],
    queryFn: () =>
      fetchResource(
        `/devices/${encodeURIComponent(deviceId)}/environment-trends`,
        zEnvironmentTrendsResponse
      ),
    refetchInterval: POLL_MS,
    staleTime: POLL_MS - 1000,
  })
}
