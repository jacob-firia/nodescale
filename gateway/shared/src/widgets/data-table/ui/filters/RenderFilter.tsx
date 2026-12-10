// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Shared filter rendering utility
 *
 * Renders a single filter based on its definition.
 * Used by both desktop and mobile filter layouts.
 */

import type {
  FilterDefinition,
  FilterCounts,
  TextFilterDefinition,
  SelectFilterDefinition,
  ButtonGroupFilterDefinition,
  MultiSelectFilterDefinition,
  DateRangeFilterDefinition,
  DateRangeValue,
  SwitchFilterDefinition,
} from '../../domain/data-table.filter.types'
import {
  TextFilter,
  SelectFilter,
  ButtonGroupFilter,
  MultiSelectFilter,
  DateRangeFilter,
  SwitchFilter,
} from './components'

interface RenderFilterOptions<TFilter extends object> {
  /** Filter definition */
  definition: FilterDefinition
  /** Current filter values */
  filters: TFilter
  /** Callback when filter value changes */
  onFilterChange: (updates: Partial<TFilter>) => void
  /** Counts for filter options */
  counts: FilterCounts
  /** Total data count (unfiltered) */
  totalCount: number | undefined
  /** Whether data is loading */
  isLoading: boolean
  /** Whether in mobile mode */
  isMobile: boolean
}

/**
 * Renders a single filter component based on its type definition.
 *
 * @example
 * ```tsx
 * {filters.map(def => renderFilter({
 *   definition: def,
 *   filters,
 *   onFilterChange,
 *   counts,
 *   totalCount,
 *   isLoading,
 *   isMobile: false,
 * }))}
 * ```
 */
export function renderFilter<TFilter extends object>({
  definition: def,
  filters,
  onFilterChange,
  counts,
  totalCount,
  isLoading,
  isMobile,
}: RenderFilterOptions<TFilter>): React.ReactNode {
  const value = filters[def.key as keyof TFilter]
  const filterCounts = counts[def.key]

  const handleChange = (newValue: unknown) => {
    onFilterChange({ [def.key]: newValue } as Partial<TFilter>)
  }

  switch (def.type) {
    case 'text':
      return (
        <TextFilter
          key={def.key}
          value={value as string | undefined}
          onChange={handleChange}
          definition={def as TextFilterDefinition}
          isLoading={isLoading}
          isMobile={isMobile}
        />
      )

    case 'select':
      return (
        <SelectFilter
          key={def.key}
          value={value}
          onChange={handleChange}
          definition={def as SelectFilterDefinition}
          counts={filterCounts}
          totalCount={totalCount}
          isMobile={isMobile}
        />
      )

    case 'button-group':
      return (
        <ButtonGroupFilter
          key={def.key}
          value={value}
          onChange={handleChange}
          definition={def as ButtonGroupFilterDefinition}
          counts={filterCounts}
          totalCount={totalCount}
          isMobile={isMobile}
        />
      )

    case 'multi-select':
      return (
        <MultiSelectFilter
          key={def.key}
          value={value as string[] | undefined}
          onChange={handleChange}
          definition={def as MultiSelectFilterDefinition}
          counts={filterCounts}
          totalCount={totalCount}
          isMobile={isMobile}
        />
      )

    case 'date-range':
      return (
        <DateRangeFilter
          key={def.key}
          value={value as DateRangeValue | undefined}
          onChange={handleChange}
          definition={def as DateRangeFilterDefinition}
          isMobile={isMobile}
        />
      )

    case 'switch':
      return (
        <SwitchFilter
          key={def.key}
          value={value as boolean | undefined}
          onChange={handleChange}
          definition={def as SwitchFilterDefinition}
          counts={filterCounts}
          isLoading={isLoading}
        />
      )

    default:
      return null
  }
}
