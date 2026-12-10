// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailHealthSection Component
 *
 * Shared health metrics block for side sheet panels.
 * Shows battery (progress bar + percentage), uptime, mesh success rate, last seen.
 */

import { Group, Progress, Stack, Text } from '@mantine/core'
import type { NodeDetail } from '../../../../shared/api'
import { useTemperatureFormatter } from '../../../../shared/hooks/use-temperature-formatter'
import {
  formatRssiWithPercent,
  getBatteryColor,
  getEffectiveBatterySoc,
} from '../../model/device.rules'
import { formatUptime } from '../../../../shared/lib/format-uptime'
import { toMeshSuccessRate } from '../../model/device-detail.rules'
import { DeviceDetailMetricRow } from './metric-row'

interface DeviceDetailHealthSectionProps {
  readonly device: NodeDetail
  /** Show raw voltage next to battery percentage (used by a kind's panel) */
  readonly showVoltage?: boolean
  /** Show PCB temperature metric row */
  readonly showPcbTemp?: boolean
  /** Show poll/response counts next to mesh success rate */
  readonly showPollCounts?: boolean
}

export function DeviceDetailHealthSection({
  device,
  showVoltage = false,
  showPcbTemp = false,
  showPollCounts = false,
}: DeviceDetailHealthSectionProps) {
  const { display } = useTemperatureFormatter()
  const rawSoc = device.status?.batterySoc ?? null
  const batteryVoltage = device.status?.batteryLevel ?? null
  const batterySoc = getEffectiveBatterySoc(rawSoc, batteryVoltage)
  const batteryColor = getBatteryColor(batterySoc)
  const batteryPercentage = batterySoc ?? 0

  const meshSuccessRate = toMeshSuccessRate(
    device.responseCount,
    device.pollCount
  )

  return (
    <Stack gap="xs">
      <Text size="xs" fw={600} tt="uppercase" c="dimmed">
        Health
      </Text>
      <DeviceDetailMetricRow label="Battery">
        <Group gap="xs" wrap="nowrap">
          <Progress
            value={batteryPercentage}
            color={batteryColor}
            size="sm"
            w={60}
          />
          <Text size="sm" ff="monospace">
            {batteryPercentage.toFixed(0)}%
          </Text>
          {showVoltage && batteryVoltage !== null && (
            <Text size="xs" c="dimmed">
              {batteryVoltage.toFixed(2)}V
            </Text>
          )}
        </Group>
      </DeviceDetailMetricRow>
      {showPcbTemp && device.status?.pcbTemperature != null && (
        <DeviceDetailMetricRow label="Board Temp">
          <Text size="sm" ff="monospace">
            {display(device.status.pcbTemperature)}
          </Text>
        </DeviceDetailMetricRow>
      )}
      <DeviceDetailMetricRow label="Uptime">
        <Text size="sm" ff="monospace">
          {device.status?.uptime ? formatUptime(device.status.uptime) : '—'}
        </Text>
      </DeviceDetailMetricRow>
      {meshSuccessRate !== null && (
        <DeviceDetailMetricRow label="Mesh">
          <Text size="sm" ff="monospace">
            {meshSuccessRate}%
            {showPollCounts &&
              device.responseCount != null &&
              device.pollCount != null && (
                <Text span size="xs" c="dimmed">
                  {' '}
                  ({device.responseCount}/{device.pollCount})
                </Text>
              )}
          </Text>
        </DeviceDetailMetricRow>
      )}
      {device.status?.meshRssi != null && (
        <DeviceDetailMetricRow label="RSSI">
          <Text size="sm" ff="monospace">
            {formatRssiWithPercent(device.status.meshRssi)}
          </Text>
        </DeviceDetailMetricRow>
      )}
      {device.status?.lastSeen && (
        <DeviceDetailMetricRow label="Last Seen">
          <Text size="sm">{device.status.lastSeen.relative()}</Text>
        </DeviceDetailMetricRow>
      )}
    </Stack>
  )
}
