// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailNodeAlarmRow Component
 *
 * Compact inline alarm row for sidebar panels.
 * Uses DeviceDetailAlarmEntry (domain mirror type) — avoids importing NodeAlarm
 * from generated types. AlarmTypeValue is structurally assignable to AlarmType,
 * so AlarmTypeBadge accepts alarm.type without casting.
 *
 * Reuses AlarmTypeBadge and AlarmStateBadge for consistent alarm display.
 */

import { Group, Text } from '@mantine/core'
import { AlarmTypeBadge, AlarmStateBadge } from '../../../alarm'
import type {
  DeviceDetailAlarmEntry,
  DeviceDetailSensorEntry,
} from '../../model/device-detail.types'
import { toSensorLabelViewModel } from '../../model/device-detail.presenters'

interface DeviceDetailNodeAlarmRowProps {
  readonly alarm: DeviceDetailAlarmEntry
  readonly sensors?: ReadonlyArray<DeviceDetailSensorEntry>
}

/**
 * Compact alarm row: type badge + sensor label + state badge + relative time.
 */
export function DeviceDetailNodeAlarmRow({
  alarm,
  sensors,
}: DeviceDetailNodeAlarmRowProps) {
  const sensorLabel = toSensorLabelViewModel(alarm.sensorId, sensors)

  return (
    <Group gap="xs" wrap="nowrap" justify="space-between">
      <Group gap="xs" wrap="nowrap" style={{ minWidth: 0, flex: 1 }}>
        <AlarmTypeBadge type={alarm.type} size="sm" />
        {sensorLabel && (
          <Text size="xs" ff="monospace" fw={600}>
            {sensorLabel}
          </Text>
        )}
      </Group>
      <Group gap="xs" wrap="nowrap" style={{ flexShrink: 0 }}>
        <Text size="xs" c="dimmed">
          {alarm.timestamp.relative()}
        </Text>
        <AlarmStateBadge
          active={alarm.active}
          acknowledged={alarm.acknowledged}
          size="sm"
        />
      </Group>
    </Group>
  )
}
