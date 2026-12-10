// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable Component Exports
 *
 * Paginated data table with selection, actions, filtering, and responsive mobile view.
 */

// ========== Core Components ==========

export { DataTable } from './ui/DataTable'
export { DataTableHeader } from './ui/DataTableHeader'
export { DataTablePagination } from './ui/DataTablePagination'
export { DataTableMobile } from './ui/DataTableMobile'
export { DataTableMobileVirtual } from './ui/DataTableMobileVirtual'
export { DataTableCardGrid } from './ui/DataTableCardGrid'
export { MantineDataTableWrapper } from './ui/MantineDataTableWrapper'
export { DataCard } from './ui/DataCard'
export { MetricCell } from './ui/MetricCell'
export { DeviceListCard } from './ui/DeviceListCard'
export type { DeviceListCardProps } from './ui/DeviceListCard'
export { RecordCard } from './ui/RecordCard'
export type { RecordCardProps, RecordCardField } from './ui/RecordCard'

// ========== State Components ==========

export {
  DataTableLoading,
  DataTableError,
  DataTableEmpty,
  DataTableLoadingBody,
  DataTableErrorBody,
  DataTableEmptyBody,
} from './ui/states'

// ========== Hooks ==========

export { usePagination } from './data/usePagination.store'
export { useRowSelection } from './data/useRowSelection.store'
export { useTableFilters } from './data/useTableFilters.store'
export { useFilterCounts } from './data/useFilterCounts.queries'
export { useInfiniteScrollConfig } from './data/useInfiniteScrollConfig.store'
export { useDataTable } from './data/useDataTable.queries'
export type { DataTableQueryParams } from './data/useDataTable.queries'

// ========== Filter Components ==========

export { DataTableFilters } from './ui/filters/DataTableFilters'
export { DataTableFiltersMobile } from './ui/filters/DataTableFiltersMobile'
export { DataTableFiltersCompactMobile } from './ui/filters/DataTableFiltersCompactMobile'
export { FilterPanel } from './ui/filters/FilterPanel'
export {
  useCompactFilters,
  COMPACT_FILTERS_QUERY,
} from './ui/filters/use-compact-filters'

// ========== Types ==========

export type {
  DataTableProps,
  DataTableColumn,
  PaginationState,
  RowAction,
  SortConfig,
  SortOption,
  RenderCardContext,
  InfiniteScrollConfig,
} from './domain/data-table.types'

export type {
  FilterConfig,
  FilterDefinition,
  FilterType,
  FilterOption,
  FilterGroup,
  FilterCounts,
  FilterComponentProps,
  DataTableFiltersProps,
  FilterSelectionState,
  TextFilterDefinition,
  SelectFilterDefinition,
  ButtonGroupFilterDefinition,
  MultiSelectFilterDefinition,
  DateRangeFilterDefinition,
  SwitchFilterDefinition,
  DateRangeValue,
} from './domain/data-table.filter.types'

export type {
  Variant,
  DataTableLoadingBodyProps,
  DataTableErrorBodyProps,
  DataTableEmptyBodyProps,
  DataTableLoadingProps,
  DataTableErrorProps,
  DataTableEmptyProps,
} from './ui/states'

// ========== Density ==========

export type { TableDensity } from './domain/data-table.density.constants'
export {
  DEFAULT_DENSITY,
  DENSITY_VERTICAL_PADDING,
} from './domain/data-table.density.constants'

// ========== Utilities ==========

export { isFilterValueActive } from './domain/data-table.utils.rules'
