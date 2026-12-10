// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — an empty list says whether filters are why.
 *
 * Now that list state survives a drill-in and rides in the URL, a
 * filter arrives invisibly: from a bookmark, a shared link, or the Back button
 * three screens later. A `?status=alarm` link opened a week after the alarm
 * cleared shows an empty list that looks exactly like an empty site, and the
 * only clue is a toolbar the operator has no reason to look at.
 *
 * The table already knows whether filters are active and already holds the way
 * to clear them, so it answers the question itself rather than each list
 * remembering to.
 */

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import { DataTable } from './DataTable'
import type {
  DataTableColumn,
  DataTableProps,
} from '../domain/data-table.types'
import type { FilterConfig } from '../domain/data-table.filter.types'

afterEach(cleanup)

type Row = { id: string; name: string }
type Filters = { status?: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]

const filterConfig: FilterConfig<Filters> = {
  filters: [
    {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [
        { value: undefined, label: 'All' },
        { value: 'alarm', label: 'Alarm' },
      ],
    },
  ],
}

const pagination = { page: 1, pageSize: 25, totalItems: 0, totalPages: 0 }
const noop = () => {}

/** Settled and empty — no fetch in flight, so the empty state is a fact. */
function renderEmptyTable(props: Partial<DataTableProps<Row>> = {}) {
  return render(
    <MantineProvider env="test">
      <DataTable<Row>
        data={[]}
        columns={columns}
        getRowId={row => row.id}
        pagination={pagination}
        onPageChange={noop}
        onPageSizeChange={noop}
        isLoading={false}
        isFetching={false}
        isPending={false}
        error={null}
        emptyMessage="No devices found"
        {...(props as object)}
      />
    </MantineProvider>
  )
}

describe('DataTable empty state with filters active', () => {
  it('blames the filters rather than the site', async () => {
    renderEmptyTable({
      filterConfig,
      filters: { status: 'alarm' },
      onFiltersChange: noop,
      onClearFilters: noop,
    })

    expect(await screen.findByText('No matches')).toBeInTheDocument()
    expect(
      screen.getByText(/Filters are hiding every row/i)
    ).toBeInTheDocument()
    // The caller's copy describes a bare list, which this is not.
    expect(screen.queryByText('No devices found')).not.toBeInTheDocument()
  })

  it('offers the way out, and it works', async () => {
    const onClearFilters = vi.fn()
    renderEmptyTable({
      filterConfig,
      filters: { status: 'alarm' },
      onFiltersChange: noop,
      onClearFilters,
    })

    // Scoped by testid: the filter toolbar carries its own "Clear filters"
    // button, and the point here is that the *empty state* offers one too —
    // right where the operator is looking when the list came back blank.
    const clear = await screen.findByTestId('data-table-empty-action')
    expect(clear).toHaveTextContent(/clear filters/i)
    await userEvent.click(clear)

    expect(onClearFilters).toHaveBeenCalledOnce()
  })

  it('keeps the caller’s copy when nothing is filtered', async () => {
    renderEmptyTable({
      filterConfig,
      filters: {},
      onFiltersChange: noop,
      onClearFilters: noop,
    })

    expect(await screen.findByText('No devices found')).toBeInTheDocument()
    expect(screen.queryByText('No matches')).not.toBeInTheDocument()
    expect(
      screen.queryByTestId('data-table-empty-action')
    ).not.toBeInTheDocument()
  })

  it('keeps the caller’s copy when there are no filters at all', async () => {
    renderEmptyTable()

    expect(await screen.findByText('No devices found')).toBeInTheDocument()
    expect(screen.queryByText('No matches')).not.toBeInTheDocument()
  })

  it('defers to a caller that manages the empty state itself', async () => {
    // A client-side-filtered table sets emptyType deliberately; overriding it
    // would replace copy someone wrote for their own situation.
    renderEmptyTable({
      filterConfig,
      filters: { status: 'alarm' },
      onFiltersChange: noop,
      onClearFilters: noop,
      emptyType: 'no-results',
      emptyTitle: 'Nothing here',
    })

    expect(await screen.findByText('Nothing here')).toBeInTheDocument()
    expect(screen.getByText('No devices found')).toBeInTheDocument()
    expect(screen.queryByText('No matches')).not.toBeInTheDocument()
  })

  it('does not blame filters while a first fetch is still running', () => {
    // The contract still binds: an unanswered query is never a fact,
    // filters or no filters.
    renderEmptyTable({
      filterConfig,
      filters: { status: 'alarm' },
      onFiltersChange: noop,
      onClearFilters: noop,
      isPending: true,
      isFetching: true,
    })

    expect(screen.getByTestId('data-table-loading')).toBeInTheDocument()
    expect(screen.queryByText('No matches')).not.toBeInTheDocument()
  })
})

describe('DataTable empty state copy', () => {
  it('takes copy set in lines, so a caller can break it where it reads', () => {
    renderEmptyTable({
      emptyTitle: 'Nothing here',
      emptyMessage: (
        <>
          <span>First line.</span>
          <span>Second line.</span>
        </>
      ),
    })
    expect(screen.getByText('First line.')).toBeInTheDocument()
    expect(screen.getByText('Second line.')).toBeInTheDocument()
  })

  it('draws no border of its own inside the table', () => {
    renderEmptyTable({ emptyTitle: 'Nothing here' })
    let el: HTMLElement | null = screen.getByText('Nothing here')
    for (; el; el = el.parentElement) {
      expect(el.style.border).toBe('')
    }
  })
})
