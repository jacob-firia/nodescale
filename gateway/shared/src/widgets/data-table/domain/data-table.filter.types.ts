// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable Filter Type Definitions
 *
 * Types for the declarative filter configuration system.
 * Supports text search, select dropdowns, button groups, and more.
 */

/** Cross-page selection state passed from DataTable into the filter toolbar. */
export interface FilterSelectionState {
  isAllSelected: boolean
  isPartiallySelected: boolean
  selectedCount: number
  onToggleAll: () => void
}

/**
 * Supported filter types
 */
export type FilterType =
  | 'text'
  | 'select'
  | 'button-group'
  | 'multi-select'
  | 'date-range'
  | 'switch'

/**
 * Base properties shared by all filter definitions
 */
interface FilterDefinitionBase {
  /** Unique key matching the filter object property */
  key: string
  /** Display label for the filter */
  label: string
  /** URL parameter name (defaults to key) */
  urlParam?: string
  /** Default value when no URL param is present. Filters at their default are not counted as "active". */
  defaultValue?: unknown
}

/**
 * Text input filter with optional debounce
 */
export interface TextFilterDefinition extends FilterDefinitionBase {
  type: 'text'
  /** Placeholder text for the input */
  placeholder?: string
  /** Debounce delay in milliseconds (default: 300) */
  debounceMs?: number
  /** Maximum character length */
  maxLength?: number
}

/**
 * Option for select and button-group filters
 */
export interface FilterOption<TValue = unknown> {
  /** Value when this option is selected */
  value: TValue
  /** Display label */
  label: string
  /** Badge color for button groups (Mantine color) */
  color?: string
}

/**
 * Select dropdown filter
 */
export interface SelectFilterDefinition<
  TValue = unknown,
> extends FilterDefinitionBase {
  type: 'select'
  /** Available options */
  options: FilterOption<TValue>[]
  /** Show count badges in options */
  showCounts?: boolean
  /** Field name to count on (for computing counts from data) */
  countField?: string
  /** Width of the select input */
  width?: number | string
}

/**
 * Button group filter (segmented control style)
 */
export interface ButtonGroupFilterDefinition<
  TValue = unknown,
> extends FilterDefinitionBase {
  type: 'button-group'
  /** Available options */
  options: FilterOption<TValue>[]
  /** Show count badges next to labels */
  showCounts?: boolean
  /** Field name to count on (for computing counts from data) */
  countField?: string
}

/**
 * Multi-select dropdown filter
 * Allows selecting multiple values from a dropdown
 */
export interface MultiSelectFilterDefinition<
  TValue = string,
> extends FilterDefinitionBase {
  type: 'multi-select'
  /** Available options */
  options: FilterOption<TValue>[]
  /** Show count badges in options */
  showCounts?: boolean
  /** Field name to count on (for computing counts from data) */
  countField?: string
  /** Width of the multi-select input */
  width?: number | string
  /** Placeholder text */
  placeholder?: string
}

/**
 * Date range value type.
 *
 * `start` and `end` are `YYYY-MM-DD` strings denoting **site-timezone
 * calendar days** (inclusive on both ends). A row whose `Timestamp`
 * falls on the start or end site-calendar day is included in the filter.
 *
 * The carrier convention at the Mantine picker boundary (browser-local
 * midnight `Date` objects) is handled by `calendarDayToInputDate` /
 * `inputDateToCalendarDay` in `timestamp.ts`; consumers of this type
 * should not interpret `start`/`end` relative to the browser zone.
 */
export interface DateRangeValue {
  /** Start of the range — a site-timezone calendar day in YYYY-MM-DD format (inclusive). */
  start: string | null
  /** End of the range — a site-timezone calendar day in YYYY-MM-DD format (inclusive). */
  end: string | null
}

/**
 * Date range filter for filtering by date ranges
 */
