// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable Component
 *
 * Paginated data table using TanStack Table and Mantine styling.
 * Supports sorting, selection, row actions, responsive mobile cards, and optional embedded toolbar/filters.
 *
 * Uses a stable component tree so that the header (filters, search bar) is never
 * unmounted during loading/error/empty state transitions. This prevents focus loss
 * in search inputs when data refetches.
 */

import { useCallback, useMemo, useState } from 'react'
import {
  useReactTable,
  getCoreRowModel,
  type SortingState,
} from '@tanstack/react-table'
import { Card, Box, Text } from '@mantine/core'

import type { DataTableProps, SortConfig } from '../domain/data-table.types'
import { useRowSelection } from '../data/useRowSelection.store'
import { useIsMobile } from '../../../shared/hooks/useIsMobile'
import { useWindowScroll } from '../../../shared/contexts'
import { useFilterCounts } from '../data/useFilterCounts.queries'
import { useFloatingHeaderScroll } from '../../../shared/hooks/useFloatingHeaderScroll'
import { DataTablePagination } from './DataTablePagination'
import { DataTableHeader } from './DataTableHeader'
import { DataTableBody } from './DataTableBody'
import { DataTableFilters } from './filters/DataTableFilters'
import { DataTableStaleNotice } from './states'
import { isFilterValueActive } from '../domain/data-table.utils.rules'

