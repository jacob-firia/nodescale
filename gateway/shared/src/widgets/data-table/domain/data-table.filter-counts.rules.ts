// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Filter Count Computation — Pure Functions
 *
 * Computes filter option counts from a data array based on filter configuration.
 * Used as a client-side fallback when the server doesn't provide counts.
 */

import type { FilterDefinition, FilterCounts } from './data-table.filter.types'

/**
 * Check if a filter definition supports count display.
 *
 * @pure
 */
export function isCountableFilter(
  def: FilterDefinition
): def is FilterDefinition & { showCounts: true } {
  if (
    def.type === 'select' ||
    def.type === 'button-group' ||
    def.type === 'switch' ||
    def.type === 'multi-select'
  ) {
    return (def as { showCounts?: boolean }).showCounts === true
  }
  return false
}

/**
 * Get the data field name used for counting.
 * Falls back to the filter key if no countField is specified.
 *
 * @pure
 */
export function getCountField(def: FilterDefinition): string {
  if (
    def.type === 'select' ||
    def.type === 'button-group' ||
    def.type === 'switch' ||
    def.type === 'multi-select'
  ) {
    return (def as { countField?: string }).countField ?? def.key
  }
  return def.key
}

/**
 * Compute filter option counts from a data array.
 *
 * For each countable filter, iterates the data to count how many items
 * match each option value. Switch filters count `true` values only.
 *
 * @pure — no side effects, safe for memoization
 */
export function computeFilterCounts(
  filters: readonly FilterDefinition[],
  data: readonly Record<string, unknown>[]
): FilterCounts {
  const result: FilterCounts = {}

  for (const def of filters) {
    if (!isCountableFilter(def)) continue

    const field = getCountField(def)

    if (def.type === 'switch') {
      // Switch: count items where the field is truthy
      let trueCount = 0
      for (const item of data) {
        if (item[field] === true) trueCount++
      }
      result[def.key] = { true: trueCount }
      continue
    }

    // select, button-group, multi-select: count per option
    if (
      def.type === 'select' ||
      def.type === 'button-group' ||
      def.type === 'multi-select'
    ) {
      const filterCounts: Record<string, number> = {}

      // Initialize counts for all options
      for (const option of def.options) {
        if (option.value !== undefined && option.value !== null) {
          filterCounts[String(option.value)] = 0
        }
      }

      // Count items
      for (const item of data) {
        const value = item[field]
        const matchingOption = def.options.find(opt => {
          if (opt.value === undefined || opt.value === null) return false
          if (typeof opt.value === 'boolean') return value === opt.value
          if (typeof opt.value === 'number') return value === opt.value
          return String(opt.value) === String(value ?? '')
        })

        if (matchingOption) {
          const key = String(matchingOption.value)
          filterCounts[key] = (filterCounts[key] ?? 0) + 1
        }
      }

      result[def.key] = filterCounts
    }
  }

  return result
}
