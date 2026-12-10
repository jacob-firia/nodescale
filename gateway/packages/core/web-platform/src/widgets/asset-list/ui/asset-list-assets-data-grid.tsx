// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDataGrid Configuration
 *
 * Column definitions for the unified Assets table using DataTable component.
 * Shows common fields from the node feature set plus a Primary Value column
 * that displays the most relevant metric per device type.
 *
 * Target columns: Device Name, Type, Status, Primary Value, Battery, Signal, ID, Uptime
 */

import { Badge, Group, Text, Tooltip } from '@mantine/core'
import type { DataTableColumn } from '@iot/ui/widgets/data-table'
import type { NodeSummary } from '../../../shared/api'
import type { NodeStatusEnum } from '../../../shared/api/generated/types.gen'
import { PrimaryValueDisplay } from './asset-list-assets-primary-value-display'
import { BatteryIndicator } from '../../../shared/ui/battery-indicator'
import { getEffectiveBatterySoc } from '../../../entities/device/model/device.rules'
import { IdentifyToggleButton } from '../../../features/identify-node'
import { SignalBars } from '../../../shared/ui/signal-bars'
import { DeviceNameLink } from '../../../shared/ui/device-name-link'
import { MeshBadge, meshOfViewModel } from '../../../entities/mesh'
import { SITE_LIST_NAV_CONTEXT } from './asset-list-assets-nav-context'
import { useAssetStatusLabels } from './asset-list-status-labels.context'
import {
  NODE_STATUS_CONFIG,
  type NodeStatusKey,
} from '../../../entities/node/ui/node-status-config'
import {
  formatDuration,
  formatDurationLong,
} from '../../../shared/lib/duration-utils'
import { resolveDeviceTypeLabel } from '@iot/web-platform'

/**
 * A device's status as the Site List's Status column draws it: a small pill
 * in the status's colour, with its icon and short label, from the
 * centralized config.
 */
export function NodeStatusBadge({ status }: { readonly status: NodeStatusEnum }) {
  const config = NODE_STATUS_CONFIG[status as NodeStatusKey]
  const label =
    useAssetStatusLabels()[status as NodeStatusKey] ?? config.shortLabel
  const Icon = config.icon
  return (
    <Badge
      size="sm"
      color={config.color}
      leftSection={<Icon size={10} aria-hidden="true" />}
      role="status"
      aria-label={`Status: ${label}`}
    >
      {label}
    </Badge>
  )
}

/**
 * Build column definitions for the unified Assets table.
 * Accepts a view-model lookup map so the Primary Value column can render
 * backend-computed state without a per-row network fetch.
 */
