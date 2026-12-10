// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableBody Component
 *
 * Renders the appropriate body content based on the current state:
 * loading → data (card grid / mobile / desktop table) → error → empty.
 *
 * Data outranks error deliberately — see the comment on the `data.length === 0`
 * branch. `isLoading` here means "no trustworthy answer yet", which DataTable
 * derives from both the first load and an in-flight refetch that holds no rows.
 *
 * A component of its own so DataTable stays focused on composing the stable
 * tree (wrapper → header → body → pagination).
 */

import { useRef, useEffect, useCallback } from 'react'
import type { Table } from '@tanstack/react-table'
import { Box } from '@mantine/core'

import type {
  DataTableColumn,
  RowAction,
  SortConfig,
  InfiniteScrollConfig,
  PaginationState,
  RenderCardContext,
} from '../domain/data-table.types'
import type { TableDensity } from '../domain/data-table.density.constants'
import { DataTableMobile } from './DataTableMobile'
import { DataTableMobileVirtual } from './DataTableMobileVirtual'
import { DataTableCardGrid } from './DataTableCardGrid'
import { MantineDataTableWrapper } from './MantineDataTableWrapper'
import {
  DataTableLoadingBody,
  DataTableErrorBody,
  DataTableEmptyBody,
} from './states'

type Variant = 'card' | 'panel' | 'plain'

export interface DataTableBodyProps<T extends Record<string, unknown>> {
  data: T[]
  columns: DataTableColumn<T>[]
  getRowId: (row: T) => string
  table: Table<T>
  isLoading?: boolean | undefined
  error?: Error | null | undefined
  variant: Variant
  isMobile: boolean
  isCardGridMode: boolean
  // Error/empty state props
  onErrorRetry?: (() => void) | undefined
  emptyMessage?: React.ReactNode | undefined
  emptyType?: 'no-data' | 'no-results' | undefined
  emptyTitle?: string | undefined
  onEmptyRetry?: (() => void) | undefined
  emptyActionLabel?: string | undefined
  onEmptyAction?: (() => void) | undefined
  // Data view props
  sorting?: SortConfig | null | undefined
  onSortChange?: ((sort: SortConfig | null) => void) | undefined
  selectionMode?: 'single' | 'multi' | undefined
  selectable?: boolean | undefined
  selectedIds?: Set<string> | undefined
  onSelectionChange?: ((ids: Set<string>) => void) | undefined
  isSelected: (id: string) => boolean
  toggleRow: (id: string) => void
  actions?: RowAction<T>[] | undefined
  onRowClick?: ((row: T) => void) | undefined
  renderCard?:
    | ((row: T, context: RenderCardContext) => React.ReactNode)
    | undefined
  infiniteScroll?: InfiniteScrollConfig | undefined
  activeRowId?: string | null | undefined
  density?: TableDensity | undefined
  /** See `DataTableProps.narrow`. */
  narrow?: boolean | undefined
  pagination?: PaginationState | undefined
  onPageChange?: ((page: number) => void) | undefined
  /** See `DataTableProps.cardOwnsControls`. */
  cardOwnsControls?: boolean | undefined
  floatingHeaderHeight?: number | undefined
  scrollContainerRef?: ((node: HTMLDivElement | null) => void) | undefined
  /** When true (mobile window-scroll), rows flow into the document scroll with
   *  no inner scroller, so iOS 26 Safari composites them behind the toolbar. */
  flowScroll?: boolean | undefined
}

