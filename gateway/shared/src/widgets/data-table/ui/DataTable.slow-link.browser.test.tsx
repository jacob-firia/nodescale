// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — slow-link states against the real desktop table.
 *
 * The jsdom sibling (`DataTable.slow-link.test.tsx`) covers the state machine
 * through our own card renderer. This file covers the same contract on the
 * `mantine-datatable` desktop path, which only renders rows in a real browser.
 */

import { test, expect } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '../../../shared/test-utils/browser-test-utils'
import { DataTable } from './DataTable'
import type { DataTableColumn } from '../domain/data-table.types'

type Row = { id: string; name: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]

const rows: Row[] = [
  { id: '1', name: 'R1-1' },
  { id: '2', name: 'R1-2' },
]

const pagination = { page: 1, pageSize: 25, totalItems: 2, totalPages: 1 }
const noop = () => {}

function Frame({
  data,
  isLoading,
  isFetching,
  error,
}: {
  data: Row[]
  isLoading?: boolean
  isFetching?: boolean
  error?: Error | null
}) {
  return (
    <div style={{ width: '800px', height: '400px', display: 'flex' }}>
      <DataTable<Row>
        data={data}
        columns={columns}
        getRowId={row => row.id}
        isLoading={isLoading}
        isFetching={isFetching}
        error={error}
        pagination={pagination}
        onPageChange={noop}
        onPageSizeChange={noop}
        emptyMessage="No devices found"
      />
    </div>
  )
}

test('a failed refetch keeps the rows it already has', async () => {
  const screen = await render(<Frame data={rows} />, { wrapper: TestProviders })
  await expect.element(screen.getByText('R1-1')).toBeInTheDocument()

  await screen.rerender(
    <Frame data={rows} error={new Error('Network request failed')} />
  )

  // Rows survive, and the failure is stated without hiding them.
  await expect.element(screen.getByText('R1-1')).toBeInTheDocument()
  await expect.element(screen.getByText('R1-2')).toBeInTheDocument()
  await expect
    .element(screen.getByRole('status', { name: /connection/i }))
    .toBeInTheDocument()
  expect(screen.container.textContent).not.toContain('Failed to load data')
})

test('an in-flight refetch with no rows shows the skeleton, not the empty state', async () => {
  const screen = await render(<Frame data={[]} isFetching={true} />, {
    wrapper: TestProviders,
  })

  await expect
    .element(screen.getByTestId('data-table-loading'))
    .toBeInTheDocument()
  expect(screen.container.textContent).not.toContain('No devices found')
})

test('a settled empty result still states that it is empty', async () => {
  const screen = await render(<Frame data={[]} isFetching={false} />, {
    wrapper: TestProviders,
  })

  await expect
    .element(screen.getByText('No devices found'))
    .toBeInTheDocument()
})
