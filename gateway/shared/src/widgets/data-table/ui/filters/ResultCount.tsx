// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ResultCount Component
 *
 * Displays the count of filtered results.
 * Shared between desktop and mobile filter layouts.
 */

import { Text } from '@mantine/core'
import type { FilterConfig } from '../../domain/data-table.filter.types'

export interface ResultCountProps {
  /** Filter configuration */
  config: FilterConfig<object>
  /** Number of filtered results */
  filteredCount: number
  /** Total count before filtering */
  totalCount: number | undefined
  /** Whether any filters are active */
  hasFilters: boolean
  /** Whether data is loading */
  isLoading: boolean
}

/**
 * Formats and displays the result count based on configuration.
 *
 * Shows:
 * - "No results found" when filteredCount is 0
 * - "1 result found" for single result
 * - "X of Y results" when totalCount is available
 * - "X results found" as fallback
 *
 * Uses custom `resultCountFormat` function if provided in config.
 */
export function ResultCount({
  config,
  filteredCount,
  totalCount,
  hasFilters,
  isLoading,
}: ResultCountProps) {
  // Don't show if: not configured, loading, or no active filters
  if (!config.showResultCount || isLoading || !hasFilters) {
    return null
  }

  let text: string
  if (config.resultCountFormat && totalCount !== undefined) {
    text = config.resultCountFormat(filteredCount, totalCount)
  } else if (filteredCount === 0) {
    text = 'No results found'
  } else if (filteredCount === 1) {
    text = '1 result found'
  } else if (totalCount !== undefined) {
    text = `${filteredCount} of ${totalCount} results`
  } else {
    text = `${filteredCount} results found`
  }

  return (
    <Text size="xs" c="dimmed">
      {text}
    </Text>
  )
}