export function DataTable<T extends Record<string, unknown>>({
  data,
  columns,
  getRowId,
  pagination,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions,
  sorting,
  onSortChange,
  sortOptions,
  selectionMode,
  selectable,
  selectedIds: controlledSelectedIds,
  onSelectionChange,
  selectedId,
  onSelectedIdChange,
  actions,
  isLoading,
  isFetching,
  isPending,
  cardOwnsControls,
  error,
  emptyMessage,
  emptyType,
  emptyTitle,
  onEmptyRetry,
  emptyActionLabel,
  onEmptyAction,
  onErrorRetry,
  onRowClick,
  className = '',
  variant = 'card',
  renderCard,
  headerContent,
  headerActions,
  showHeader,
  headerPadding: headerPaddingProp,
  // Declarative filter props
  filterConfig,
  filters,
  onFiltersChange,
  onClearFilters,
  totalCount,
  serverFilterCounts,
  mobileTitle,
  mobilePrefixTitle,
  mobileHeaderPrefix,
  stickyPrefix,
  prefixMode,
  // Layout toggle props
  layout,
  onLayoutChange,
  showLayoutToggle,
  // Density props
  density,
  narrow,
  // Infinite scroll props
  infiniteScroll,
  // Active row highlight
  activeRowId,
}: DataTableProps<T>): React.ReactElement {
  const isMobile = useIsMobile()

  // "Do we have an answer we can state as fact?" One boolean, and every input
  // that can make the answer "no".
  //
  // `isLoading` alone is not enough: TanStack drops it as soon as the query
  // leaves its pending state, so a slow gateway leaves a window where nothing
  // is loading, nothing errored, and no rows have arrived — which a table
  // reading only `isLoading` renders as "No devices found". Mid-commissioning
  // that reads as a claim about the site.
  //
  // `isPending` covers the case neither other flag can see. `isLoading` is
  // `isPending && isFetching`, so both go false together when an in-flight
  // fetch is cancelled — the query drops back to pending, idle, and empty, and
  // says so with no error to show; without `isPending` a slow response leaves
  // the table on the empty state until the next poll. A query that has never answered is never a fact about the
  // site, however it got that way.
  //
  // A filter that matches nothing is the exception: that answer is computed
  // from rows we already have, so it stays visible even while the background
  // poll runs. Otherwise it would shimmer every ten seconds.
  const hasRows = data.length > 0

  // Check if any filters are changed from their defaults
  const hasFilters = useMemo(() => {
    if (!filterConfig || !filters) return false
    const filterValues = filters as Record<string, unknown>
    return filterConfig.filters.some(def => {
      const value = filterValues[def.key]
      if (!isFilterValueActive(value)) return false
      if (def.defaultValue !== undefined && value === def.defaultValue)
        return false
      return true
    })
  }, [filterConfig, filters])

  // An empty list with filters on is not an empty site — but it looks exactly
  // like one, and a filter restored from a bookmark or a Back button is
  // invisible until the operator thinks to look at the toolbar. (A saved
  // `?status=alarm` link, opened a week after the alarm cleared, is the case
  // that prompted this.) Derived here rather than asked of each caller, so
  // every list gets it: the table already knows whether filters are on and
  // already holds the way to clear them.
  //
  // A caller that passes `emptyType` is managing this state deliberately —
  // client-side-filtered tables do — so nothing here overrides it. Otherwise
  // the caller's empty copy describes a bare list ("No devices found"), which
  // is the wrong sentence for a narrowed one, and it is replaced rather than
  // preferred.
  const emptyIsFilterHidden = !hasRows && hasFilters && emptyType === undefined
  const effectiveEmptyType = emptyIsFilterHidden ? 'no-results' : emptyType
  const isSettledEmptyByFilter = effectiveEmptyType === 'no-results'
  const hasNoAnswerYet = Boolean(isPending) && !hasRows && !error
  const isUnsettled =
    Boolean(isLoading) ||
    hasNoAnswerYet ||
    Boolean(isFetching && !hasRows && !isSettledEmptyByFilter)

  // A failure with rows behind it is an advisory, not a wall.
  const showStaleNotice = Boolean(error) && hasRows
  // Inside a window-scroll L2 layout (mobile), the table flows its rows into the
  // document scroll so iOS 26 Safari composites them behind the bottom toolbar.
  // Overlays/wizards (no provider) and desktop keep the inner scroller.
  const windowScroll = useWindowScroll()
  const flowMode = isMobile && windowScroll

  // Auto-enable mobileTitle when mobilePrefixTitle is set
  const effectiveMobileTitle = mobileTitle || Boolean(mobilePrefixTitle)

  // Auto-default headerPadding to 'sm' when floating header is active
  const headerPadding =
    headerPaddingProp ?? (isMobile && effectiveMobileTitle ? 'sm' : 'md')

  // Compute filter counts when filterConfig is provided
  const { counts } = useFilterCounts({
    config: filterConfig ?? { filters: [] },
    data,
    serverCounts: serverFilterCounts,
  })

  // Floating header for compact mobile mode (mobileTitle set). Disabled in flow
  // mode — there the header renders as a normal in-flow block above the rows,
  // which flow into the document scroll.
  const floatingHeader = isMobile && effectiveMobileTitle && !flowMode

  // Element refs for scroll-linked header (state setters as callback refs)
  const [scrollContainerEl, setScrollContainerEl] =
    useState<HTMLDivElement | null>(null)
  const scrollContainerRef = useCallback((node: HTMLDivElement | null) => {
    setScrollContainerEl(node)
  }, [])
  const [headerEl, setHeaderEl] = useState<HTMLDivElement | null>(null)
  const headerRef = useCallback((node: HTMLDivElement | null) => {
    setHeaderEl(node)
  }, [])
  const [prefixEl, setPrefixEl] = useState<HTMLDivElement | null>(null)
  const prefixRef = useCallback((node: HTMLDivElement | null) => {
    setPrefixEl(node)
  }, [])

  const floatingHeaderHeight = useFloatingHeaderScroll({
    scrollContainer: scrollContainerEl,
    headerEl,
    prefixEl,
    enabled: floatingHeader,
    stickyPrefix,
    prefixMode,
  })

  // Render the declarative filter UI if filterConfig is provided
  const filterUI = useMemo(() => {
    if (!filterConfig || !filters || !onFiltersChange || !onClearFilters) {
      return null
    }

    return (
      <DataTableFilters
        config={filterConfig}
        filters={filters}
        onFilterChange={onFiltersChange}
        onClearFilters={onClearFilters}
        headerActions={headerActions}
        hasFilters={hasFilters}
        counts={counts}
        totalCount={totalCount}
        filteredCount={data.length}
        isLoading={isUnsettled}
        showLayoutToggle={showLayoutToggle}
        layout={layout}
        onLayoutChange={onLayoutChange}
        mobileTitle={effectiveMobileTitle}
        pagination={pagination}
        onPageChange={onPageChange}
        sorting={sorting}
        onSortChange={onSortChange}
        sortOptions={sortOptions}
      />
    )
  }, [
    filterConfig,
    filters,
    onFiltersChange,
    onClearFilters,
    hasFilters,
    counts,
    totalCount,
    data.length,
    isUnsettled,
    showLayoutToggle,
    layout,
    onLayoutChange,
    effectiveMobileTitle,
    pagination,
    onPageChange,
    headerActions,
    sorting,
    onSortChange,
    sortOptions,
  ])

  const effectiveHeaderContent = filterUI ?? headerContent
  const shouldShowHeader =
    showHeader ?? Boolean(effectiveHeaderContent || headerContent)

  const effectiveMode = selectionMode ?? (selectable ? 'multi' : undefined)

  const { toggleRow, isSelected } = useRowSelection({
    data,
    getRowId,
    mode: effectiveMode,
    selectedIds: controlledSelectedIds,
    onSelectionChange,
    selectedId,
    onSelectedIdChange,
  })

  const tableSorting: SortingState = sorting
    ? [{ id: sorting.sortBy, desc: sorting.sortOrder === 'desc' }]
    : []

  const table = useReactTable({
    data,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    columns: columns as any,
    getCoreRowModel: getCoreRowModel(),
    getRowId,
    manualSorting: true,
    enableSorting: true,
    state: { sorting: tableSorting },
    onSortingChange: updater => {
      const newSorting =
        typeof updater === 'function' ? updater(tableSorting) : updater
      if (newSorting.length === 0) {
        onSortChange?.(null)
      } else {
        const first = newSorting[0]
        if (first) {
          const newSort: SortConfig = {
            sortBy: first.id,
            sortOrder: first.desc ? 'desc' : 'asc',
          }
          onSortChange?.(newSort)
        }
      }
    },
  })

  const isCardGridMode = layout === 'card' && !isMobile

  // Stale rows still page — the pager acts on the rows on screen, and hiding it
  // on a failed refetch would strand the operator on whatever page they were on.
  const showPagination = !isUnsettled && hasRows && !isMobile

  // Stable component tree: wrapper → header → body → pagination
  // The wrapper type (Card/Box) and header are always the same elements,
  // preventing React from unmounting the filter/search UI during state transitions.
  const content = (
    <>
      {shouldShowHeader && effectiveHeaderContent && (
        <DataTableHeader
          ref={floatingHeader ? headerRef : undefined}
          variant={variant}
          padding={
            (mobileHeaderPrefix || mobilePrefixTitle) && isMobile
              ? 0
              : headerPadding
          }
          hideBorder={false}
          floatingHeader={floatingHeader}
        >
          {isMobile && (mobileHeaderPrefix || mobilePrefixTitle) && (
            <Box ref={prefixRef}>
              {mobileHeaderPrefix ?? (
                <Box px="sm" py="xs">
                  <Text fw={600} size="md">
                    {mobilePrefixTitle}
                  </Text>
                </Box>
              )}
            </Box>
          )}
          <Box
            p={
              (mobileHeaderPrefix || mobilePrefixTitle) && isMobile
                ? headerPadding
                : 0
            }
          >
            {effectiveHeaderContent}
          </Box>
        </DataTableHeader>
      )}
      {showStaleNotice && error && (
        <DataTableStaleNotice error={error} onRetry={onErrorRetry} />
      )}
      <DataTableBody
        data={data}
        columns={columns}
        getRowId={getRowId}
        table={table}
        isLoading={isUnsettled}
        error={error}
        variant={variant}
        isMobile={isMobile}
        isCardGridMode={isCardGridMode}
        floatingHeaderHeight={floatingHeaderHeight}
        scrollContainerRef={scrollContainerRef}
        flowScroll={flowMode}
        onErrorRetry={onErrorRetry}
        emptyMessage={
          emptyIsFilterHidden
            ? 'Filters are hiding every row. Clear them to see the full list.'
            : emptyMessage
        }
        emptyType={effectiveEmptyType}
        emptyTitle={emptyIsFilterHidden ? 'No matches' : emptyTitle}
        onEmptyRetry={onEmptyRetry}
        emptyActionLabel={
          emptyIsFilterHidden && onClearFilters
            ? 'Clear filters'
            : emptyActionLabel
        }
        onEmptyAction={
          emptyIsFilterHidden && onClearFilters ? onClearFilters : onEmptyAction
        }
        sorting={sorting}
        onSortChange={onSortChange}
        selectionMode={effectiveMode}
        selectable={selectable}
        selectedIds={controlledSelectedIds}
        onSelectionChange={onSelectionChange}
        isSelected={isSelected}
        toggleRow={toggleRow}
        actions={actions}
        onRowClick={onRowClick}
        renderCard={renderCard}
        infiniteScroll={infiniteScroll}
        activeRowId={activeRowId}
        density={density}
        narrow={narrow}
        pagination={pagination}
        onPageChange={onPageChange}
        cardOwnsControls={cardOwnsControls}
      />
      {showPagination && (
        <Box style={{ flexShrink: 0 }}>
          <DataTablePagination
            pagination={pagination}
            onPageChange={onPageChange}
            onPageSizeChange={onPageSizeChange}
            pageSizeOptions={pageSizeOptions}
          />
        </Box>
      )}
    </>
  )

  // Wrap based on variant - all variants expand to fill available space
  if (isMobile) {
    // Flow mode: normal block flow (no flex/min-height cap, no position:relative)
    // so rows extend down the document and the window scrolls — letting iOS 26
    // Safari composite them behind the bottom toolbar. Inner-scroll mode keeps the
    // bounded flex column (+ relative for the floating-header absolute zone).
    // Flow mode still grows into the page's spare height, so an empty table's
    // message centres in the space below the toolbar; rows only ever add to it.
    return (
      <Box
        style={
          flowMode
            ? { display: 'flex', flexDirection: 'column', flex: 1 }
            : {
                display: 'flex',
                flexDirection: 'column',
                flex: 1,
                minHeight: 0,
                ...(floatingHeader && { position: 'relative' as const }),
              }
        }
        className={className}
      >
        {content}
      </Box>
    )
  }

  if (variant === 'card') {
    return (
      <Card
        withBorder
        padding={0}
        style={{
          display: 'flex',
          flexDirection: 'column',
          flex: 1,
          minHeight: 0,
        }}
        className={className}
      >
        {content}
      </Card>
    )
  }

  if (variant === 'panel') {
    return (
      <Card
        style={{
          display: 'flex',
          flexDirection: 'column',
          flex: 1,
          minHeight: 0,
        }}
        className={className}
      >
        {content}
      </Card>
    )
  }

  return (
    <Box
      style={{
        display: 'flex',
        flexDirection: 'column',
        flex: 1,
        minHeight: 0,
      }}
      className={className}
    >
      {content}
    </Box>
  )
}
