// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * features/filter-alarms — public API
 *
 * User action: filtering the alarms list by state, type, and text search.
 */

// model
export { alarmFilterConfig, getAlarmFilterConfig } from './model/alarm-filter.types'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './model/alarm-filter.types'
