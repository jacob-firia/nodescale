// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableMobileVirtual Component
 *
 * Virtualized card-based mobile layout for DataTable with infinite scroll.
 * Uses TanStack Virtual for smooth scrolling through large datasets.
 */

import { useRef, useCallback, useEffect } from 'react'
import { flexRender, type Table } from '@tanstack/react-table'
import { useVirtualizer } from '@tanstack/react-virtual'
import {
  Box,
  Button,
  Card,
  Center,
  Checkbox,
  Divider,
  Radio,
  Group,
  Loader,
  Stack,
  Text,
} from '@mantine/core'

import type {
  DataTableColumn,
  InfiniteScrollConfig,
  RenderCardContext,
  RowAction,
} from '../domain/data-table.types'
import { onActivate } from '../../../shared/lib/keyboard'
import { throttle } from '../../../shared/lib/throttle'

const DEFAULT_CARD_HEIGHT = 120
const DEFAULT_LOAD_MORE_THRESHOLD = 200

interface DataTableMobileVirtualProps<T> {
  table: Table<T>
  columns: DataTableColumn<T>[]
  getRowId: (row: T) => string
  selectionMode?: 'single' | 'multi' | undefined
  selectable?: boolean | undefined
  isSelected: (rowId: string) => boolean
  toggleRow: (rowId: string) => void
  actions?: RowAction<T>[] | undefined
  onRowClick?: ((row: T) => void) | undefined
  /** Custom card renderer - replaces default column-based layout */
  renderCard?:
    | ((row: T, context: RenderCardContext) => React.ReactNode)
    | undefined
  /** Infinite scroll configuration */
  infiniteScroll: InfiniteScrollConfig
  /** See `DataTableProps.cardOwnsControls`. */
  cardOwnsControls?: boolean | undefined
}

function getColumnLabel<T>(
  column: DataTableColumn<T>,
  fallback: string
): string {
  if (column.cardLabel) return column.cardLabel
  const header = (column as { header?: unknown }).header
  if (typeof header === 'string') return header
  return fallback
}

function getColumnId<T>(column: DataTableColumn<T>): string | undefined {
  if ('id' in column && typeof column.id === 'string') return column.id
  if ('accessorKey' in column && typeof column.accessorKey === 'string')
    return column.accessorKey
  return undefined
}

