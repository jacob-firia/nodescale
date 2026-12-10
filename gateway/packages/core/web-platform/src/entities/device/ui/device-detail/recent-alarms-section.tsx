// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailRecentAlarmsSection Component
 *
 * Section heading with alarm counts + up to 3 most recent active alarms.
 * Returns null when no alarms — silence = normal.
 *
 * ISA-101: Color+Icon+Label for all alarm indicators.
 */

import { Group, Stack, Text } from '@mantine/core'
import type { NodeDetail } from '../../../../shared/api'
import type { DeviceDetailSensorEntry } from '../../model/device-detail.types'
import { toRecentAlarmsSectionViewModel } from '../../model/device-detail.presenters'
import { DeviceDetailNodeAlarmRow } from './node-alarm-row'

interface DeviceDetailRecentAlarmsSectionProps {
  readonly device: NodeDetail
  /** The device's sensor list, which names the channel of each alarm row. */
  readonly sensors?: ReadonlyArray<DeviceDetailSensorEntry>
}

export function DeviceDetailRecentAlarmsSection({
  device,
  sensors,
}: DeviceDetailRecentAlarmsSectionProps): React.ReactElement | null {
  const vm = toRecentAlarmsSectionViewModel(device.alarms)

  if (!vm.hasAlarms) return null

  const counts = [
    vm.unacknowledgedCount > 0 && `${vm.unacknowledgedCount} active`,
    vm.acknowledgedCount > 0 && `${vm.acknowledgedCount} ack'd`,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text size="xs" fw={600} tt="uppercase" c="dimmed">
          Alarms
        </Text>
        {counts && (
          <Text size="xs" c="dimmed">
            {counts}
          </Text>
        )}
      </Group>
      {vm.recentAlarms.length > 0 &&
        vm.recentAlarms.map(alarm => (
          <DeviceDetailNodeAlarmRow
            key={alarm.id}
            alarm={alarm}
            sensors={sensors}
          />
        ))}
      {vm.hasMoreAlarms && (
        <Text size="xs" c="dimmed">
          +{vm.moreAlarmCount} more alarm{vm.moreAlarmCount > 1 ? 's' : ''}
        </Text>
      )}
    </Stack>
  )
}
