// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Group, Progress, Stack, Text } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { ToneBadge } from '../../ui/ToneBadge'
import { TONE_COLOR } from '../../ui/tones'
import type { FirmwareRolloutViewModel } from './firmware-rollout.vm'

export interface FirmwareRolloutCardProps {
  readonly vm: FirmwareRolloutViewModel
  readonly loading?: boolean
}

/** Tier-3 OTA card: in-flight and recent firmware rollouts with progress. */
export function FirmwareRolloutCard({
  vm,
  loading,
}: FirmwareRolloutCardProps): ReactElement {
  if (loading) {
    return (
      <InfoCard
        title="Firmware Rollouts"
        icon={IconDownload}
        iconAccent
        loading
      />
    )
  }
  return (
    <InfoCard
      title="Firmware Rollouts"
      {...(vm.summaryLabel ? { subtitle: vm.summaryLabel } : {})}
      icon={IconDownload}
      iconAccent
    >
      {vm.isEmpty ? (
        <Text size="sm" c="dimmed">
          No firmware rollouts
        </Text>
      ) : (
        <Stack gap="md">
          {vm.rows.map(row => (
            <Stack key={row.id} gap={4}>
              <Group justify="space-between" gap="xs" wrap="nowrap">
                <Text size="sm" fw={500} truncate>
                  {row.targetsLabel}
                </Text>
                <ToneBadge tone={row.tone} label={row.statusLabel} />
              </Group>
              <Progress
                value={row.progressPct}
                color={TONE_COLOR[row.tone] ?? 'blue'}
                size="sm"
                radius="sm"
                aria-label={`Rollout progress ${row.progressPct}%`}
              />
              <Group justify="space-between" gap="xs">
                <Text size="xs" c="dimmed">
                  {row.devicesLabel +
                    (row.stageLabel ? ` · ${row.stageLabel}` : '')}
                </Text>
                {row.failuresLabel && (
                  <Text size="xs" c="red.6">
                    {row.failuresLabel}
                  </Text>
                )}
              </Group>
            </Stack>
          ))}
        </Stack>
      )}
    </InfoCard>
  )
}
