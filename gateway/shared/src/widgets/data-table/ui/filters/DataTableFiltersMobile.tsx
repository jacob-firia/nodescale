// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableFiltersMobile Component
 *
 * Mobile-specific filter layout using accordion groups.
 */

import { Button, Group, Stack } from '@mantine/core'
import { IconTable, IconLayoutGrid } from '@tabler/icons-react'
import type {
  FilterConfig,
  FilterCounts,
} from '../../domain/data-table.filter.types'
import type {
  PaginationState,
  SortConfig,
  SortOption,
} from '../../domain/data-table.types'
import { renderFilter } from './RenderFilter'
import { ResultCount } from './ResultCount'
import { DataTableFiltersCompactMobile } from './DataTableFiltersCompactMobile'
import { FilterPanel } from './FilterPanel'

export interface DataTableFiltersMobileProps<TFilter extends object> {
  /** Filter configuration */
  config: FilterConfig<TFilter>
  /** Current filter values */
  filters: TFilter
  /** Callback when filters change */
  onFilterChange: (updates: Partial<TFilter>) => void
  /** Callback to clear all filters */
  onClearFilters: () => void
  /** Whether any filters are active */
  hasFilters: boolean
  /** Counts for filter options */
  counts: FilterCounts
  /** Total data count (unfiltered) */
  totalCount?: number | undefined
  /** Filtered data count */
  filteredCount?: number | undefined
  /** Whether data is loading */
  isLoading?: boolean
  /** Show layout toggle buttons */
  showLayoutToggle?: boolean | undefined
  /** Current layout mode */
  layout?: 'table' | 'card' | undefined
  /** Callback when layout changes */
  onLayoutChange?: ((layout: 'table' | 'card') => void) | undefined
  /** When true, mobile filters render as a compact icon-button toolbar instead of inline inputs. */
  mobileTitle?: boolean | undefined
  /** Pagination state for mobile inline controls */
  pagination?: PaginationState | undefined
  /** Callback when page changes (mobile inline controls) */
  onPageChange?: ((page: number) => void) | undefined
  /** Current sort configuration */
  sorting?: SortConfig | null | undefined
  /** Callback when sort changes */
  onSortChange?: ((sort: SortConfig | null) => void) | undefined
  /** Available sort options for mobile sort UI */
  sortOptions?: SortOption[] | undefined
}

/**
 * Mobile filter layout with accordion groups.
 *
 * Layout: [Search] [Result Count] [Layout Toggle]
 *
 * - Search input stays outside accordion at top
 * - Result count inline with search to prevent layout shift
 * - Layout toggle next to search
 * - Other filters grouped in accordion sections (via FilterPanel)
 * - Active count badge shown when group has filters
 * - Clear all button at bottom when filters active
 */
export function DataTableFiltersMobile<TFilter extends object>({
  config,
  filters,
  onFilterChange,
  onClearFilters,
  hasFilters,
  counts,
  totalCount,
  filteredCount,
  isLoading = false,
  showLayoutToggle = false,
  layout = 'table',
  onLayoutChange,
  mobileTitle,
  pagination,
  onPageChange,
  sorting,
  onSortChange,
  sortOptions,
}: DataTableFiltersMobileProps<TFilter>) {
  // Compact mode: title row with icon buttons
  if (mobileTitle) {
    return (
      <DataTableFiltersCompactMobile
        config={config}
        filters={filters}
        onFilterChange={onFilterChange}
        onClearFilters={onClearFilters}
        hasFilters={hasFilters}
        counts={counts}
        totalCount={totalCount}
        filteredCount={filteredCount}
        isLoading={isLoading}
        pagination={pagination}
        onPageChange={onPageChange}
        sorting={sorting}
        onSortChange={onSortChange}
        sortOptions={sortOptions}
      />
    )
  }
  // Separate text filters from other filters
  const textFilters = config.filters.filter(f => f.type === 'text')
  const otherFilters = config.filters.filter(f => f.type !== 'text')

  return (
    <Stack gap="md">
      {/* Search and Layout Toggle */}
      <Group gap="md" align="center" wrap="nowrap">
        {textFilters.length > 0 && (
          <Group gap="sm" style={{ flex: 1 }} wrap="nowrap">
            {textFilters.map(def =>
              renderFilter({
                definition: def,
                filters,
                onFilterChange,
                counts,
                totalCount,
                isLoading,
                isMobile: true,
              })
            )}
          </Group>
        )}

        {/* Result count - inline to prevent layout shift */}
        {textFilters.length > 0 && (
          <ResultCount
            config={config}
            filteredCount={filteredCount ?? 0}
            totalCount={totalCount}
            hasFilters={hasFilters}
            isLoading={isLoading}
          />
        )}

        {/* Layout Toggle */}
        {showLayoutToggle && onLayoutChange && (
          <Group gap="xs" wrap="nowrap">
            <Button
              type="button"
              variant={layout === 'table' ? 'filled' : 'outline'}
              size="md"
              h={44}
              onClick={() => onLayoutChange('table')}
              aria-label="Table view"
            >
              <IconTable size={24} stroke={2} />
            </Button>
            <Button
              type="button"
              variant={layout === 'card' ? 'filled' : 'outline'}
              size="md"
              h={44}
              onClick={() => onLayoutChange('card')}
              aria-label="Card view"
            >
              <IconLayoutGrid size={24} stroke={2} />
            </Button>
          </Group>
        )}
      </Group>

      {/* Filter Accordion */}
      {otherFilters.length > 0 && (
        <FilterPanel
          config={config}
          filters={filters}
          onFilterChange={onFilterChange}
          onClearFilters={onClearFilters}
          hasFilters={hasFilters}
          counts={counts}
          totalCount={totalCount}
          isLoading={isLoading}
          layout="accordion"
          excludeTextFilters
        />
      )}
    </Stack>
  )
}
