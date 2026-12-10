// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableFilters Component
 *
 * Main filter renderer that displays filters based on configuration.
 * Supports desktop layout with inline filters and mobile accordion layout.
 */

import { useState, useRef, useEffect, useCallback } from 'react'
import { Button, Group, Stack, ActionIcon, Box } from '@mantine/core'
import {
  IconTable,
  IconLayoutGrid,
  IconX,
  IconSearch,
} from '@tabler/icons-react'
import type {
  FilterConfig,
  FilterCounts,
  FilterDefinition,
  TextFilterDefinition,
} from '../../domain/data-table.filter.types'
import type {
  PaginationState,
  SortConfig,
  SortOption,
} from '../../domain/data-table.types'
import { isFilterValueActive } from '../../domain/data-table.utils.rules'
import { renderFilter } from './RenderFilter'
import { ResultCount } from './ResultCount'
import { DataTableFiltersMobile } from './DataTableFiltersMobile'
import { useCompactFilters } from './use-compact-filters'
import { TextFilter } from './components'
import classes from './DataTableFilters.module.css'

export interface DataTableFiltersProps<TFilter extends object> {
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
  isLoading?: boolean | undefined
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
  /** Extra controls rendered inline after the filter controls in the
   *  desktop toolbar row. Ignored by the mobile layout. */
  headerActions?: React.ReactNode
}

/**
 * Layout toggle button group
 */
function LayoutToggle({
  layout,
  onLayoutChange,
  isMobile,
}: {
  layout: 'table' | 'card'
  onLayoutChange: (layout: 'table' | 'card') => void
  isMobile: boolean
}) {
  const buttonSize = isMobile ? 'md' : 'sm'
  const buttonHeight = isMobile ? 44 : undefined
  const iconSize = isMobile ? 24 : 20

  return (
    <Group gap="xs">
      <Button
        type="button"
        variant={layout === 'table' ? 'filled' : 'outline'}
        size={buttonSize}
        h={buttonHeight}
        onClick={() => onLayoutChange('table')}
        aria-label="Table view"
      >
        <IconTable size={iconSize} stroke={2} />
      </Button>
      <Button
        type="button"
        variant={layout === 'card' ? 'filled' : 'outline'}
        size={buttonSize}
        h={buttonHeight}
        onClick={() => onLayoutChange('card')}
        aria-label="Card view"
      >
        <IconLayoutGrid size={iconSize} stroke={2} />
      </Button>
    </Group>
  )
}

/**
 * DataTableFilters renders a complete filter UI based on configuration.
 *
 * Desktop layout:
 * ```
 * [🔍] Filters: [All][Online][Offline]  [Status ▼]  [Clear]  "5 of 12"  [Table][Card]
 * [═══════ Collapsible search panel (blue tint) ════════════════════════════════════]
 * ```
 *
 * Search toggle button is inline with filters. Clicking it reveals a search panel below.
 * The button and panel share the same blue color to indicate they are connected.
 * Mobile layout uses accordion groups.
 */
