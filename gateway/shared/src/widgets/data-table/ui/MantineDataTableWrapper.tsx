// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MantineDataTableWrapper Component
 *
 * Wraps mantine-datatable with our props interface for desktop view.
 */

import { DataTable as MantineDataTable } from 'mantine-datatable'
// The table brings its own stylesheet, so no app has to know it needs one.
// Without it mantine-datatable's always-mounted "No records" placeholder,
// which the stylesheet hides while there are rows, shows under every table.
import 'mantine-datatable/styles.css'
import { Button, Group, Radio } from '@mantine/core'
import type {
  DataTableColumn,
  SortConfig,
  RowAction,
} from '../domain/data-table.types'
import type { TableDensity } from '../domain/data-table.density.constants'
import { transformColumns } from './TransformColumns'
import { useIsTablet } from '../../../shared/hooks/useIsTablet'
import classes from './MantineDataTableWrapper.module.css'

interface MantineDataTableWrapperProps<T extends Record<string, unknown>> {
  data: T[]
  columns: DataTableColumn<T>[]
  getRowId: (row: T) => string
  sorting?: SortConfig | null | undefined
  onSortChange?: ((sort: SortConfig | null) => void) | undefined
  selectionMode?: 'single' | 'multi' | undefined
  selectable?: boolean | undefined
  selectedIds?: Set<string> | undefined
  onSelectionChange?: ((ids: Set<string>) => void) | undefined
  isSelected?: ((rowId: string) => boolean) | undefined
  toggleRow?: ((rowId: string) => void) | undefined
  actions?: RowAction<T>[] | undefined
  onRowClick?: ((row: T) => void) | undefined
  activeRowId?: string | null | undefined
  density?: TableDensity | undefined
  /** See `DataTableProps.narrow`. */
  narrow?: boolean | undefined
  /** Forwarded to mantine-datatable's ScrollArea viewport — the element that
   *  actually scrolls the rows. Lets the parent reset it on page changes. */
  scrollViewportRef?: React.RefObject<HTMLDivElement | null> | undefined
}

export function MantineDataTableWrapper<T extends Record<string, unknown>>({
  data,
  columns,
  getRowId,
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
  activeRowId,
  density,
  narrow,
  scrollViewportRef,
}: MantineDataTableWrapperProps<T>): React.ReactElement {
  const isTablet = useIsTablet()
  const mantineColumns = transformColumns(columns, isTablet, narrow === true)

  // Add actions column if actions are provided
  if (actions && actions.length > 0) {
    mantineColumns.push({
      accessor: '__actions__' as keyof T,
      title: 'Actions',
      width: 96,
      sortable: false,
      render: (record: T) => (
        <Group gap="xs">
          {actions.length > 0 &&
            actions.map(action => {
              if (action.hidden?.(record)) return null
              const isDisabled = action.disabled?.(record)
              const Icon = action.icon

              return (
                <Button
                  key={action.id}
                  variant={action.variant === 'danger' ? 'outline' : 'subtle'}
                  {...(action.variant === 'danger' && { color: 'red' })}
                  size="sm"
                  p="xs"
                  radius="xl"
                  onClick={e => {
                    e.stopPropagation()
                    action.onClick(record)
                  }}
                  {...(isDisabled && { disabled: true })}
                  title={action.label}
                  aria-label={action.label}
                >
                  <Icon size={16} />
                </Button>
              )
            })}
        </Group>
      ),
    })
  }

  // Single-select mode: prepend a radio button column and skip checkbox selection
  if (selectionMode === 'single') {
    mantineColumns.unshift({
      accessor: '__radio__' as keyof T,
      title: '',
      width: 48,
      sortable: false,
      render: (record: T) => {
        const rowId = getRowId(record)
        const checked = isSelected?.(rowId) ?? false
        return (
          <Radio
            checked={checked}
            onChange={() => toggleRow?.(rowId)}
            onClick={e => e.stopPropagation()}
            aria-label={`Select row ${rowId}`}
          />
        )
      },
    })
  }

  // Transform selectedIds Set to selectedRecords array (multi-select only)
  const selectedRecords =
    selectionMode !== 'single' && selectable && selectedIds
      ? data.filter(record => selectedIds.has(getRowId(record)))
      : undefined

  // Build sort props — always attach the handler so clicking headers works
  // even when no sort is active yet (sorting is null on initial page load)
  const sortProps = {
    ...(sorting && {
      sortStatus: {
        columnAccessor: sorting.sortBy as keyof T,
        direction: sorting.sortOrder as 'asc' | 'desc',
      },
    }),
    ...(onSortChange && {
      onSortStatusChange: (status: {
        columnAccessor: keyof T
        direction: 'asc' | 'desc'
      }) =>
        onSortChange({
          sortBy: status.columnAccessor as string,
          sortOrder: status.direction,
        }),
    }),
  }

  // Assemble all props — the conditional spread of sortProps prevents TS from
  // narrowing mantine-datatable's discriminated union, so we assert the result.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const tableProps: any = {
    records: data,
    columns: mantineColumns,
    idAccessor: (record: T) => getRowId(record),
    ...sortProps,
    selectedRecords: selectionMode !== 'single' ? selectedRecords : undefined,
    onSelectedRecordsChange:
      selectionMode !== 'single'
        ? (records: T[]) => {
            const ids = new Set(records.map(r => getRowId(r)))
            onSelectionChange?.(ids)
          }
        : undefined,
    onRowClick: onRowClick
      ? ({ record }: { record: T }) => onRowClick(record)
      : undefined,
    height: '100%',
    scrollViewportRef,
    highlightOnHover: !!onRowClick,
    withTableBorder: false,
    withColumnBorders: false,
    striped: true,
  }

  const densityClass =
    density === 'compact'
      ? classes['densityCompact']
      : density === 'comfortable'
        ? classes['densityComfortable']
        : undefined

  const wrapperEl = (
    <MantineDataTable
      {...tableProps}
      // Highlight active row when sidebar panel is open
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      rowStyle={(record: any) =>
        activeRowId && getRowId(record) === activeRowId
          ? { backgroundColor: 'var(--ct-color-row-selected)' }
          : undefined
      }
      styles={{
        root: {
          '--mantine-datatable-striped-color':
            'light-dark(var(--mantine-color-gray-1), var(--mantine-color-dark-6))',
        },
      }}
    />
  )

  if (densityClass) {
    return (
      <div className={densityClass} style={{ height: '100%' }}>
        {wrapperEl}
      </div>
    )
  }

  return wrapperEl
}
