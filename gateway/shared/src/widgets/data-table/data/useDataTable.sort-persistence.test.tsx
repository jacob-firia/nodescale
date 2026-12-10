// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useDataTable — sort persistence across navigation.
 *
 * Sorting a device list, drilling into a row, then coming back keeps the
 * sort. Sort is a URL search param, like the filters beside it, so it survives
 * the unmount: drill-in/back (and browser back, and a shared link) restore it
 * for free. Sort held in component state would be lost.
 */

import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import type { UseQueryResult } from '@tanstack/react-query'

import { useDataTable, type DataTableQueryParams } from './useDataTable.queries'

interface Row extends Record<string, unknown> {
  id: string
  name: string
}

/** Records the params each render passed to the query, so tests can assert the
 *  sort actually reaches the fetch layer rather than only the UI. */
function makeFakeQuery() {
  const seen: DataTableQueryParams[] = []
  const useQueryFn = (params: DataTableQueryParams) => {
    seen.push(params)
    return {
      data: {
        items: [] as Row[],
        totalCount: 0,
        hasMore: false,
        page: params.page,
        pageSize: params.pageSize,
      },
      isLoading: false,
      isFetching: false,
      error: null,
    } as unknown as UseQueryResult<{
      items: Row[]
      totalCount: number
      hasMore: boolean
      page: number
      pageSize: number
    }>
  }
  return { useQueryFn, seen }
}

function wrapperFor(initialEntries: string[]) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
    )
  }
}

function renderTable(
  initialEntries: string[],
  options: { defaultSort?: { sortBy: string; sortOrder: 'asc' | 'desc' } } = {}
) {
  const { useQueryFn, seen } = makeFakeQuery()
  const view = renderHook(
    () => {
      const table = useDataTable<Row>({
        useQueryFn,
        ...(options.defaultSort ? { defaultSort: options.defaultSort } : {}),
      })
      const location = useLocation()
      return { table, search: location.search }
    },
    { wrapper: wrapperFor(initialEntries) }
  )
  return { ...view, seen }
}

describe('useDataTable sort persistence', () => {
  it('reads sort from the URL', () => {
    const { result } = renderTable(['/devices?sort=name&order=asc'])

    expect(result.current.table.tableProps.sorting).toEqual({
      sortBy: 'name',
      sortOrder: 'asc',
    })
  })

  it('writes the chosen sort to the URL', () => {
    const { result } = renderTable(['/devices'])

    act(() => {
      result.current.table.tableProps.onSortChange({
        sortBy: 'name',
        sortOrder: 'asc',
      })
    })

    expect(result.current.search).toContain('sort=name')
    expect(result.current.search).toContain('order=asc')
  })

  it('restores the sort when the list is re-entered at the same URL (drill in → back)', () => {
    // Sort, capture the URL the list then lives at, unmount (drill into a
    // device), then mount fresh at that URL (navigate back).
    const first = renderTable(['/devices'])
    act(() => {
      first.result.current.table.tableProps.onSortChange({
        sortBy: 'name',
        sortOrder: 'asc',
      })
    })
    const urlAfterSort = `/devices${first.result.current.search}`
    first.unmount()

    const second = renderTable([urlAfterSort])

    expect(second.result.current.table.tableProps.sorting).toEqual({
      sortBy: 'name',
      sortOrder: 'asc',
    })
  })

  it('passes the sort down to the query', () => {
    const { seen } = renderTable(['/devices?sort=batteryLevel&order=desc'])
    const last = seen[seen.length - 1]

    expect(last?.sort).toBe('batteryLevel')
    expect(last?.order).toBe('desc')
  })

  it('falls back to defaultSort when the URL carries no sort', () => {
    const { result } = renderTable(['/devices'], {
      defaultSort: { sortBy: 'name', sortOrder: 'asc' },
    })

    expect(result.current.table.tableProps.sorting).toEqual({
      sortBy: 'name',
      sortOrder: 'asc',
    })
  })

  it('clearing the sort drops it from the URL', () => {
    const { result } = renderTable(['/devices?sort=name&order=asc'])

    act(() => {
      result.current.table.tableProps.onSortChange(null)
    })

    expect(result.current.search).not.toContain('sort=')
    expect(result.current.table.tableProps.sorting).toBeNull()
  })
})
