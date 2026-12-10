// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * entities/node — public API
 */

// api
export { nodeKeys } from './api/node.keys'
export { useNodeList } from './api/use-node-list'
export {
  useAssetsPaginated,
  type PaginationOptions,
  type PaginationMetadata,
} from './api/use-nodes-paginated'

// lib
export { buildNodeEndpoint } from './lib/node-url-builder'
export { useAssetFilters } from './lib/use-node-filters'

// model
export type { NodeSummaryDomainEntry } from './model/node-summary.types'
export type {
  NodeStatusDomain,
  MarkerStatus,
  NodeMarkerState,
  NodeIconData,
} from './model/node-icons.types'

// ui
export {
  NODE_STATUS_CONFIG,
  STATUS_ICON_TO_COMPONENT,
  type NodeStatusKey,
} from './ui/node-status-config'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './api/use-node-list'
export * from './api/use-nodes-paginated'
export * from './api/use-nodes'
export * from './api/node.keys'
export * from './lib/use-node-filters'
export * from './lib/node-url-builder'
export * from './lib/node-position'
export * from './model/node-icons.types'
export * from './model/node-summary.types'
export * from './ui/node-status-config'
