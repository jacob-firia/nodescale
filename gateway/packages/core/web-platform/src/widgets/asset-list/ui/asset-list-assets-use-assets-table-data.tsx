// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from 'react'
import type { NodeSummary, NodeFilters } from '../../../shared/api'
import { useDataTable, type SortOption } from '@iot/ui/widgets/data-table'
import { useAsideDetail } from '../../../shared/hooks/use-aside-detail'
import { DEFAULT_PAGE_SIZE } from '../domain/assets-constants'
import { useNodeList } from '../../../entities/node/api/use-node-list'
import { buildAssetFilterConfig } from './asset-list-assets-filter-config'
import { SITE_LIST_NAV_CONTEXT } from './asset-list-assets-nav-context'
import { NodeDetailPanel } from './asset-list-assets-node-panel'

export const ASSET_SORT_OPTIONS: SortOption[] = [
  { value: 'name', label: 'Name' },
  { value: 'primaryTemp', label: 'Temperature' },
  { value: 'nodeStatus', label: 'Status' },
  { value: 'batteryLevel', label: 'Battery' },
  { value: 'signalStrength', label: 'Mesh' },
  { value: 'lastSeen', label: 'Last Seen' },
  { value: 'uptime', label: 'Uptime' },
]

export function useAssetsTableData({
  showSetupStatus = false,
}: { readonly showSetupStatus?: boolean } = {}) {
  const renderContent = useCallback(
    (device: NodeSummary) => (
      <NodeDetailPanel
        nodeId={device.id}
        navContext={SITE_LIST_NAV_CONTEXT}
      />
    ),
    []
  )

  const { selectedId: selectedDeviceId, handleRowClick } =
    useAsideDetail<NodeSummary>({
      getId: device => device.id,
      getTitle: device => device.name,
      renderContent,
      width: 400,
    })

  const { tableProps } = useDataTable<NodeSummary, NodeFilters>({
    useQueryFn: useNodeList,
    filterConfig: buildAssetFilterConfig({ showSetupStatus }),
    // Name-ascending is what the list endpoint already returns when asked for
    // nothing, so this changes no row order -- it states the sort the table is
    // actually in, which is what puts the direction arrow on the Device Name
    // header. Left unstated, the list looks unsorted while being sorted, and
    // an operator scanning for a row cannot tell whether it is safe to guess
    // where N-14 sits. The server sorts names naturally, so N-2 precedes
    // N-10 rather than following it.
    defaultSort: { sortBy: 'name', sortOrder: 'asc' },
    defaultPageSize: DEFAULT_PAGE_SIZE,
    pageSizeOptions: [25, 50],
  })

  const getRowId = useCallback((row: NodeSummary) => row.id, [])

  return { tableProps, selectedDeviceId, handleRowClick, getRowId }
}
