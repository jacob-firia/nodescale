// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useMemo } from 'react'
import { Box } from '@mantine/core'
import type { NodeSummary } from '../../../shared/api'
import { DataTable } from '@iot/ui/widgets/data-table'
import { useDeviceViewModels } from '../../../entities/device'
import {
  useAssetsTableData,
  ASSET_SORT_OPTIONS,
} from './asset-list-assets-use-assets-table-data'
import { makeDeviceColumns } from './asset-list-assets-data-grid'
import { getEffectiveBatterySoc } from '../../../entities/device/model/device.rules'
import { DeviceCard } from './asset-list-assets-device-card'
import { AssetsMobileHeader } from './asset-list-assets-mobile-header'
import { useRoleMayDo } from '../../../shared/lib/roles'
import {
  AssetStatusLabelsContext,
  SETUP_STATUS_LABELS,
  type NodeStatusLabels,
} from './asset-list-status-labels.context'

const NO_STATUS_LABELS: NodeStatusLabels = {}

// Identify is a write the gateway refuses a role below it, so the list offers it only to a
// role that may: the table drops its ID column (the control is all that column holds) and each
// card drops its control.
const IDENTIFY = 'POST /api/v1/nodes/{node_id}/identify' as const

interface AssetsContainerProps {
  /**
   * Leave out the Battery column, and the cards' battery, when no row shown
   * reports a battery. Off by default, so a console that does not ask keeps the column always.
   */
  readonly hideBatteryWhenNoneReported?: boolean
  /**
   * Show the nodes whose setup is not finished as "Setup": a last Status
   * filter option, and the word on their status pill and card. Off by
   * default, so a console that does not ask keeps the default words.
   */
  readonly showSetupStatus?: boolean
}

export function AssetsContainer({
  hideBatteryWhenNoneReported = false,
  showSetupStatus = false,
}: AssetsContainerProps = {}) {
  const { tableProps, selectedDeviceId, handleRowClick, getRowId } =
    useAssetsTableData({ showSetupStatus })

  // The WHOLE union list, keyed by device id — not one kind's projection over
  // it. The map holds each row's own variant, so this grid is not the surface
  // that knows which kind has a view model. Each kind's slot narrows its
  // variant.
  const { data: deviceViewModels } = useDeviceViewModels()

  const vmById = useMemo(
    () => new Map(deviceViewModels?.map(vm => [vm.id, vm]) ?? []),
    [deviceViewModels]
  )

  // A fleet with no battery-powered device shows no Battery column, rather
  // than a column of dashes. Judged on the rows shown; before any row arrives
  // the column stays, so a fleet that has batteries never sees it jump.
  const rows = tableProps.data
  const showsBattery =
    !hideBatteryWhenNoneReported ||
    rows.length === 0 ||
    rows.some(
      row => getEffectiveBatterySoc(row.batterySoc, row.batteryLevel) != null
    )

  const canIdentify = useRoleMayDo(IDENTIFY)

  const columns = useMemo(
    () =>
      makeDeviceColumns(vmById, canIdentify).filter(
        column => showsBattery || column.id !== 'battery'
      ),
    [vmById, canIdentify, showsBattery]
  )

  const renderDeviceCard = useCallback(
    (device: NodeSummary) => (
      <DeviceCard
        device={device}
        kindViewModel={vmById.get(device.id) ?? null}
        onOpen={() => handleRowClick(device)}
        showBattery={showsBattery}
      />
    ),
    [vmById, handleRowClick, showsBattery]
  )

  return (
    <AssetStatusLabelsContext.Provider
      value={showSetupStatus ? SETUP_STATUS_LABELS : NO_STATUS_LABELS}
    >
      <Box
        p={{ base: 0, sm: 'md' }}
        style={{
          display: 'flex',
          flexDirection: 'column',
          flex: 1,
          minHeight: 0,
        }}
      >
        <DataTable
          {...tableProps}
          columns={columns}
          getRowId={getRowId}
          sortOptions={ASSET_SORT_OPTIONS}
          emptyMessage="No devices found"
          onRowClick={handleRowClick}
          variant="card"
          renderCard={renderDeviceCard}
          // The card carries Identify, so the row must not be a `role="button"`
          // (nested interactive content) — the card's name is the keyboard route in.
          cardOwnsControls
          mobileTitle
          mobileHeaderPrefix={<AssetsMobileHeader />}
          activeRowId={selectedDeviceId}
        />
      </Box>
    </AssetStatusLabelsContext.Provider>
  )
}
