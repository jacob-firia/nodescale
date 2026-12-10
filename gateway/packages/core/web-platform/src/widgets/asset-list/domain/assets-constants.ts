// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset Feature Constants
 *
 * Centralized constants for the assets feature.
 */

// ============================================================================
// Pagination
// ============================================================================

/** Default number of items per page */
export const DEFAULT_PAGE_SIZE = 25

// ============================================================================
// Polling
// ============================================================================

/** Default polling interval for detail view (5 seconds) */
export const DETAIL_POLLING_INTERVAL = 5000

// Device-type labels come from the registry — `resolveDeviceTypeLabel`, which
// reads each kind's own `label` and any active capability's override. A
// constant here would be a third copy of a product's vocabulary, and could not
// say "no role evidence yet", so it would mislabel never-polled devices with
// one kind's name.

// ============================================================================
// Temperature Color Rules
// ============================================================================

