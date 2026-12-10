// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Data hooks for the device's Properties tab, through the platform's client.
 *
 *   - GET   /v1/nodes/{id}/advanced/schema   every feature set's property
 *     definitions; static metadata, cached for 5 minutes
 *   - GET   /v1/nodes/{id}/advanced/values   reported and target values;
 *     polled every 5 s
 *   - POST  /v1/nodes/{id}/advanced/refresh  poll the node now; answers
 *     the fresh values, written straight into the values cache
 *   - PATCH /v1/nodes/{id}/advanced/properties/{fs}/{prop}  `{value}`
 *   - POST  /v1/nodes/{id}/force-read        read volatile properties on
 *     the next poll
 */
import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { combineQueryStatus } from '@iot/ui/shared/lib/match-query-status'

import { fetchResource, mutateResource } from '../../../shared/lib'
import {
  zAdvancedSchemaResponse,
  zAdvancedValuesResponse,
  zForceReadResponse,
  zSetPropertyResponse,
} from '../../../shared/api/generated/zod.gen'
import type {
  AdvancedSchemaResponse,
  AdvancedValuesResponse,
} from '../../../shared/api/generated/types.gen'
import { hasSchemaDrift } from './properties.rules'

/** Schema cache time: definitions change only with the firmware. */
const SCHEMA_STALE_MS = 5 * 60 * 1000

/** Values poll: the values are what the tab exists to show. */
const VALUES_POLL_MS = 5_000

export const propertiesKeys = {
  all: ['advanced-properties'] as const,
  schema: (id: string) => [...propertiesKeys.all, 'schema', id] as const,
  values: (id: string) => [...propertiesKeys.all, 'values', id] as const,
}

function nodePath(id: string): string {
  return `/nodes/${encodeURIComponent(id)}`
}

/** The schema and the values, folded into one query-like result. */
export function useAdvancedProperties(id: string) {
  const queryClient = useQueryClient()
  const enabled = id !== ''

  const schemaQuery = useQuery({
    queryKey: propertiesKeys.schema(id),
    // The zod output marks the schema's open-typed fields optional where the
    // generated type says `unknown`; the two describe the same wire shape.
    queryFn: async (): Promise<AdvancedSchemaResponse> =>
      (await fetchResource(
        `${nodePath(id)}/advanced/schema`,
        zAdvancedSchemaResponse
      )) as AdvancedSchemaResponse,
    enabled,
    staleTime: SCHEMA_STALE_MS,
    refetchOnWindowFocus: false,
  })

  const valuesQuery = useQuery({
    queryKey: propertiesKeys.values(id),
    queryFn: async (): Promise<AdvancedValuesResponse> =>
      (await fetchResource(
        `${nodePath(id)}/advanced/values`,
        zAdvancedValuesResponse
      )) as AdvancedValuesResponse,
    enabled,
    refetchInterval: VALUES_POLL_MS,
    staleTime: VALUES_POLL_MS - 1000,
  })

  // Feature-set drift: a profile switch on the node adds feature sets the
  // cached schema does not know. The values poll sees them first; refetching
  // the schema then renders them. The effect re-runs when the values' set
  // membership changes, not on every 5 s values update.
  const valueSets = Object.keys(valuesQuery.data?.values ?? {})
  const valueSetsJoined = valueSets.join('|')
  const drift =
    schemaQuery.data !== undefined &&
    valuesQuery.data !== undefined &&
    hasSchemaDrift(Object.keys(schemaQuery.data.featureSets), valueSets)
  useEffect(() => {
    if (!drift) return
    void queryClient.invalidateQueries({ queryKey: propertiesKeys.schema(id) })
  }, [id, drift, valueSetsJoined, queryClient])

  return combineQueryStatus(schemaQuery, valuesQuery)
}

/** Poll the node now and show its answer without waiting for the next poll. */
export function useRefreshProperties(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (): Promise<AdvancedValuesResponse> =>
      (await mutateResource(
        `${nodePath(id)}/advanced/refresh`,
        'POST',
        zAdvancedValuesResponse
      )) as AdvancedValuesResponse,
    onSuccess: data => {
      queryClient.setQueryData(propertiesKeys.values(id), data)
    },
  })
}

/** Set one property. The answer's `status` says whether the gateway took it. */
export function useSetProperty(
  id: string,
  featureSet: string,
  property: string
) {
  return useMutation({
    mutationFn: (value: number | boolean | string) =>
      mutateResource(
        `${nodePath(id)}/advanced/properties/${encodeURIComponent(featureSet)}/${encodeURIComponent(property)}`,
        'PATCH',
        zSetPropertyResponse,
        { value }
      ),
  })
}

/**
 * Ask for a volatile property on the next poll. The firmware does not report
 * one by itself; the value lands on the next poll and the values poll picks it
 * up.
 */
export function useForceRead(id: string, featureSet: string, property: string) {
  return useMutation({
    mutationFn: () =>
      mutateResource(
        `${nodePath(id)}/force-read`,
        'POST',
        zForceReadResponse,
        { targets: { [featureSet]: [property] } }
      ),
  })
}