export interface DateRangeFilterDefinition extends FilterDefinitionBase {
  type: 'date-range'
  /** Minimum selectable date (YYYY-MM-DD) */
  minDate?: string
  /** Maximum selectable date (YYYY-MM-DD) */
  maxDate?: string
  /** Placeholder text */
  placeholder?: string
  /** Allow clearing the selection (default: true) */
  clearable?: boolean
  /** Width of the date picker input */
  width?: number | string
}

/**
 * Switch (boolean toggle) filter
 * Used for on/off filters like "Faulted Only"
 */
export interface SwitchFilterDefinition extends FilterDefinitionBase {
  type: 'switch'
  /** Color for the switch and count badge (Mantine color) */
  color?: string
  /** Show count badge next to label */
  showCounts?: boolean
  /** Field name to count on (for computing counts from data) */
  countField?: string
}

/**
 * Union type for all filter definitions
 */
export type FilterDefinition =
  | TextFilterDefinition
  | SelectFilterDefinition
  | ButtonGroupFilterDefinition
  | MultiSelectFilterDefinition
  | DateRangeFilterDefinition
  | SwitchFilterDefinition

/**
 * Group definition for mobile accordion layout
 */
export interface FilterGroup {
  /** Unique group identifier */
  id: string
  /** Display label for the accordion header */
  label: string
  /** Filter keys to include in this group */
  filterKeys: string[]
}

/**
 * Complete filter configuration for a DataTable
 *
 * @template TFilter - The filter object type (e.g., NodeFilters)
 *
 * @example
 * const config: FilterConfig<NodeFilters> = {
 *   filters: [
 *     { key: 'search', type: 'text', placeholder: 'Search...' },
 *     { key: 'online', type: 'button-group', options: [...] },
 *   ],
 *   groups: [
 *     { id: 'connection', label: 'Connection', filterKeys: ['online'] },
 *   ],
 *   showResultCount: true,
 * }
 */
export interface FilterConfig<TFilter extends object = object> {
  /** Filter definitions */
  filters: FilterDefinition[]
  /** Groups for mobile accordion layout */
  groups?: FilterGroup[]
  /** Show "X of Y items" result count */
  showResultCount?: boolean
  /** Draw the desktop toolbar's Clear Filters button while a filter is set
   *  (the default). A table whose filters are all selects showing their value
   *  turns it off: choosing a value is how it is reset. */
  showClearFilters?: boolean
  /** Custom result count formatter */
  resultCountFormat?: (filtered: number, total: number) => string
  /** Placeholder type hint for filter type inference */
  _filterType?: TFilter
}

/**
 * Filter counts organized by filter key and option value
 *
 * @example
 * {
 *   online: { true: 5, false: 3 },
 *   nodeStatus: { normal: 4, alarm: 2, acknowledged: 1 }
 * }
 */
export type FilterCounts = Record<string, Record<string, number>>

/**
 * Props for individual filter components
 */
export interface FilterComponentProps<TValue = unknown> {
  /** Current filter value */
  value: TValue
  /** Callback when value changes */
  onChange: (value: TValue) => void
  /** Filter definition */
  definition: FilterDefinition
  /** Counts for each option value */
  counts?: Record<string, number>
  /** Total count (for 'All' option) */
  totalCount?: number
  /** Whether data is loading */
  isLoading?: boolean
  /** Whether this is mobile view */
  isMobile?: boolean
}

/**
 * Props for the main DataTableFilters component
 */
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
  /** Precomputed filter option counts */
  counts: FilterCounts
  /** Total count (unfiltered) */
  totalCount?: number
  /** Filtered count (after filters applied) */
  filteredCount?: number
  /** Whether data is loading */
  isLoading?: boolean
  /** Show layout toggle buttons */
  showLayoutToggle?: boolean
  /** Current layout mode */
  layout?: 'table' | 'card'
  /** Callback when layout changes */
  onLayoutChange?: (layout: 'table' | 'card') => void
}
