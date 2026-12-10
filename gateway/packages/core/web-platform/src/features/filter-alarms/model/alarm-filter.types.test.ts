// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Every alarm filter aims at a parameter the endpoint actually accepts.
 *
 * `FilterDefinition.key` is typed `string`, so a filter aimed at a parameter
 * that does not exist compiles perfectly and fails only at runtime with a 422.
 * The constants below are bound at compile time
 * to the *generated* OpenAPI query type, so removing or renaming a parameter
 * on the backend breaks `tsc`; the assertions bind the config to those
 * constants, so re-aiming a filter breaks the test.
 */

import { describe, it, expect } from 'vitest'

import type { GetAlarmsApiV1AlarmsGetData } from '@iot/web-platform/shared/api/generated/types.gen'
import type { FilterDefinition } from '@iot/ui/widgets/data-table'

import { alarmFilterConfig, getAlarmFilterConfig } from './alarm-filter.types'

/** The query parameters GET /api/v1/alarms declares, straight from OpenAPI. */
type AlarmQuery = NonNullable<GetAlarmsApiV1AlarmsGetData['query']>

const ENDPOINT_PARAMS = [
  'search',
  'status',
  'type',
  'nodeId',
  'role',
] satisfies (keyof AlarmQuery)[]

const SEARCH_KEY = 'search' satisfies keyof AlarmQuery

function findFilter(
  config: { filters: readonly FilterDefinition[] },
  label: string
): FilterDefinition {
  const filter = config.filters.find(f => f.label === label)
  if (!filter) throw new Error(`no "${label}" filter in the alarm config`)
  return filter
}

describe('alarm filter config', () => {
  it('aims every filter at a real query parameter', () => {
    for (const filter of alarmFilterConfig.filters) {
      expect(ENDPOINT_PARAMS as readonly string[]).toContain(filter.key)
    }
  })

  it('sends the search box to the endpoint parameter that reads it', () => {
    // The server matches this against message, node name, node ID, and
    // MAC. A search that never reaches the query string silently filters
    // nothing, and the operator sees an unfiltered list with no error.
    expect(findFilter(alarmFilterConfig, 'Search').key).toBe(SEARCH_KEY)
  })

  it('groups only keys that a filter actually has', () => {
    // A group naming a key no filter has renders an empty mobile accordion.
    const keys = new Set(alarmFilterConfig.filters.map(f => f.key))
    for (const group of alarmFilterConfig.groups ?? []) {
      for (const key of group.filterKeys) {
        expect(keys).toContain(key)
      }
    }
  })

  it.each(['env_sensor', 'pump', 'unknown'] as const)(
    'keeps the search filter on the %s variant',
    deviceType => {
      const config = getAlarmFilterConfig(deviceType)
      expect(findFilter(config, 'Search').key).toBe(SEARCH_KEY)
      for (const filter of config.filters) {
        expect(ENDPOINT_PARAMS as readonly string[]).toContain(filter.key)
      }
    }
  )
})
