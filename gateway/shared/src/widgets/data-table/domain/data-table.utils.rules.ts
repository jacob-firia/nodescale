// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable Utilities — Pure Functions
 */

/**
 * Check if a filter value is "active" (user has applied a filter).
 * Treats undefined, null, empty string, and false as inactive.
 * `false` is inactive because switch/boolean toggle filters use it as the "off" state.
 */
export function isFilterValueActive(value: unknown): boolean {
  return value !== undefined && value !== null && value !== '' && value !== false
}

/** Get skeleton width based on column index for visual variety */
export function getSkeletonWidth(colIndex: number, isHeader: boolean): string {
  if (isHeader) {
    const headerWidths = ['60%', '70%', '50%', '65%', '55%']
    return headerWidths[colIndex % headerWidths.length] ?? '60%'
  }
  const bodyWidths = ['75%', '90%', '60%', '85%', '70%']
  return bodyWidths[colIndex % bodyWidths.length] ?? '75%'
}
