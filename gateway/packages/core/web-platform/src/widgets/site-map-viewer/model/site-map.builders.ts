// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Test data builders for site-map domain tests.
 *
 * Pure factory functions — no imports from React, TanStack Query, or API layer.
 */

import type { MapFilters, FilterableNode } from './site-map.types'

export type RepositioningInput = {
  readonly isActive: boolean
  /** Absent or 'node' for a device; 'gateway' when the gateway moves. */
  readonly target?: 'node' | 'gateway' | null
  readonly nodeId: string | null
  readonly currentDragPosition: {
    readonly lat: number
    readonly lng: number
  } | null
}

export type NodeNameEntry = {
  readonly id: string
  readonly name: string | null
}

export function buildMapFilters(overrides?: Partial<MapFilters>): MapFilters {
  return {
    connectivity: 'all',
    status: 'all',
    ...overrides,
  }
}

export function buildFilterableNode(
  overrides?: Partial<FilterableNode>
): FilterableNode {
  return {
    online: true,
    nodeStatus: 'normal',
    inService: true,
    ...overrides,
  }
}

export function buildRepositioningInput(
  overrides?: Partial<RepositioningInput>
): RepositioningInput {
  return {
    isActive: false,
    nodeId: null,
    currentDragPosition: null,
    ...overrides,
  }
}

export function buildNodeNameEntry(
  overrides?: Partial<NodeNameEntry>
): NodeNameEntry {
  return {
    id: 'wp-1',
    name: 'Node 1',
    ...overrides,
  }
}
