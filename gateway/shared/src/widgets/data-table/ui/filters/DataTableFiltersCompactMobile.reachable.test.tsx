// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The phone toolbar's search and paging are reachable without a tap.
 *
 * A site is browsed on a phone at least as often as on a desk, so the controls
 * that find a row and turn a page stay in reach rather than behind a
 * disclosure button.
 *
 * These assertions are written against the accessibility tree on purpose. A
 * collapsed panel keeps its input mounted and merely marks the wrapper
 * `aria-hidden`/`inert`, so a query by placeholder or test id passes while the
 * control is unreachable — exactly the bug. `getByRole` skips anything hidden
 * from assistive technology, which is the same thing a thumb cannot reach.
 */

import { render, screen, cleanup, within } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { describe, it, expect, afterEach, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import { DataTableFiltersCompactMobile } from './DataTableFiltersCompactMobile'
import type {
  FilterConfig,
  FilterCounts,
} from '../../domain/data-table.filter.types'
import type { PaginationState } from '../../domain/data-table.types'

afterEach(cleanup)

type Filters = { search?: string; mode?: string }

const config: FilterConfig<Filters> = {
  filters: [
    {
      key: 'search',
      type: 'text',
      label: 'Search',
      placeholder: 'Search name, ID, or MAC…',
    },
    {
      key: 'mode',
      type: 'button-group',
      label: 'Mode',
      options: [
        { value: 'auto', label: 'Auto' },
        { value: 'manual', label: 'Manual' },
      ],
    },
  ],
}

const counts: FilterCounts = { mode: { auto: 80, manual: 14 } }
const noop = () => {}

function renderToolbar(
  props: Partial<
    React.ComponentProps<typeof DataTableFiltersCompactMobile<Filters>>
  > = {}
) {
  return render(
    <MantineProvider env="test">
      <DataTableFiltersCompactMobile<Filters>
        config={config}
        filters={{}}
        onFilterChange={noop}
        onClearFilters={noop}
        hasFilters={false}
        counts={counts}
        totalCount={94}
        filteredCount={94}
        {...props}
      />
    </MantineProvider>
  )
}

describe('search', () => {
  it('is reachable with no interaction', () => {
    renderToolbar()

    // Named from the filter definition's `label`, which TextFilter passes
    // through as the input's aria-label.
    expect(screen.getByRole('textbox', { name: 'Search' })).toBeVisible()
  })

  it('offers no button that reveals it', () => {
    renderToolbar()

    expect(
      screen.queryByRole('button', { name: /open search/i })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /close search/i })
    ).not.toBeInTheDocument()
  })

  it('reports what was typed', async () => {
    const user = userEvent.setup()
    const onFilterChange = vi.fn()
    renderToolbar({ onFilterChange })

    await user.type(screen.getByRole('textbox', { name: 'Search' }), 'r1')

    // TextFilter debounces, so the change lands on a timer rather than per key.
    await vi.waitFor(
      () => {
        expect(onFilterChange).toHaveBeenCalledWith({ search: 'r1' })
      },
      { timeout: 2000 }
    )
  })

  it('shows the query it is already filtering by', () => {
    renderToolbar({ filters: { search: 'r1' }, hasFilters: true })

    expect(screen.getByRole('textbox', { name: 'Search' })).toHaveValue('r1')
  })
})

const fourPages: PaginationState = {
  page: 1,
  pageSize: 25,
  totalItems: 94,
  totalPages: 4,
}

describe('paging', () => {
  it('is reachable with no interaction', () => {
    renderToolbar({ pagination: fourPages, onPageChange: noop })

    expect(screen.getByRole('button', { name: 'Previous page' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeVisible()
    expect(screen.getByText('1')).toBeVisible()
    expect(screen.getByText('4')).toBeVisible()
  })

  it('offers no button that reveals it', () => {
    renderToolbar({ pagination: fourPages, onPageChange: noop })

    expect(
      screen.queryByRole('button', { name: /page navigation/i })
    ).not.toBeInTheDocument()
  })

  it('turns the page on one tap', async () => {
    const user = userEvent.setup()
    const onPageChange = vi.fn()
    renderToolbar({ pagination: fourPages, onPageChange })

    await user.click(screen.getByRole('button', { name: 'Next page' }))

    expect(onPageChange).toHaveBeenCalledWith(2)
  })

  it('stops at the first and last page', () => {
    const { rerender } = renderToolbar({
      pagination: fourPages,
      onPageChange: noop,
    })
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeEnabled()

    rerender(
      <MantineProvider env="test">
        <DataTableFiltersCompactMobile<Filters>
          config={config}
          filters={{}}
          onFilterChange={noop}
          onClearFilters={noop}
          hasFilters={false}
          counts={counts}
          totalCount={94}
          filteredCount={94}
          pagination={{ ...fourPages, page: 4 }}
          onPageChange={noop}
        />
      </MantineProvider>
    )
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })

  it('holds its row on a single-page list rather than collapsing', () => {
    renderToolbar({
      pagination: { page: 1, pageSize: 25, totalItems: 8, totalPages: 1 },
      onPageChange: noop,
    })

    // Both ends are the same page, so neither arrow does anything — but the
    // row stays, because the toolbar's height must not depend on the data
    // (the stability suite asserts exactly that).
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })

  it('reads as one empty page rather than page 1 of 0', () => {
    renderToolbar({
      pagination: { page: 1, pageSize: 25, totalItems: 0, totalPages: 0 },
      onPageChange: noop,
    })

    expect(screen.getByLabelText('Page number')).toHaveTextContent('1/1')
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })

  it('states no page count until the query settles', () => {
    // A settled `1/0` reads as "this site has nothing". An unsettled query has
    // no count to state.
    renderToolbar({
      pagination: { page: 1, pageSize: 25, totalItems: 0, totalPages: 0 },
      onPageChange: noop,
      isLoading: true,
    })

    expect(screen.getByLabelText('Page number')).toHaveTextContent('—')
  })
})

describe('the control row', () => {
  it('is skipped when it would hold neither a pager nor a sheet button', () => {
    // A wizard's target picker: search only, no sort, no non-text filter, no
    // pagination. An empty 44 px strip there reads as a control that failed to
    // load, so the row is not rendered at all.
    render(
      <MantineProvider env="test">
        <DataTableFiltersCompactMobile<Filters>
          config={{ filters: [config.filters[0]!] }}
          filters={{}}
          onFilterChange={noop}
          onClearFilters={noop}
          hasFilters={false}
          counts={{}}
          totalCount={2}
          filteredCount={2}
        />
      </MantineProvider>
    )

    expect(screen.getByRole('textbox', { name: 'Search' })).toBeVisible()
    expect(screen.queryAllByRole('button')).toHaveLength(0)
  })

  it('still renders when only the sheet button is there', () => {
    renderToolbar()

    expect(
      screen.getByRole('button', { name: /open (sort and )?filters/i })
    ).toBeVisible()
  })
})

describe('the filters button', () => {
  it('reads Filters, with the count of filters set beside the word', () => {
    renderToolbar({ filters: { mode: 'auto' }, hasFilters: true })
    const button = screen.getByRole('button', { name: 'Open filters' })
    expect(button).toHaveTextContent(/^Filters1$/)
    expect(within(button).getByLabelText('1 filter on')).toBeVisible()
  })

  it('reads Filters alone when no filter is set', () => {
    renderToolbar()
    const button = screen.getByRole('button', { name: 'Open filters' })
    expect(button).toHaveTextContent(/^Filters$/)
  })
})
