// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmSeverityBreakdown
 *
 * A dashboard card's alarm line: the active alarms of the devices the card is
 * about, by severity (Color + Icon + Label, ISA-18.2), or "No active alarms".
 * The counts are the gateway's (`alarmsBySeverity` on the dashboard stats for
 * the card's role filter), so each card shows the alarms of its own devices,
 * and none of them counts a device the operator took out of service.
 */

import { Group, Text } from '@mantine/core'
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconInfoCircle,
  IconOctagonFilled,
} from '@tabler/icons-react'

const GREEN_ICON_STYLE = { color: 'var(--mantine-color-green-6)' } as const

export interface AlarmSeverityCounts {
  readonly criticalCount: number
  readonly warningCount: number
  readonly infoCount: number
}

export function AlarmSeverityBreakdown({
  counts,
}: {
  readonly counts: AlarmSeverityCounts
}): React.ReactElement {
  const { criticalCount, warningCount, infoCount } = counts
  if (criticalCount + warningCount + infoCount === 0) {
    return (
      <Group gap="xs">
        <IconCircleCheck
          size={14}
          style={GREEN_ICON_STYLE}
          aria-hidden="true"
        />
        <Text size="xs" c="dimmed">
          No active alarms
        </Text>
      </Group>
    )
  }
  return (
    <Group gap="md" justify="space-around">
      {criticalCount > 0 && (
        <Group gap="xs">
          <IconOctagonFilled
            size={12}
            color="var(--mantine-color-red-6)"
            aria-hidden="true"
          />
          <Text size="xs" fw={500}>
            {criticalCount} Critical
          </Text>
        </Group>
      )}
      {warningCount > 0 && (
        <Group gap="xs">
          <IconAlertTriangle
            size={12}
            color="var(--mantine-color-yellow-6)"
            aria-hidden="true"
          />
          <Text size="xs" fw={500}>
            {warningCount} Warning
          </Text>
        </Group>
      )}
      {infoCount > 0 && (
        <Group gap="xs">
          <IconInfoCircle
            size={12}
            color="var(--mantine-color-blue-6)"
            aria-hidden="true"
          />
          <Text size="xs" fw={500}>
            {infoCount} Info
          </Text>
        </Group>
      )}
    </Group>
  )
}

/** The severity counts from the dashboard stats' `alarmsBySeverity`. */
export function toAlarmSeverityCounts(
  alarmsBySeverity: Readonly<Record<string, number>>
): AlarmSeverityCounts {
  return {
    criticalCount: alarmsBySeverity['critical'] ?? 0,
    warningCount: alarmsBySeverity['warning'] ?? 0,
    infoCount: alarmsBySeverity['info'] ?? 0,
  }
}
