// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableMobile Component
 *
 * Card-based mobile layout for DataTable.
 */

import { flexRender, type Table } from '@tanstack/react-table'
import {
  Button,
  Card,
  Checkbox,
  Radio,
  Text,
  Stack,
  Group,
  Divider,
} from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import type {
  DataTableColumn,
  RowAction,
  PaginationState,
  RenderCardContext,
} from '../domain/data-table.types'
import { onActivate } from '../../../shared/lib/keyboard'
import interactiveStyles from '../../../shared/styles/interactive.module.css'

interface DataTableMobileProps<T> {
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
  pagination?: PaginationState | undefined
  onPageChange?: ((page: number) => void) | undefined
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

export function DataTableMobile<T>({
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
  pagination,
  onPageChange,
  cardOwnsControls,
}: DataTableMobileProps<T>): React.ReactElement {
  const rows = table.getRowModel().rows
  const cardColumns = columns.filter(col => col.showInCard !== false)

  const page = pagination?.page ?? 1
  const totalPages = pagination?.totalPages ?? 1
  const showPagination = totalPages > 1 && onPageChange

  return (
    <Stack gap="sm" p="sm">
      {rows.length > 0 &&
        rows.map(row => {
          const rowId = getRowId(row.original)
          const selected = isSelected(rowId)

          // Build context for custom renderCard
          const context: RenderCardContext = {
            isSelected: selected,
            onToggleSelect: () => toggleRow(rowId),
            rowId,
          }

          return (
            <Card
              key={row.id}
              shadow="sm"
              withBorder
              padding={renderCard ? 0 : 'md'}
              {...(onRowClick && {
                className: interactiveStyles['interactiveCard'],
              })}
              style={{
                outline: selected
                  ? '2px solid var(--mantine-color-blue-6)'
                  : undefined,
              }}
              {...(onRowClick
                ? cardOwnsControls
                  ? // A card that renders its own controls cannot also be a
                    // button: a real <button> inside a `role="button"` is
                    // nested interactive content (axe `nested-interactive`),
                    // and the row's name — computed from its subtree, since it
                    // has none of its own — swallows the control's label, so AT
                    // announces the same name twice. Keep the tap affordance,
                    // drop the widget semantics, and let the card expose its own
                    // named control for keyboard users (see DeviceListCard's
                    // `onNameActivate`).
                    { onClick: () => onRowClick(row.original) }
                  : {
                      role: 'button' as const,
                      tabIndex: 0,
                      onKeyDown: onActivate(() => onRowClick(row.original)),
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
                            {/* div root: cell renderers return block
                                elements (badges, groups), invalid in <p> */}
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
                          {/* div root: cell renderers return block
                              elements (badges, groups), invalid in <p> */}
                          <Text component="div" ta="right">
                            {flexRender(
                              cell.column.columnDef.cell,
                              cell.getContext()
                            )}
                          </Text>
                        </Group>
                      )
                    })}

                  {/* Actions */}
                  {actions && actions.length > 0 && (
                    <>
                      <Divider mt="sm" mb="sm" />
                      <Group justify="flex-end" gap="xs">
                        {actions.length > 0 &&
                          actions.map(action => {
                            if (action.hidden?.(row.original)) return null
                            const isDisabled = action.disabled?.(row.original)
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
          )
        })}

      {/* Pagination controls at bottom */}
      {showPagination && (
        <Stack gap="xs" align="center">
          <Text size="sm" c="dimmed">
            Page {page} of {totalPages}
          </Text>
          <Group gap="sm" grow w="100%">
            <Button
              variant="adaptive"
              leftSection={<IconChevronLeft size={16} />}
              onClick={() => onPageChange(page - 1)}
              disabled={page <= 1}
            >
              Previous
            </Button>
            <Button
              variant="adaptive"
              rightSection={<IconChevronRight size={16} />}
              onClick={() => onPageChange(page + 1)}
              disabled={page >= totalPages}
            >
              Next
            </Button>
          </Group>
        </Stack>
      )}
    </Stack>
  )
}
