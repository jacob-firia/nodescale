// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ButtonGroupFilter Component
 *
 * Segmented control filter for mutually exclusive options.
 */

import { SegmentedControl } from '@mantine/core'
import type { ButtonGroupFilterDefinition } from '../../../domain/data-table.filter.types'

export interface ButtonGroupFilterProps {
  /** Current filter value */
  value: unknown
  /** Callback when value changes */
  onChange: (value: unknown) => void
  /** Filter definition */
  definition: ButtonGroupFilterDefinition
  /** Counts for each option value */
  counts?: Record<string, number> | undefined
  /** Total count (for 'All' option) */
  totalCount?: number | undefined
  /** Whether this is mobile view */
  isMobile?: boolean | undefined
}

/** Sentinel value for "All" option (undefined/null) in SegmentedControl */
const ALL_VALUE = '__all__'

/**
 * Convert filter value to SegmentedControl string value.
 * SegmentedControl requires string values, so we convert:
 * - undefined/null → '__all__'
 * - other values → String(value)
 */
function toSegmentValue(value: unknown): string {
  if (value === undefined || value === null) {
    return ALL_VALUE
  }
  return String(value)
}

/**
 * Convert SegmentedControl string value back to filter value.
 * Looks up the original value from the options definition.
 */
function fromSegmentValue(
  segmentValue: string,
  options: ButtonGroupFilterDefinition['options']
): unknown {
  if (segmentValue === ALL_VALUE) {
    return undefined
  }
  // Find the option and return its original value
  const option = options.find(opt => String(opt.value) === segmentValue)
  return option?.value
}

/**
 * Segmented control filter for mutually exclusive options.
 * Counts are displayed in parentheses after the label.
 */
export function ButtonGroupFilter({
  value,
  onChange,
  definition,
  counts,
  totalCount,
  isMobile = false,
}: ButtonGroupFilterProps) {
  // Build SegmentedControl data with counts in labels
  const data = definition.options.map(option => {
    const optionValue = option.value
    const isAllOption = optionValue === undefined || optionValue === null
    const segmentValue = toSegmentValue(optionValue)

    // Determine count to display
    let count: number | undefined
    if (definition.showCounts) {
      if (isAllOption && totalCount !== undefined) {
        count = totalCount
      } else if (!isAllOption && counts) {
        count = counts[String(optionValue)] ?? 0
      }
    }

    // Build label with optional count
    const label =
      count !== undefined ? `${option.label} (${count})` : option.label

    return {
      value: segmentValue,
      label,
    }
  })

  const handleChange = (segmentValue: string) => {
    const filterValue = fromSegmentValue(segmentValue, definition.options)
    onChange(filterValue)
  }

  return (
    <SegmentedControl
      value={toSegmentValue(value)}
      onChange={handleChange}
      data={data}
      size={isMobile ? 'md' : 'sm'}
      fullWidth={isMobile}
    />
  )
}
