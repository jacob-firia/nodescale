// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — a desktop table renders its cells in jsdom.
 *
 * mantine-datatable shows a column only while `useMediaQuery` answers true for
 * its `visibleMediaQuery`, and a column without one asks with the empty query,
 * which a browser always matches. A test environment whose `matchMedia` says
 * otherwise renders every row with no cells, and any test that looks for an
 * absent value then passes whatever the table holds. This pins the
 * environment: a row's values are on screen.
 */

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach } from 'vitest'

import { DataTable } from './DataTable'
import type { DataTableColumn } from '../domain/data-table.types'

afterEach(cleanup)

type Row = { id: string; name: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]

const rows: Row[] = [
  { id: 'row-1', name: 'Alpha' },
  { id: 'row-2', name: 'Bravo' },
]

const noop = () => {}

describe('DataTable on a desktop screen', () => {
  it('renders each row with its cells', () => {
    render(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          pagination={{ page: 1, pageSize: 25, totalItems: 2, totalPages: 1 }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    expect(screen.getByRole('cell', { name: 'Alpha' })).toBeVisible()
    expect(screen.getByRole('cell', { name: 'row-2' })).toBeVisible()
  })

  it("tints the row whose detail is open with the console's selected-row token", () => {
    render(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          activeRowId="row-2"
          pagination={{ page: 1, pageSize: 25, totalItems: 2, totalPages: 1 }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    const open = screen.getByRole('cell', { name: 'Bravo' }).closest('tr')!
    const other = screen.getByRole('cell', { name: 'Alpha' }).closest('tr')!
    expect(open.style.backgroundColor).toBe('var(--ct-color-row-selected)')
    expect(other.style.backgroundColor).toBe('')
  })
})
