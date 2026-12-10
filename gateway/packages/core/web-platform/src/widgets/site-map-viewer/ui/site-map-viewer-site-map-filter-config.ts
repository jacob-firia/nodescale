// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Declarative filter configuration for the site map.
 *
 * Built on the shared FilterConfig system, like every list filter.
 */

import type { FilterConfig } from '@iot/ui/widgets/data-table'
import type { MapFilters } from '../model/site-map.types'

export const siteMapFilterConfig: FilterConfig<MapFilters> = {
  filters: [
    {
      key: 'connectivity',
      type: 'button-group',
      label: 'Connectivity',
      options: [
        { value: 'all', label: 'All' },
        { value: 'online', label: 'Online' },
        { value: 'offline', label: 'Offline' },
      ],
    },
    {
      key: 'status',
      type: 'button-group',
      label: 'Status',
      options: [
        { value: 'all', label: 'All' },
        { value: 'alarm', label: 'Alarm' },
        { value: 'rtn', label: 'RTN' },
        { value: 'normal', label: 'Normal' },
      ],
    },
  ],
  groups: [
    { id: 'connectivity', label: 'Connectivity', filterKeys: ['connectivity'] },
    { id: 'status', label: 'Status', filterKeys: ['status'] },
  ],
}
