// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The environmental sensor's recent samples and hourly averages for its
 * device page: GET /devices/{id}/environment-trends, polled with the device
 * page's own device.
 */
import { useQuery } from '@tanstack/react-query'

import { devicePollOptions } from '@iot/web-platform/console'
import { fetchResource } from '@iot/web-platform/shared/lib'
import { zEnvironmentTrendsResponse } from '@iot/web-platform/shared/api/generated/zod.gen'

/** Hours of hourly averages the trend chart asks for (the endpoint's maximum). */
export const TREND_HOURS = 24

export function useEnvironmentTrends(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ['device', id, 'environment-trends', TREND_HOURS],
    queryFn: () =>
      fetchResource(
        `/devices/${encodeURIComponent(id)}/environment-trends?hours=${TREND_HOURS}`,
        zEnvironmentTrendsResponse
      ),
    enabled: enabled && id !== '',
    ...devicePollOptions,
  })
}
