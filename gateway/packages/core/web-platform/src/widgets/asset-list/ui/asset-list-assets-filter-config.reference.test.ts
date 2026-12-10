// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Site List's Setup status option. Off (the default), the Status filter
 * offers the four options it always has; on, "Setup" comes last and selects
 * the server's `pending` status. The table reads the filter from the URL's
 * `status` key and accepts only a value one of its options carries, so the
 * option is also what lets `?status=pending` open the list on it.
 */

import { describe, it, expect } from 'vitest'
import type { FilterDefinition } from '@iot/ui/widgets/data-table'
import { buildAssetFilterConfig } from './asset-list-assets-filter-config'

function statusFilter(
  options?: Parameters<typeof buildAssetFilterConfig>[0]
): FilterDefinition {
  const def = buildAssetFilterConfig(options).filters.find(
    f => f.key === 'nodeStatus'
  )
  if (!def) throw new Error('no Status filter')
  return def
}

function optionsOf(def: FilterDefinition) {
  return 'options' in def ? def.options : []
}

describe('Status filter, Setup option off (the default)', () => {
  it('offers the four statuses it always has', () => {
    expect(optionsOf(statusFilter())).toEqual([
      { value: undefined, label: 'All Statuses' },
      { value: 'alarm', label: 'Alarm' },
      { value: 'acknowledged', label: 'Acknowledged' },
      { value: 'rtn', label: 'RTN Pending' },
      { value: 'normal', label: 'Normal' },
    ])
  })
})

describe('Status filter, Setup option on', () => {
  it('adds Setup last, for the pending status', () => {
    const options = optionsOf(statusFilter({ showSetupStatus: true }))
    expect(options.at(-1)).toEqual({ value: 'pending', label: 'Setup' })
    expect(options).toHaveLength(6)
  })

  it('reads its value from the URL key status', () => {
    expect(statusFilter({ showSetupStatus: true }).urlParam).toBe('status')
  })
})
