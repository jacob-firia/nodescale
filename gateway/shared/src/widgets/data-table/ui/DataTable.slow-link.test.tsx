// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — slow-link state resilience.
 *
 * On a very slow gateway link the table must never claim "no data" while a
 * request is still in flight, and must never throw away rows it already has
 * because a background refetch failed. Both were reported from the field: a
 * device list rendered its empty state ("No devices found") with a settled
 * "1/0" page badge while the fleet existed and the connection dot was green.
 *
 * The states asserted here are the full contract:
 *   first load                 → skeleton
 *   empty + still fetching     → skeleton   (was: empty state)
 *   empty + pending, not fetching → skeleton   (was: empty state)
 *   error + cached rows        → rows + notice (was: error body, rows discarded)
 *   settled + genuinely empty  → empty state
 */

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach } from 'vitest'

import { DataTable } from './DataTable'
import type {
  DataTableColumn,
  DataTableProps,
} from '../domain/data-table.types'

afterEach(cleanup)

type Row = { id: string; name: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]

const rows: Row[] = [
  { id: '1', name: 'R1-1' },
  { id: '2', name: 'R1-2' },
]

const pagination = { page: 1, pageSize: 25, totalItems: 0, totalPages: 0 }
const noop = () => {}

/**
 * Rows are asserted through the card layout, which renders via our own
 * `DataTableCardGrid`. The desktop table body comes from `mantine-datatable`,
 * which renders an empty `<tbody>` under jsdom — that path is covered in
 * `DataTable.slow-link.browser.test.tsx` against real Chromium. The state
 * machine under test is the same either way.
 */
const cardLayout = {
  layout: 'card' as const,
  renderCard: (row: Row) => <div>{row.name}</div>,
}

function renderTable(props: Partial<DataTableProps<Row>>) {
  return render(
    <MantineProvider env="test">
      <DataTable<Row>
        data={[]}
        columns={columns}
        getRowId={row => row.id}
        pagination={pagination}
        onPageChange={noop}
        onPageSizeChange={noop}
        emptyMessage="No devices found"
        {...(props as object)}
      />
    </MantineProvider>
  )
}

describe('DataTable slow-link states', () => {
  it('shows the skeleton on first load', () => {
    renderTable({ data: [], isLoading: true })

    expect(screen.getByTestId('data-table-loading')).toBeInTheDocument()
    expect(screen.queryByText('No devices found')).not.toBeInTheDocument()
  })

  it('shows the skeleton — not the empty state — while a fetch is in flight with no rows yet', () => {
    // The field failure: query settled out of `isLoading` but data has not
    // arrived. Claiming "No devices found" here reads as "this site has no
    // devices", mid-commissioning.
    renderTable({ data: [], isLoading: false, isFetching: true })

    expect(screen.getByTestId('data-table-loading')).toBeInTheDocument()
    expect(screen.queryByText('No devices found')).not.toBeInTheDocument()
    expect(screen.queryByText('No data available')).not.toBeInTheDocument()
  })

  it('shows the skeleton when the query is pending but no fetch is running', () => {
    // The state neither other flag can see. `isLoading` is `isPending &&
    // isFetching`, so a cancelled in-flight fetch drops both at once and leaves
    // the query pending, idle, and empty. Without this, a slow response would
    // leave "No devices found" on screen until the next poll, which is up to
    // 60s away while SSE is live.
    renderTable({
      data: [],
      isLoading: false,
      isFetching: false,
      isPending: true,
      error: null,
    })

    expect(screen.getByTestId('data-table-loading')).toBeInTheDocument()
    expect(screen.queryByText('No devices found')).not.toBeInTheDocument()
  })

  it('prefers the error body over the skeleton when a pending query has an error', () => {
    // `isPending` must not outrank a failure we can actually report — an error
    // with nothing cached is an answer, and a skeleton would hide it forever.
    renderTable({
      data: [],
      isLoading: false,
      isFetching: false,
      isPending: true,
      error: new Error('Network request failed'),
    })

    expect(screen.getByText('Failed to load data')).toBeInTheDocument()
    expect(screen.queryByTestId('data-table-loading')).not.toBeInTheDocument()
  })

  it('shows rows, not a skeleton, when a pending query still has cached rows', () => {
    renderTable({
      data: rows,
      isLoading: false,
      isFetching: false,
      isPending: true,
      ...cardLayout,
    })

    expect(screen.getByText('R1-1')).toBeInTheDocument()
    expect(screen.queryByTestId('data-table-loading')).not.toBeInTheDocument()
  })

  it('keeps cached rows visible when a background refetch fails', () => {
    // A failed poll on a 12s-ping link must not blank a table that still has
    // a good fleet in cache.
    renderTable({
      data: rows,
      isLoading: false,
      error: new Error('Network request failed'),
      ...cardLayout,
    })

    expect(screen.getByText('R1-1')).toBeInTheDocument()
    expect(screen.getByText('R1-2')).toBeInTheDocument()
    // The blocking error body must not have replaced the rows.
    expect(screen.queryByText('Failed to load data')).not.toBeInTheDocument()
  })

  it('surfaces a non-blocking notice alongside stale rows', () => {
    renderTable({
      data: rows,
      isLoading: false,
      error: new Error('Network request failed'),
    })

    expect(screen.getByRole('status', { name: /connection/i })).toBeInTheDocument()
  })

  it('still shows the blocking error body when there is nothing cached', () => {
    renderTable({
      data: [],
      isLoading: false,
      error: new Error('Network request failed'),
    })

    expect(screen.getByText('Failed to load data')).toBeInTheDocument()
  })

  it('still shows the empty state for a settled, genuinely empty result', () => {
    // A query that succeeded with zero rows reports `isPending: false` — that
    // is what makes this an answer and not a gap.
    renderTable({
      data: [],
      isLoading: false,
      isFetching: false,
      isPending: false,
      error: null,
    })

    expect(screen.getByText('No devices found')).toBeInTheDocument()
    expect(screen.queryByTestId('data-table-loading')).not.toBeInTheDocument()
  })

  it('shows the no-results empty state immediately even while background polling', () => {
    // A filter that matches nothing is a settled answer — it must not shimmer
    // just because the 10s poll happens to be in flight.
    renderTable({
      data: [],
      isLoading: false,
      isFetching: true,
      emptyType: 'no-results',
    })

    expect(screen.getByText('No results found')).toBeInTheDocument()
    expect(screen.queryByTestId('data-table-loading')).not.toBeInTheDocument()
  })
})
