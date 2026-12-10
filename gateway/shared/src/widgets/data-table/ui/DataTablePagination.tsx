// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTablePagination Component
 *
 * Pagination footer for DataTable with page size selector and navigation.
 * Renders both compact (mobile) and full (desktop) layouts, using CSS visibility
 * props to show the appropriate one. This avoids the initial-render flash caused
 * by useMediaQuery's JS-based approach.
 */

import { ActionIcon, Pagination, Group, Text, Select } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import type { PaginationState } from '../domain/data-table.types'

interface DataTablePaginationProps {
  pagination: PaginationState
  onPageChange: (page: number) => void
  onPageSizeChange: (size: number) => void
  pageSizeOptions?: number[] | undefined
}

const DEFAULT_PAGE_SIZE_OPTIONS = [25, 50, 100]

/** Names for the arrow buttons, which hold only an icon. */
const CONTROL_NAMES = {
  first: 'First page',
  previous: 'Previous page',
  next: 'Next page',
  last: 'Last page',
} as const

function paginationControlProps(control: keyof typeof CONTROL_NAMES) {
  return { 'aria-label': CONTROL_NAMES[control] }
}

export function DataTablePagination({
  pagination,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = DEFAULT_PAGE_SIZE_OPTIONS,
}: DataTablePaginationProps): React.ReactElement {
  const { page, pageSize, totalItems, totalPages } = pagination

  // Calculate display range (used by desktop layout)
  const start = totalItems === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, totalItems)

  return (
    <>
      {/* Compact mobile layout — hidden at md and above */}
      <Group
        hiddenFrom="md"
        justify="center"
        gap="md"
        px="md"
        style={{
          height: 61,
          borderTop: '1px solid var(--mantine-color-default-border)',
        }}
      >
        <ActionIcon
          variant="subtle"
          size={44}
          onClick={() => onPageChange(page - 1)}
          disabled={page <= 1}
          aria-label="Previous page"
        >
          <IconChevronLeft size={20} />
        </ActionIcon>
        {/* One line: "1 / 1" in 60 px is wider than it once the gaps are counted, and
            without nowrap it broke into "1 /" over "1" at a tablet's width. */}
        <Group gap="xs" wrap="nowrap" justify="center" w={60} data-testid="page-position">
          <Text size="sm" c="dimmed" w={20} ta="right" ff="monospace">
            {page}
          </Text>
          <Text size="sm" c="dimmed">
            /
          </Text>
          <Text size="sm" c="dimmed" w={20} ta="left" ff="monospace">
            {totalPages}
          </Text>
        </Group>
        <ActionIcon
          variant="subtle"
          size={44}
          onClick={() => onPageChange(page + 1)}
          disabled={page >= totalPages}
          aria-label="Next page"
        >
          <IconChevronRight size={20} />
        </ActionIcon>
      </Group>

      {/* Full desktop layout — visible at md and above */}
      <Group
        visibleFrom="md"
        justify="space-between"
        gap="md"
        px="md"
        py="xs"
        style={{
          flexWrap: 'wrap',
          borderTop: '1px solid var(--mantine-color-default-border)',
        }}
      >
        {/* Per-page selector */}
        <Group gap="xs">
          <Text size="sm" c="dimmed">
            Show
          </Text>
          <Select
            size="sm"
            aria-label="Rows per page"
            value={String(pageSize)}
            onChange={value => onPageSizeChange(Number(value))}
            data={
              pageSizeOptions.length > 0
                ? pageSizeOptions.map(size => ({
                    value: String(size),
                    label: String(size),
                  }))
                : []
            }
            w={{ base: 75, xs: 75 }}
            styles={{ input: { minHeight: 36 } }}
          />
          <Text size="sm" c="dimmed">
            per page
          </Text>
        </Group>

        {/* Item count */}
        <Text size="sm" c="dimmed">
          Showing {start} to {end} of {totalItems} items
        </Text>

        {/* Page navigation */}
        <Pagination
          value={page}
          onChange={onPageChange}
          total={totalPages}
          size="sm"
          siblings={1}
          boundaries={1}
          getControlProps={paginationControlProps}
        />
      </Group>
    </>
  )
}
