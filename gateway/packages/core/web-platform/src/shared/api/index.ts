// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * API Layer Barrel Export
 *
 * Provides a unified entry point for all API functionality. Query key
 * factories are not here: they live in per-route data/*.keys.ts files and
 * shared/lib/*.keys.ts; import them from there.
 *
 * Usage — inside this package, relative; from a consumer, by package subpath:
 *   import { type NodeDetail } from '../api'
 *   import { nodeKeys } from '@iot/web-platform/entities/node'
 *
 * The package has no `@/…` alias: its own files import each other relatively,
 * so a consumer does not have to carry an alias vocabulary to typecheck them.
 */
// Responses parsed with the fields a product's packs add
export {
  zServedDashboardStats,
  zServedNodeDetail,
  zServedNodeSummary,
} from './served-schemas'

// Error classes
export { ApiError, ValidationError } from '../lib/api-errors'

// Domain types (used by features)
export type { NodeDetail, TemperatureSensor } from './generated/types.gen'

// Filter types from the hand-written schemas in shared/lib/
export type { NodeFilters, NodeSortParams } from '../lib/filters.schema'

// The names the consoles use for these generated types
export type { NodeSummaryFlat as NodeSummary } from './generated/types.gen'
export type { PropertySchema as PropertyDefinition } from './generated/types.gen'
export type { PropertyValueInfo as PropertyValue } from './generated/types.gen'
export type { PropTypeEnum as PropertyType } from './generated/types.gen'
export type { FeatureSetSchema as FeatureSetDefinition } from './generated/types.gen'
