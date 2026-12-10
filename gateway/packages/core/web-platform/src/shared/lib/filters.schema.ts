// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * API Filter and Parameter Types
 *
 * Frontend-only interfaces for filtering, sorting, and request parameters.
 * These are NOT generated from the backend - they define the frontend's
 * query parameter contracts.
 *
 * Note: Type aliases are used to re-export generated types for convenience.
 */

import type {
  AlarmType,
  NodeStatusEnum,
} from '../api/generated/types.gen'

// ============================================================================
// Type Aliases for Generated Types
// ============================================================================

/** Node status (alias for generated enum) */
export type NodeStatusFilter = NodeStatusEnum

// ============================================================================
// Pagination
// ============================================================================

/**
 * Pagination parameters for page-based API requests.
 *
 * Re-exported rather than redeclared. `common.schema` owns the type because it
 * owns `buildPaginationQuery`, the function that consumes it; this file kept an
 * identical structural copy, which meant two names for one concept and — once
 * `shared/lib` gained a barrel — an ambiguous `export *`. Every existing import
 * names this module, so the re-export keeps them working.
 */
export type { PaginationParams } from './common.schema'

// ============================================================================
// Alarm Filters
// ============================================================================

/** Filter parameters for alarm list queries */
export interface AlarmFilters {
  nodeId?: string
  status?: 'active' | 'acknowledged' | 'rtn' | 'unacknowledged' | 'all'
  type?: AlarmType
  search?: string
  /**
   * Capability-role filter — a canonical role name a pack registered in the
   * device registry, or `!name` to select every device WITHOUT that role.
   *
   * One open parameter rather than a boolean per role: the framework names no
   * role, so any pack's role can be filtered on without a new field here. The
   * `!` prefix says what a positive name cannot.
   */
  role?: string
}

/** Sort configuration for alarm list queries */
export interface AlarmSortParams {
  sortBy?: 'timestamp' | 'type' | 'nodeName'
  sortOrder?: 'asc' | 'desc'
}

// ============================================================================
// Node Filters
// ============================================================================

/** Filter parameters for node list queries */
export interface NodeFilters {
  online?: boolean
  /** Single status or array of statuses for multi-select filtering */
  nodeStatus?: NodeStatusFilter | NodeStatusFilter[]
  search?: string
  /**
   * Capability-role filter — a canonical role name a pack registered in the
   * device registry, or `!name` to select every device WITHOUT that role.
   *
   * One open parameter rather than a boolean per role: the framework names no
   * role, so any pack's role can be filtered on without a new field here. The
   * `!` prefix says what a positive name cannot.
   */
  role?: string
  isCommissioned?: boolean
  /**
   * Device kind as a single value — the form a one-select "Type" filter can
   * write. Open, like `role`: a pack registers its kinds, and the framework
   * names none.
   */
  deviceType?: string
}

/** Sort configuration for node list queries */
export interface NodeSortParams {
  sortBy?:
    | 'name'
    | 'primaryTemp'
    | 'lastSeen'
    | 'nodeStatus'
    | 'batteryLevel'
    | 'signalStrength'
    | 'uptime'
    | 'activeAlarmCount'
    | 'tempSensorCount'
    | 'online'
  sortOrder?: 'asc' | 'desc'
}
