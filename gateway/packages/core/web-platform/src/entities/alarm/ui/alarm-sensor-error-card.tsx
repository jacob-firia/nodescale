// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmSensorErrorCard Component
 *
 * Displays a warning banner when sensor errors are present.
 */

import { Alert, Text, Stack } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'

interface AlarmSensorErrorCardProps {
  alarm: Alarm
}

export function AlarmSensorErrorCard({
  alarm,
}: AlarmSensorErrorCardProps): React.ReactElement | null {
  if (!alarm.hasSensorError || alarm.sensorErrors.length === 0) {
    return null
  }

  const errorChannels = alarm.sensorErrors.join(', ')

  return (
    <Alert color="yellow" icon={<IconAlertTriangle size={20} />}>
      <Stack gap="xs">
        <Text fw={500}>Sensor Error Detected</Text>
        <Text size="sm">
          Error on channel{alarm.sensorErrors.length > 1 ? 's' : ''}:{' '}
          {errorChannels}
        </Text>
      </Stack>
    </Alert>
  )
}