export function makeDeviceColumns(
  /**
   * Row id → that row's kind view model, for the metric column. Values are
   * `unknown` for the same reason the cell prop is: each kind's
   * `primaryValueCell` narrows its own payload, and this grid renders every
   * kind.
   */
  vmById: Map<string, unknown>,
  /**
   * Whether the signed-in role may identify a device. When false the ID
   * column is left out: its only content is the Identify control.
   */
  canIdentify = true
): DataTableColumn<NodeSummary>[] {
  const columns: DataTableColumn<NodeSummary>[] = [
    {
      id: 'name',
      accessorKey: 'name',
      header: 'Device Name',
      size: 180,
      enableSorting: true,
      cell: ({ row }) => (
        <Group gap={6} wrap="nowrap">
          <DeviceNameLink
            deviceId={row.original.id}
            name={row.original.name}
            navContext={SITE_LIST_NAV_CONTEXT}
          />
          <MeshBadge mesh={meshOfViewModel(vmById.get(row.original.id))} />
        </Group>
      ),
      cardLabel: 'Device',
      cardCell: row => (
        <Group gap={6} wrap="nowrap">
          <DeviceNameLink
            deviceId={row.id}
            name={row.name}
            navContext={SITE_LIST_NAV_CONTEXT}
          />
          <MeshBadge mesh={meshOfViewModel(vmById.get(row.id))} />
        </Group>
      ),
      priority: 'essential',
    },

    {
      id: 'type',
      // No accessorKey: the cell resolves the label through the registry, and
      // sorting is off, so the column needs no field to read. Naming a single
      // product role boolean here would stand one kind in for a column that
      // shows every kind's label.
      header: 'Type',
      size: 120,
      enableSorting: false,
      cell: ({ row }) => resolveDeviceTypeLabel(row.original),
      cardLabel: 'Type',
      showInCard: false,
      priority: 'medium',
    },

    {
      id: 'status',
      accessorKey: 'nodeStatus',
      header: 'Status',
      size: 130,
      enableSorting: true,
      cell: ({ row }) => <NodeStatusBadge status={row.original.nodeStatus} />,
      cardLabel: 'Status',
      cardCell: row => <NodeStatusBadge status={row.nodeStatus} />,
      priority: 'essential',
    },

    {
      id: 'primaryValue',
      accessorKey: 'primaryTemp',
      header: 'Primary Value',
      size: 120,
      enableSorting: true,
      numeric: true,
      cell: ({ row }) => (
        <PrimaryValueDisplay
          device={row.original}
          size="sm"
          kindViewModel={vmById.get(row.original.id) ?? null}
        />
      ),
      cardLabel: 'Value',
      cardCell: row => (
        <PrimaryValueDisplay
          device={row}
          size="sm"
          kindViewModel={vmById.get(row.id) ?? null}
        />
      ),
      priority: 'essential',
    },

    {
      id: 'battery',
      accessorKey: 'batteryLevel',
      header: 'Battery',
      size: 90,
      enableSorting: true,
      numeric: true,
      cell: ({ row }) => (
        <BatteryIndicator
          soc={getEffectiveBatterySoc(
            row.original.batterySoc,
            row.original.batteryLevel
          )}
          size="sm"
          showLabel
          dimmed={!row.original.online}
        />
      ),
      cardLabel: 'Battery',
      cardCell: row => (
        <BatteryIndicator
          soc={getEffectiveBatterySoc(row.batterySoc, row.batteryLevel)}
          size="sm"
          showLabel
          dimmed={!row.online}
        />
      ),
      priority: 'medium',
    },

    {
      id: 'signal',
      accessorKey: 'signalStrength',
      header: 'Mesh',
      size: 90,
      enableSorting: true,
      numeric: true,
      cell: ({ row }) => (
        <SignalBars
          strength={row.original.signalStrength}
          size="sm"
          showLabel
          dimmed={!row.original.online}
        />
      ),
      cardLabel: 'Mesh',
      cardCell: row => (
        <SignalBars
          strength={row.signalStrength}
          size="sm"
          showLabel
          dimmed={!row.online}
        />
      ),
      priority: 'medium',
    },

    {
      id: 'identify',
      header: 'ID',
      size: 50,
      enableSorting: false,
      cell: ({ row }) => (
        <IdentifyToggleButton
          nodeId={row.original.id}
          doId={row.original.doId}
          isOnline={row.original.online}
          variant="compact"
        />
      ),
      showInCard: false,
      priority: 'low',
    },

    {
      id: 'uptime',
      accessorKey: 'uptime',
      header: 'Uptime',
      size: 100,
      enableSorting: true,
      numeric: true,
      cell: ({ row }) => {
        const short = formatDuration(row.original.uptime)
        if (!short) {
          return (
            <Text c="dimmed" opacity={0.6}>
              —
            </Text>
          )
        }
        const long = formatDurationLong(row.original.uptime)
        return (
          <Tooltip label={long} withArrow>
            <Text size="sm">{short}</Text>
          </Tooltip>
        )
      },
      cardLabel: 'Uptime',
      cardCell: row => {
        const short = formatDuration(row.uptime)
        return short ? <Text size="sm">{short}</Text> : null
      },
      priority: 'medium',
    },
  ]
  return canIdentify ? columns : columns.filter(col => col.id !== 'identify')
}