export function DataTableMobileVirtual<T>({
  table,
  columns,
  getRowId,
  selectionMode,
  selectable,
  isSelected,
  toggleRow,
  actions,
  onRowClick,
  renderCard,
  infiniteScroll,
  cardOwnsControls,
}: DataTableMobileVirtualProps<T>): React.ReactElement {
  const containerRef = useRef<HTMLDivElement>(null)
  const pendingFetchRef = useRef(false)

  const rows = table.getRowModel().rows
  const cardColumns = columns.filter(col => col.showInCard !== false)

  const {
    onLoadMore,
    hasMore,
    isLoadingMore,
    estimatedCardHeight = DEFAULT_CARD_HEIGHT,
    loadMoreThreshold = DEFAULT_LOAD_MORE_THRESHOLD,
  } = infiniteScroll

  // Virtualization
  const rowVirtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => containerRef.current,
    estimateSize: () => estimatedCardHeight,
    overscan: 5,
  })

  // Infinite scroll detection with throttling to prevent excessive calls
  const handleScroll = useCallback(() => {
    if (
      !containerRef.current ||
      !hasMore ||
      isLoadingMore ||
      pendingFetchRef.current
    )
      return

    const { scrollTop, scrollHeight, clientHeight } = containerRef.current
    const distanceFromBottom = scrollHeight - scrollTop - clientHeight

    if (distanceFromBottom < loadMoreThreshold) {
      pendingFetchRef.current = true
      onLoadMore()
    }
  }, [hasMore, isLoadingMore, onLoadMore, loadMoreThreshold])

  // Reset pending flag when fetch completes
  useEffect(() => {
    if (!isLoadingMore) {
      pendingFetchRef.current = false
    }
  }, [isLoadingMore])

  // Throttled scroll listener
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const throttledScroll = throttle(handleScroll, 100)
    container.addEventListener('scroll', throttledScroll, { passive: true })
    return () => {
      container.removeEventListener('scroll', throttledScroll)
      throttledScroll.cancel()
    }
  }, [handleScroll])

  const virtualItems = rowVirtualizer.getVirtualItems()
  const totalSize = rowVirtualizer.getTotalSize()

  return (
    <Box
      ref={containerRef}
      style={{
        height: '100%',
        overflowY: 'auto',
      }}
    >
      <Box
        style={{
          height: totalSize,
          position: 'relative',
        }}
        p="sm"
      >
        {virtualItems.length > 0 &&
          virtualItems.map(virtualRow => {
            const row = rows[virtualRow.index]
            if (!row) return null

            const rowId = getRowId(row.original)
            const selected = isSelected(rowId)

            // Build context for custom renderCard
            const context: RenderCardContext = {
              isSelected: selected,
              onToggleSelect: () => toggleRow(rowId),
              rowId,
            }

            return (
              <Box
                key={row.id}
                data-index={virtualRow.index}
                ref={node => rowVirtualizer.measureElement(node)}
                style={{
                  position: 'absolute',
                  top: 0,
                  left: 0,
                  right: 0,
                  transform: `translateY(${virtualRow.start}px)`,
                  padding: 'var(--mantine-spacing-xs) 0',
                }}
              >
                <Card
                  shadow="sm"
                  withBorder
                  padding={renderCard ? 0 : 'md'}
                  style={{
                    outline: selected
                      ? '2px solid var(--mantine-color-blue-6)'
                      : undefined,
                    cursor: onRowClick ? 'pointer' : undefined,
                  }}
                  {...(onRowClick
                    ? cardOwnsControls
                      ? // See the same branch in DataTableMobile: a card that
                        // renders its own controls must not also be a button.
                        { onClick: () => onRowClick(row.original) }
                      : {
                          role: 'button' as const,
                          tabIndex: 0,
                          onKeyDown: onActivate(() =>
                            onRowClick(row.original)
                          ),
                          onClick: () => onRowClick(row.original),
                        }
                    : {})}
                >
                  {/* Custom card content */}
                  {renderCard ? (
                    renderCard(row.original, context)
                  ) : (
                    <>
                      {/* Selection control */}
                      {selectable && (
                        <>
                          <Group gap="xs" mb="xs" pb="xs">
                            {selectionMode === 'single' ? (
                              <Radio
                                size="md"
                                checked={selected}
                                onChange={() => toggleRow(rowId)}
                                onClick={e => e.stopPropagation()}
                                aria-label={`Select row ${rowId}`}
                              />
                            ) : (
                              <Checkbox
                                size="md"
                                checked={selected}
                                onChange={e => {
                                  e.stopPropagation()
                                  toggleRow(rowId)
                                }}
                                onClick={e => e.stopPropagation()}
                              />
                            )}
                            <Text size="sm" c="dimmed">
                              Select
                            </Text>
                          </Group>
                          <Divider mb="xs" />
                        </>
                      )}

                      {/* Card content */}
                      <Stack gap="xs">
                        {cardColumns.length > 0 &&
                          cardColumns.map(column => {
                            const columnId = getColumnId(column)
                            const cell = row
                              .getVisibleCells()
                              .find(c => c.column.id === columnId)

                            if (!cell) return null

                            const label = getColumnLabel(column, cell.column.id)

                            if (column.cardCell) {
                              return (
                                <Group
                                  key={cell.id}
                                  justify="space-between"
                                  align="flex-start"
                                  py="xs"
                                >
                                  <Text size="sm" c="dimmed">
                                    {label}
                                  </Text>
                                  {/* div: cell renderers may contain block
                                      elements like Badge — invalid inside
                                      the default <p> */}
                                  <Text component="div" ta="right">
                                    {column.cardCell(row.original)}
                                  </Text>
                                </Group>
                              )
                            }

                            return (
                              <Group
                                key={cell.id}
                                justify="space-between"
                                align="flex-start"
                                py="xs"
                              >
                                <Text size="sm" c="dimmed">
                                  {label}
                                </Text>
                                {/* div: cell renderers may contain block
                                    elements like Badge — invalid inside the
                                    default <p> (and inside a span) */}
                                <Text component="div" ta="right">
                                  {flexRender(
                                    cell.column.columnDef.cell,
                                    cell.getContext()
                                  )}
                                </Text>
                              </Group>
                            )
                          })}
                      </Stack>

                      {/* Actions */}
                      {actions && actions.length > 0 && (
                        <>
                          <Divider mt="sm" mb="sm" />
                          <Group justify="flex-end" gap="xs">
                            {actions.length > 0 &&
                              actions.map(action => {
                                if (action.hidden?.(row.original)) return null
                                const isDisabled = action.disabled?.(
                                  row.original
                                )
                                const Icon = action.icon

                                return (
                                  <Button
                                    key={action.id}
                                    variant={
                                      action.variant === 'danger'
                                        ? 'outline'
                                        : 'subtle'
                                    }
                                    {...(action.variant === 'danger' && {
                                      color: 'red',
                                    })}
                                    size="md"
                                    onClick={e => {
                                      e.stopPropagation()
                                      action.onClick(row.original)
                                    }}
                                    {...(isDisabled && { disabled: true })}
                                    title={action.label}
                                    leftSection={<Icon size={18} />}
                                  >
                                    <Text visibleFrom="xs">{action.label}</Text>
                                  </Button>
                                )
                              })}
                          </Group>
                        </>
                      )}
                    </>
                  )}
                </Card>
              </Box>
            )
          })}
      </Box>

      {/* Loading indicator */}
      {isLoadingMore && (
        <Center py="md">
          <Loader size="sm" />
        </Center>
      )}

      {/* End of list indicator */}
      {!hasMore && rows.length > 0 && (
        <Center py="md">
          <Text size="sm" c="dimmed">
            End of list
          </Text>
        </Center>
      )}
    </Box>
  )
}
