// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { DataTablePagination } from './DataTablePagination'

afterEach(cleanup)

describe('DataTablePagination', () => {
  it('keeps the compact page position on one line', () => {
    render(
      <MantineProvider env="test">
        <DataTablePagination
          pagination={{ page: 1, pageSize: 25, totalItems: 10, totalPages: 1 }}
          onPageChange={vi.fn()}
          onPageSizeChange={vi.fn()}
        />
      </MantineProvider>
    )
    expect(screen.getByTestId('page-position').getAttribute('style')).toContain(
      '--group-wrap: nowrap'
    )
  })

  it('names every control, so a screen reader can tell them apart', () => {
    render(
      <MantineProvider env="test">
        <DataTablePagination
          pagination={{ page: 2, pageSize: 25, totalItems: 80, totalPages: 4 }}
          onPageChange={vi.fn()}
          onPageSizeChange={vi.fn()}
        />
      </MantineProvider>
    )
    const named = screen.getAllByLabelText('Rows per page')
    expect(named.some(el => el.tagName === 'INPUT')).toBe(true)
    // Each arrow twice: the compact pager and the full one.
    expect(screen.getAllByRole('button', { name: 'Previous page' })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: 'Next page' })).toHaveLength(2)
  })
})
