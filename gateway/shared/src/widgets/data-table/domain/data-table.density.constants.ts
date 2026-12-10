// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Table density configuration.
 * Row heights follow Material Design data table spec.
 */

export type TableDensity = 'compact' | 'standard' | 'comfortable'

export const DENSITY_VERTICAL_PADDING: Record<TableDensity, number> = {
  compact: 8,
  standard: 12,
  comfortable: 16,
}

export const DEFAULT_DENSITY: TableDensity = 'standard'
