// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * FilterPanelContent Component
 *
 * Content for node filter panel. Used inside AppShell.Aside / SnapSheet.
 * Uses FilterPanel with the declarative siteMapFilterConfig.
 */

import { FilterPanel } from '@iot/ui/widgets/data-table'
import { useSiteMapStore } from '../api/site-map.store'
import { siteMapFilterConfig } from './site-map-viewer-site-map-filter-config'

export function FilterPanelContent(): React.ReactElement {
  const filters = useSiteMapStore(s => s.filters)
  const setFilters = useSiteMapStore(s => s.setFilters)

  return (
    <FilterPanel
      config={siteMapFilterConfig}
      filters={filters}
      onFilterChange={setFilters}
      layout="sections"
    />
  )
}
