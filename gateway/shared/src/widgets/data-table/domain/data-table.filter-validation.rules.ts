// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * URL Filter Value Validation
 *
 * Validates parsed URL filter values against the defined filter options.
 * Invalid values are silently dropped (treated as "no filter applied").
 */

import type { FilterDefinition } from './data-table.filter.types'

/**
 * Parse and validate a filter value from a URL string.
 *
 * Returns `undefined` for:
 * - null/empty values (no filter)
 * - values that don't match any defined option (invalid URL)
 *
 * @pure
 */
export function parseAndValidateFilterValue(
  def: FilterDefinition,
  value: string | null
): unknown {
  if (value === null || value === '') {
    return undefined
  }

  switch (def.type) {
    case 'text':
      return value

    case 'switch':
      return value === 'true' ? true : undefined

    case 'select':
    case 'button-group':
      return findMatchingOption(def.options, value)

    case 'multi-select':
      // Multi-select values are comma-separated or repeated params
      // For now, pass through as string (component handles parsing)
      return value

    case 'date-range':
      return value

    default:
      return undefined
  }
}

/**
 * Find a matching option value from a URL string representation.
 *
 * Handles type coercion: the URL is always a string, but options
 * may have boolean, number, or string values.
 *
 * @pure
 */
function findMatchingOption(
  options: readonly { value: unknown }[],
  urlValue: string
): unknown {
  for (const opt of options) {
    // Skip "All" / "None" options (value undefined or null)
    if (opt.value === undefined || opt.value === null) {
      continue
    }

    if (typeof opt.value === 'boolean') {
      if (urlValue === String(opt.value)) return opt.value
    } else if (typeof opt.value === 'number') {
      if (urlValue === String(opt.value)) return opt.value
    } else {
      if (urlValue === opt.value) return opt.value
    }
  }

  return undefined
}

/**
 * Serialize a filter value to a URL string.
 *
 * Returns `null` for inactive values (should be deleted from URL).
 *
 * @pure
 */
export function serializeFilterValue(value: unknown): string | null {
  if (value === undefined || value === null || value === '') {
    return null
  }
  return String(value)
}
