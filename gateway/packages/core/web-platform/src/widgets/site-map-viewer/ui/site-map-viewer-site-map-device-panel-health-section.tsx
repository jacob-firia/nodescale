// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * HealthSection — device health metrics for the site-map device panel.
 */

import { Group, Progress, Stack, Text } from '@mantine/core'
import { LampBadge } from '../../../shared/ui/lamp-badge'
import { RelativeTime } from '../../../shared/ui/relative-time'
import type { Timestamp } from '../../../shared/lib/timestamp'
import {
  toBatteryColorViewModel,
  toSignalColorViewModel,
} from '../model/site-map.presenters'

interface HealthSectionProps {
  readonly signalStrength: number | null
  readonly lastSeen: Timestamp | null
  readonly batterySoc: number | null
  readonly lampStatus: string | null
}

export function HealthSection({
  signalStrength,
  lastSeen,
  batterySoc,
  lampStatus,
}: HealthSectionProps) {
  return (
    <Stack gap="xs">
      {signalStrength != null && (
        <>
          <Text size="xs" c="dimmed" tt="uppercase">
            Mesh
          </Text>
          <Text
            ff="'JetBrains Mono', monospace"
            size="sm"
            c={toSignalColorViewModel(signalStrength)}
          >
            {signalStrength}%
          </Text>
        </>
      )}

      <Text size="xs" c="dimmed" tt="uppercase">
        Last Seen
      </Text>
      <Text size="sm">{lastSeen ? <RelativeTime ts={lastSeen} /> : '—'}</Text>

      {batterySoc != null && (
        <>
          <Text size="xs" c="dimmed" tt="uppercase">
            Battery
          </Text>
          <Group gap="xs" align="center">
            <Progress
              value={batterySoc}
              color={toBatteryColorViewModel(batterySoc)}
              size="sm"
              style={{ flex: 1 }}
            />
            <Text size="xs" ff="'JetBrains Mono', monospace">
              {batterySoc}%
            </Text>
          </Group>
        </>
      )}

      {lampStatus != null && (
        <>
          <Text size="xs" c="dimmed" tt="uppercase">
            Lamp
          </Text>
          <LampBadge status={lampStatus as 'R' | 'Y' | 'G' | 'Off'} size="sm" />
        </>
      )}
    </Stack>
  )
}
