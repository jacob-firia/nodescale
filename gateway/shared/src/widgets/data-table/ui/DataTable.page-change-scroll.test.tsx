// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — a page change starts you at the top of the new page.
 *
 * The card list resets its own scroller when the page changes, but the desktop
 * table has no scroller of its own on most screens: it grows to its full height
 * and the section layout above it is what actually scrolls. Resetting the row
 * container there is a no-op, so an operator paging through a long fleet landed
 * on the *bottom* of each new page and had to scroll up to read it from the top.
 *
 * The desktop path resets its own inner scroller (the owner of the scroll in
 * bounded FullBleed layouts, where scrollIntoView on the wrapper is a no-op)
 * and also anchors on the table wrapper, letting the browser resolve whichever
 * ancestor scrolls in flow layouts. These tests pin the properties that make
 * that safe: both resets fire on a page change, both stay quiet on first
 * render (so loading a page does not scroll past the toolbars and charts above
 * the table), and the card list's own behaviour on mobile is left alone.
 */

import { render, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest'

import { DataTable } from './DataTable'
import type { DataTableColumn } from '../domain/data-table.types'

// jsdom ships no Element.scrollTo — not even a stub to spy on — and the card
// list calls it on its own container, so the mobile case cannot render without
// this. Mirrors the scrollIntoView stub in vitest.setup.ts.
HTMLElement.prototype.scrollTo = () => {}

const mockedIsMobile = vi.fn(() => false)
vi.mock('../../../shared/hooks/useIsMobile', () => ({
  useIsMobile: () => mockedIsMobile(),
}))

type Row = { id: string; name: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]

const rows: Row[] = Array.from({ length: 3 }, (_, i) => ({
  id: `row-${i}`,
  name: `Row ${i}`,
}))

const noop = () => {}

function renderAtPage(page: number, pageSize = 25) {
  return render(
    <MantineProvider env="test">
      <DataTable<Row>
        data={rows}
        columns={columns}
        getRowId={row => row.id}
        pagination={{ page, pageSize, totalItems: 500, totalPages: 20 }}
        onPageChange={noop}
        onPageSizeChange={noop}
        isLoading={false}
        isFetching={false}
        isPending={false}
        error={null}
      />
    </MantineProvider>
  )
}

let scrollIntoView: ReturnType<typeof vi.spyOn>
let scrollTo: ReturnType<typeof vi.spyOn>

beforeEach(() => {
  mockedIsMobile.mockReturnValue(false)
  scrollIntoView = vi
    .spyOn(HTMLElement.prototype, 'scrollIntoView')
    .mockImplementation(() => {})
  scrollTo = vi
    .spyOn(HTMLElement.prototype, 'scrollTo')
    .mockImplementation(() => {})
})

afterEach(() => {
  vi.restoreAllMocks()
  cleanup()
})

describe('DataTable page-change scroll', () => {
  it('does not scroll on first render', () => {
    renderAtPage(1)

    expect(scrollIntoView).not.toHaveBeenCalled()
    expect(scrollTo).not.toHaveBeenCalled()
  })

  it('scrolls the table back into view when the page changes', () => {
    const { rerender } = renderAtPage(1)
    expect(scrollIntoView).not.toHaveBeenCalled()

    rerender(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          pagination={{
            page: 2,
            pageSize: 25,
            totalItems: 500,
            totalPages: 20,
          }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    expect(scrollIntoView).toHaveBeenCalledWith({
      block: 'start',
      inline: 'nearest',
    })
  })

  it('resets the inner desktop scroller when the page changes', () => {
    // Bounded layouts (FullBleedLayout pages): the inner scroller Box owns the
    // scroll and scrollIntoView on the wrapper is a no-op, so this reset is
    // the one that actually moves.
    const { rerender } = renderAtPage(1)
    expect(scrollTo).not.toHaveBeenCalled()

    rerender(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          pagination={{
            page: 2,
            pageSize: 25,
            totalItems: 500,
            totalPages: 20,
          }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    expect(scrollTo).toHaveBeenCalledWith({ top: 0 })
  })

  it('scrolls when the page size changes', () => {
    const { rerender } = renderAtPage(1, 25)

    rerender(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          pagination={{
            page: 1,
            pageSize: 100,
            totalItems: 500,
            totalPages: 5,
          }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it('leaves the card list to its own scroll reset on mobile', () => {
    mockedIsMobile.mockReturnValue(true)
    const { rerender } = renderAtPage(1)

    rerender(
      <MantineProvider env="test">
        <DataTable<Row>
          data={rows}
          columns={columns}
          getRowId={row => row.id}
          pagination={{
            page: 2,
            pageSize: 25,
            totalItems: 500,
            totalPages: 20,
          }}
          onPageChange={noop}
          onPageSizeChange={noop}
          isLoading={false}
          isFetching={false}
          isPending={false}
          error={null}
        />
      </MantineProvider>
    )

    expect(scrollIntoView).not.toHaveBeenCalled()
  })
})
