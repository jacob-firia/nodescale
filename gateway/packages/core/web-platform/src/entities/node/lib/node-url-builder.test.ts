// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Filters reach the endpoint as the parameters it declares.
 *
 * This builder serves the paginated callers that do not go through
 * `useDataTable` (which passes filters straight through by key). A filter this
 * builder silently drops is a filter an operator sets and nothing happens.
 */

import { describe, it, expect } from 'vitest'
import { buildNodeEndpoint } from './node-url-builder'

function paramsOf(url: string): URLSearchParams {
  return new URLSearchParams(url.slice(url.indexOf('?') + 1))
}

describe('buildNodeEndpoint', () => {
  it('returns the bare path when there is nothing to ask for', () => {
    expect(buildNodeEndpoint('/nodes')).toBe('/nodes')
  })

  it('carries the device role as deviceType', () => {
    const params = paramsOf(
      buildNodeEndpoint('/nodes', { deviceType: 'env_sensor' })
    )

    expect(params.get('deviceType')).toBe('env_sensor')
    // Not smuggled in as a boolean capability flag — that is what 422'd.
    expect([...params.keys()].filter(key => key.startsWith('is'))).toEqual([])
  })

  it('carries every filter it is given', () => {
    const params = paramsOf(
      buildNodeEndpoint('/nodes', {
        online: true,
        search: 'R1',
        deviceType: 'flow_meter',
        isCommissioned: false,
      })
    )

    expect(params.get('online')).toBe('true')
    expect(params.get('search')).toBe('R1')
    expect(params.get('deviceType')).toBe('flow_meter')
    expect(params.get('isCommissioned')).toBe('false')
  })

  it('repeats nodeStatus rather than joining a multi-select', () => {
    const params = paramsOf(
      buildNodeEndpoint('/nodes', {
        nodeStatus: ['alarm', 'rtn'],
      })
    )

    expect(params.getAll('nodeStatus')).toEqual(['alarm', 'rtn'])
  })

  it('merges sort and pagination alongside the filters', () => {
    const params = paramsOf(
      buildNodeEndpoint(
        '/nodes',
        { deviceType: 'pump' },
        { sortBy: 'name', sortOrder: 'desc' },
        { page: 2, pageSize: 50 }
      )
    )

    expect(params.get('deviceType')).toBe('pump')
    expect(params.get('sort')).toBe('name')
    expect(params.get('order')).toBe('desc')
    expect(params.get('page')).toBe('2')
    expect(params.get('pageSize')).toBe('50')
  })
})