export function DataTableBody<T extends Record<string, unknown>>({
  data,
  columns,
  getRowId,
  table,
  isLoading,
  error,
  variant,
  isMobile,
  isCardGridMode,
  onErrorRetry,
  emptyMessage,
  emptyType,
  emptyTitle,
  onEmptyRetry,
  emptyActionLabel,
  onEmptyAction,
  sorting,
  onSortChange,
  selectionMode,
  selectable,
  selectedIds,
  onSelectionChange,
  isSelected,
  toggleRow,
  actions,
  onRowClick,
  renderCard,
  infiniteScroll,
  activeRowId,
  density,
  narrow,
  pagination,
  onPageChange,
  cardOwnsControls,
  floatingHeaderHeight,
  scrollContainerRef: externalRef,
  flowScroll,
}: DataTableBodyProps<T>): React.ReactElement {
  const internalRef = useRef<HTMLDivElement | null>(null)

  // Merge internal ref (for scrollTo) with external callback ref (for scroll direction)
  const mergedRef = useCallback(
    (node: HTMLDivElement | null) => {
      internalRef.current = node
      externalRef?.(node)
    },
    [externalRef]
  )

  // Scroll to top when the page changes. In flow mode the window is the
  // scroller; otherwise it's the inner card-list container.
  useEffect(() => {
    if (pagination?.page) {
      if (flowScroll) window.scrollTo({ top: 0 })
      else internalRef.current?.scrollTo({ top: 0 })
    }
  }, [pagination?.page, flowScroll])

  // Desktop counterpart to the effect above. Two layouts exist and each puts
  // the scroll somewhere different:
  //
  //  - Bounded layouts (FullBleedLayout pages like /assets): an ancestor caps
  //    the table's height, so the element that owns the scroll is inside —
  //    mantine-datatable's ScrollArea viewport in table mode, the card grid's
  //    inner Box in card-grid mode (both captured by desktopScrollerRef).
  //    scrollIntoView on the wrapper is a no-op there (the wrapper is already
  //    fully visible), so that scroller's own scrollTop must be reset.
  //  - Flow layouts: the table grows to full height and the section layout
  //    above owns the scroll. Anchoring on the table wrapper lets the browser
  //    resolve whichever ancestor actually scrolls.
  //
  // Both resets run; whichever one has a scrollable target takes effect, so a
  // page change lands on the first row of the new page rather than leaving the
  // reader parked at the bottom.
  //
  // Skips the initial run so loading a page does not yank past whatever sits
  // above the table (toolbars, stat strips, charts); only a real page or
  // page-size change scrolls. Mobile is excluded: it has its own reset above.
  const desktopAnchorRef = useRef<HTMLDivElement | null>(null)
  const desktopScrollerRef = useRef<HTMLDivElement | null>(null)
  const lastPageKey = useRef<string | null>(null)
  useEffect(() => {
    if (isMobile || !pagination) return
    const key = `${pagination.page}:${pagination.pageSize}`
    const previous = lastPageKey.current
    lastPageKey.current = key
    if (previous === null || previous === key) return
    desktopScrollerRef.current?.scrollTo({ top: 0 })
    desktopAnchorRef.current?.scrollIntoView({
      block: 'start',
      inline: 'nearest',
    })
  }, [isMobile, pagination?.page, pagination?.pageSize])

  if (isLoading) {
    return (
      <Box
        style={
          floatingHeaderHeight != null
            ? { paddingTop: floatingHeaderHeight }
            : undefined
        }
      >
        <DataTableLoadingBody columnCount={columns.length} />
      </Box>
    )
  }

  // Rows already in hand outrank a failed refetch. On a lossy gateway link a
  // background poll can fail while the cache still holds a good fleet, and
  // blanking the table there destroys information the operator needs. When
  // rows exist, DataTable surfaces the failure as a non-blocking notice above
  // them instead; the blocking error body below is for having nothing to show.
  if (data.length === 0) {
    if (error) {
      return (
        <Box
          style={
            floatingHeaderHeight != null
              ? { paddingTop: floatingHeaderHeight }
              : undefined
          }
        >
          <DataTableErrorBody
            error={error}
            variant={variant}
            onRetry={onErrorRetry}
          />
        </Box>
      )
    }

    // The empty state fills the table's own surface: inside a card the card's
    // border is the only one, and on a phone it sits on the page. A box of
    // its own drew a second border inset inside the card, and on a phone a
    // white panel narrower than the toolbar above it.
    return (
      <Box
        style={{
          flex: 1,
          minHeight: 0,
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column',
          ...(floatingHeaderHeight != null && {
            marginTop: floatingHeaderHeight,
          }),
        }}
      >
        <DataTableEmptyBody
          message={emptyMessage}
          type={emptyType}
          title={emptyTitle}
          onRetry={onEmptyRetry}
          actionLabel={emptyActionLabel}
          onAction={onEmptyAction}
          variant={variant}
        />
      </Box>
    )
  }

  if (isCardGridMode) {
    return (
      <Box style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
        <Box
          ref={desktopScrollerRef}
          style={{
            height: '100%',
            overflowY: 'auto',
            overscrollBehavior: 'contain',
          }}
        >
          <DataTableCardGrid
            data={data}
            getRowId={getRowId}
            renderCard={renderCard}
            onRowClick={onRowClick}
            emptyMessage={emptyMessage}
          />
        </Box>
      </Box>
    )
  }

  if (isMobile) {
    // Window-scroll (flow mode): rows flow into the document so iOS 26 Safari
    // composites them behind the bottom toolbar. No inner scroller — the header
    // (filters/prefix) renders as a normal in-flow block above these rows.
    if (flowScroll && !infiniteScroll?.enabled) {
      return (
        <DataTableMobile
          table={table}
          columns={columns}
          getRowId={getRowId}
          selectionMode={selectionMode}
          selectable={selectable}
          isSelected={isSelected}
          toggleRow={toggleRow}
          actions={actions}
          onRowClick={onRowClick}
          renderCard={renderCard}
          pagination={pagination}
          onPageChange={onPageChange}
          cardOwnsControls={cardOwnsControls}
        />
      )
    }

    // Floating header: absolute-positioned scroll zone so the scrollbar
    // starts at the header's bottom edge (hook manages `top` dynamically).
    if (floatingHeaderHeight != null && !infiniteScroll?.enabled) {
      return (
        <Box
          ref={mergedRef}
          style={{
            position: 'absolute',
            bottom: 0,
            left: 0,
            right: 0,
            overflowY: 'auto',
            overscrollBehavior: 'contain',
          }}
        >
          <DataTableMobile
            table={table}
            columns={columns}
            getRowId={getRowId}
            selectionMode={selectionMode}
            selectable={selectable}
            isSelected={isSelected}
            toggleRow={toggleRow}
            actions={actions}
            onRowClick={onRowClick}
            renderCard={renderCard}
            pagination={pagination}
            onPageChange={onPageChange}
            cardOwnsControls={cardOwnsControls}
          />
        </Box>
      )
    }

    return (
      <Box style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
        {infiniteScroll?.enabled ? (
          <DataTableMobileVirtual
            table={table}
            columns={columns}
            getRowId={getRowId}
            selectionMode={selectionMode}
            selectable={selectable}
            isSelected={isSelected}
            toggleRow={toggleRow}
            actions={actions}
            onRowClick={onRowClick}
            renderCard={renderCard}
            infiniteScroll={infiniteScroll}
            cardOwnsControls={cardOwnsControls}
          />
        ) : (
          <Box
            ref={mergedRef}
            style={{
              height: '100%',
              overflowY: 'auto',
              overscrollBehavior: 'contain',
            }}
          >
            <DataTableMobile
              table={table}
              columns={columns}
              getRowId={getRowId}
              selectionMode={selectionMode}
              selectable={selectable}
              isSelected={isSelected}
              toggleRow={toggleRow}
              actions={actions}
              onRowClick={onRowClick}
              renderCard={renderCard}
              pagination={pagination}
              onPageChange={onPageChange}
              cardOwnsControls={cardOwnsControls}
            />
          </Box>
        )}
      </Box>
    )
  }

  // Desktop table view
  return (
    <Box
      ref={desktopAnchorRef}
      style={{
        flex: 1,
        minHeight: 0,
        borderLeft: '1px solid var(--mantine-color-default-border)',
        borderRight: '1px solid var(--mantine-color-default-border)',
        borderRadius: 'var(--mantine-radius-default)',
        overflow: 'hidden',
      }}
    >
      <Box
        style={{
          height: '100%',
          overflowY: 'auto',
          overscrollBehavior: 'contain',
        }}
      >
        <MantineDataTableWrapper
          scrollViewportRef={desktopScrollerRef}
          data={data}
          columns={columns}
          getRowId={getRowId}
          sorting={sorting}
          onSortChange={onSortChange}
          selectionMode={selectionMode}
          selectable={selectable}
          selectedIds={selectedIds}
          onSelectionChange={onSelectionChange}
          isSelected={isSelected}
          toggleRow={toggleRow}
          actions={actions}
          onRowClick={onRowClick}
          activeRowId={activeRowId}
          density={density}
          narrow={narrow}
        />
      </Box>
    </Box>
  )
}