export function DataTableFilters<TFilter extends object>({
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
  headerActions,
}: DataTableFiltersProps<TFilter>) {
  const isMobile = useCompactFilters()
  const [searchOpen, setSearchOpen] = useState(false)
  const searchInputRef = useRef<HTMLInputElement>(null)

  // Separate text filters from other filters
  const textFilters = config.filters.filter(
    (f: FilterDefinition) => f.type === 'text'
  )
  const otherFilters = config.filters.filter(
    (f: FilterDefinition) => f.type !== 'text'
  )

  const hasActiveSearch = textFilters.some(f =>
    isFilterValueActive(filters[f.key as keyof TFilter])
  )

  const buttonSize = isMobile ? 'md' : 'sm'

  // Toggle search panel open/closed. Closing keeps the filter applied — it
  // collapses the input, nothing more; the active-styled search button says a
  // search is narrowing the list. (Clearing the filter on close would read as
  // the search "not sticking".)
  const handleToggleSearch = useCallback(() => {
    setSearchOpen(open => !open)
  }, [])

  // Auto-focus search input when panel opens
  useEffect(() => {
    if (searchOpen) {
      const timer = setTimeout(() => {
        searchInputRef.current?.focus()
      }, 50)
      return () => clearTimeout(timer)
    }
  }, [searchOpen])

  // Mobile layout - use accordion
  if (isMobile) {
    return (
      <DataTableFiltersMobile
        config={config}
        filters={filters}
        onFilterChange={onFilterChange}
        onClearFilters={onClearFilters}
        hasFilters={hasFilters}
        counts={counts}
        totalCount={totalCount}
        filteredCount={filteredCount}
        isLoading={isLoading}
        showLayoutToggle={showLayoutToggle}
        layout={layout}
        onLayoutChange={onLayoutChange}
        mobileTitle={mobileTitle}
        pagination={pagination}
        onPageChange={onPageChange}
        sorting={sorting}
        onSortChange={onSortChange}
        sortOptions={sortOptions}
      />
    )
  }

  // Desktop layout
  return (
    <Stack gap={0}>
      {/* Toolbar row: Search toggle + Filters + Result Count + Layout Toggle */}
      <Group gap="xs" align="center" wrap="wrap">
        {/* Search toggle button. Active-styled while a search filter is
            applied, even with the panel collapsed — the filter survives the
            close, so the toolbar must say the list is narrowed. */}
        {textFilters.length > 0 && (
          <ActionIcon
            variant={searchOpen || hasActiveSearch ? 'light' : 'default'}
            {...((searchOpen || hasActiveSearch) && { color: 'blue' })}
            size="input-sm"
            onClick={handleToggleSearch}
            aria-label={searchOpen ? 'Close search' : 'Open search'}
          >
            {searchOpen ? <IconX size={18} /> : <IconSearch size={18} />}
          </ActionIcon>
        )}

        {/* Non-text filters */}
        {otherFilters.length > 0 && (
          <>
            {otherFilters.map((def: FilterDefinition) =>
              renderFilter({
                definition: def,
                filters,
                onFilterChange,
                counts,
                totalCount,
                isLoading,
                isMobile: false,
              })
            )}
          </>
        )}

        {/* Clear filters */}
        {hasFilters && config.showClearFilters !== false && (
          <Button
            type="button"
            variant="subtle"
            size={buttonSize}
            onClick={onClearFilters}
            leftSection={<IconX size={16} />}
          >
            Clear Filters
          </Button>
        )}

        {/* Consumer-supplied toolbar controls (e.g. a sort-mode chip) */}
        {headerActions}

        {/* Spacer */}
        <Box style={{ flex: 1 }} />

        {/* Result count */}
        {config.showResultCount && (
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
          <LayoutToggle
            layout={layout}
            onLayoutChange={onLayoutChange}
            isMobile={false}
          />
        )}
      </Group>

      {/* Collapsible search panel */}
      {textFilters.length > 0 && (
        <Box
          className={`${classes['searchPanel']}${searchOpen ? ` ${classes['searchPanelOpen']}` : ''}`}
          aria-hidden={!searchOpen}
          {...(searchOpen ? {} : { inert: true })}
        >
          <div>
            <Group gap="sm">
              {textFilters.map((def, index) => (
                <TextFilter
                  key={def.key}
                  ref={index === 0 ? searchInputRef : undefined}
                  value={
                    filters[def.key as keyof TFilter] as string | undefined
                  }
                  onChange={(newValue: string | undefined) => {
                    onFilterChange({ [def.key]: newValue } as Partial<TFilter>)
                  }}
                  definition={def as TextFilterDefinition}
                  isLoading={isLoading}
                />
              ))}
            </Group>
          </div>
        </Box>
      )}
    </Stack>
  )
}
