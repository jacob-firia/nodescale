// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Every site-list filter aims at a parameter the endpoint actually accepts.
 *
 * The Type filter's option values are role names (for example "pump" or
 * "env_sensor"). Aimed at a per-role boolean parameter instead of the
 * endpoint's `role` parameter, every selection would send a word where a
 * boolean is expected, and FastAPI would answer 422. Nothing in the frontend
 * would complain: `FilterDefinition.key` is typed `string`, so a filter aimed
 * at a parameter that does not exist compiles perfectly.
 *
 * These tests close that gap from both ends. The constants below are bound at
 * compile time to the *generated* OpenAPI query type, so removing or renaming
 * a parameter on the backend breaks `tsc`; the assertions bind the config to
 * those constants, so re-aiming a filter breaks the test.
 *
 * What this file does NOT assert is WHICH roles the Type filter offers. That
 * list is not a literal here — it is whatever the registered packs
 * contribute — so the claim belongs to a pack, beside the kinds that produce
 * it. The two assertions below are core's whole share: options come from the
 * registry rather than a hardcoded list, and a pack-less app offers none.
 */

import { describe, it, expect, afterEach } from 'vitest'
import type { GetNodesApiV1NodesGetData } from '@iot/web-platform/shared/api/generated/types.gen'
import type { FilterDefinition } from '@iot/ui/widgets/data-table'

import {
  installActiveDeviceRegistry,
  resetActiveDeviceRegistry,
  type ActiveDeviceRegistry,
  type DeviceKindDefinition,
} from '../../../device-registry'
import { buildAssetFilterConfig } from './asset-list-assets-filter-config'

/** The query parameters GET /api/v1/nodes declares, straight from OpenAPI. */
type ListQuery = NonNullable<GetNodesApiV1NodesGetData['query']>

const ENDPOINT_PARAMS = [
  'online',
  'isCommissioned',
  'nodeStatus',
  'search',
  'role',
] satisfies (keyof ListQuery)[]

/**
 * The Type filter's parameter. `role` and not `deviceType`: `deviceType` is a
 * closed enum of three names on the backend, so a pack contributing a fourth
 * kind could not be filtered without a route-signature edit. `role` is open.
 */
const TYPE_FILTER_KEY = 'role' satisfies keyof ListQuery

/** Two kinds a pack could plausibly contribute — the names are arbitrary here. */
function stubKinds(...kinds: string[]): ActiveDeviceRegistry {
  const defs = kinds.map(
    kind =>
      ({ kind, label: `${kind} label` }) as unknown as DeviceKindDefinition
  )
  return {
    resolveDefinition: () => defs[0]!,
    deviceKind: kind => defs.find(d => d.kind === kind),
    deviceKinds: () => defs,
    viewModelUnion: () => {
      throw new Error('not used by the filter config')
    },
  }
}

function findFilter(label: string): FilterDefinition {
  const filter = buildAssetFilterConfig().filters.find(f => f.label === label)
  if (!filter) throw new Error(`no "${label}" filter in the site-list config`)
  return filter
}

function optionValues(filter: FilterDefinition): unknown[] {
  if (!('options' in filter))
    throw new Error(`"${filter.label}" has no options`)
  return filter.options.map(o => o.value)
}

afterEach(() => {
  resetActiveDeviceRegistry()
})

describe('site list filter config', () => {
  it('aims every filter at a real query parameter', () => {
    for (const filter of buildAssetFilterConfig().filters) {
      expect(ENDPOINT_PARAMS as readonly string[]).toContain(filter.key)
    }
  })

  it('aims the Type filter at the role parameter, not a capability boolean', () => {
    expect(findFilter('Type').key).toBe(TYPE_FILTER_KEY)
  })

  it('offers only "All Types" when no pack has registered a kind', () => {
    // The honest answer for the demo app: it has none of them.
    expect(optionValues(findFilter('Type'))).toEqual([undefined])
  })

  it('builds the Type options from the registry, not a hardcoded list', () => {
    installActiveDeviceRegistry(stubKinds('widget', 'gadget'))
    // `undefined` is the "All Types" option — absent from the query entirely.
    expect(optionValues(findFilter('Type'))).toEqual([
      undefined,
      'widget',
      'gadget',
    ])
  })

  it('groups the Type filter under the key it now uses', () => {
    // A group naming a key no filter has renders an empty mobile accordion.
    const config = buildAssetFilterConfig()
    const keys = new Set(config.filters.map(f => f.key))
    for (const group of config.groups ?? []) {
      for (const key of group.filterKeys) {
        expect(keys).toContain(key)
      }
    }
  })
})
