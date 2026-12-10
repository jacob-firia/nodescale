// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset Filter Configuration
 *
 * Declarative filter configuration for the Assets page.
 * Used with DataTable's built-in filter system.
 */

import type { FilterConfig } from '@iot/ui/widgets/data-table'

import { activeDeviceKinds } from '../../../device-registry'
import type { NodeFilters } from '../../../shared/lib/filters.schema'

/**
 * Filter configuration for the Assets page.
 *
 * Filter order follows ISA-18.2 alarm-first hierarchy:
 * 1. Search - fastest path to specific device
 * 2. Status - alarm states first (highest priority)
 * 3. Connection - online/offline state
 * 4. Type - device type (least common filter)
 *
 * Status uses single select. Offline is excluded from Status
 * since the Connection filter handles connectivity state.
 *
 * A FUNCTION, not a constant, because the Type filter's options come from the
 * device registry — they must reflect whatever packs are registered when the
 * table renders, not whatever was registered when this module first evaluated.
 * A shell that registers a pack lazily would otherwise get a stale option list.
 *
 * `showSetupStatus` adds a last Status option, "Setup", for the nodes whose
 * setup is not finished (the server's `pending` status). Off by default, so
 * a console that does not ask keeps the four options it has.
 */
export function buildAssetFilterConfig({
  showSetupStatus = false,
}: { readonly showSetupStatus?: boolean } = {}): FilterConfig<NodeFilters> {
  return {
    filters: [
      {
        key: 'search',
        type: 'text',
        label: 'Search',
        // Says "ID" because a node ID is what an operator has in hand from a
        // report or a URL, and "MAC" because that is what is printed on the
        // device — the backend matches all three, separators and all.
        placeholder: 'Search name, ID, or MAC…',
        debounceMs: 300,
      },
      {
        key: 'nodeStatus',
        type: 'select',
        label: 'Status',
        urlParam: 'status',
        // Alarm-first ordering per ISA-18.2: surface risk + urgency first
        // Offline excluded - use Connection filter for connectivity state
        options: [
          { value: undefined, label: 'All Statuses' },
          { value: 'alarm', label: 'Alarm' },
          { value: 'acknowledged', label: 'Acknowledged' },
          { value: 'rtn', label: 'RTN Pending' },
          { value: 'normal', label: 'Normal' },
          ...(showSetupStatus ? [{ value: 'pending', label: 'Setup' }] : []),
        ],
        width: 220,
      },
      {
        key: 'online',
        type: 'select',
        label: 'Connection',
        options: [
          { value: undefined, label: 'All Connections' },
          { value: true, label: 'Online' },
          { value: false, label: 'Offline' },
        ],
        width: 180,
      },
      {
        // Options come from the registry rather than a literal list, so the
        // list grows with each registered pack and a no-pack shell offers
        // none. Each option's value is the kind's own wire name, which is
        // also its role name, so it goes to the backend's `role=` filter
        // unmapped: one vocabulary from dropdown to query.
        //
        // `key` is the API query parameter; `urlParam` is the browser URL key.
        // The key has to be the endpoint's role parameter — pointed at a
        // per-role boolean, every selection would send a word where a boolean
        // is expected and the API would answer 422.
        key: 'role',
        type: 'select',
        label: 'Type',
        urlParam: 'type',
        options: [
          { value: undefined, label: 'All Types' },
          ...activeDeviceKinds().map(def => ({
            value: def.kind,
            label: def.label,
          })),
        ],
        width: 180,
      },
    ],
    groups: [
      { id: 'status', label: 'Device Status', filterKeys: ['nodeStatus'] },
      { id: 'connection', label: 'Connection Status', filterKeys: ['online'] },
      { id: 'type', label: 'Device Type', filterKeys: ['role'] },
    ],
    showResultCount: true,
  }
}
