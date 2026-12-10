// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableFilters — the desktop toolbar's Clear Filters button.
 *
 * A table whose filters are all selects that show their value (the alarm
 * list's State and Type) is reset by choosing a value, so its toolbar draws
 * no Clear Filters; every other table keeps it.
 */

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach } from 'vitest'

import { DataTableFilters } from './DataTableFilters'
import type { FilterConfig } from '../../domain/data-table.filter.types'

afterEach(cleanup)

type Filters = { status: string }

function renderToolbar(config: FilterConfig<Filters>) {
  return render(
    <MantineProvider env="test">
      <DataTableFilters
        config={config}
        filters={{ status: 'rtn' }}
        onFilterChange={() => {}}
        onClearFilters={() => {}}
        hasFilters
        counts={{}}
      />
    </MantineProvider>
  )
}

const status = {
  key: 'status',
  label: 'State',
  type: 'select',
  defaultValue: 'active',
  options: [
    { value: 'active', label: 'Active' },
    { value: 'rtn', label: 'Returned to Normal' },
  ],
} as FilterConfig<Filters>['filters'][number]

describe('DataTableFilters', () => {
  it('draws Clear Filters when a filter is set', () => {
    renderToolbar({ filters: [status] })
    expect(
      screen.getByRole('button', { name: 'Clear Filters' })
    ).toBeInTheDocument()
  })

  it('draws none for a table that asks for none', () => {
    renderToolbar({ filters: [status], showClearFilters: false })
    expect(screen.queryByRole('button', { name: 'Clear Filters' })).toBeNull()
  })
})
