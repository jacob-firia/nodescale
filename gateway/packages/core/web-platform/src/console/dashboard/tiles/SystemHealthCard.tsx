// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Group, Stack, Text } from '@mantine/core'
import { IconTopologyRing } from '@tabler/icons-react'
import { HealthBar, InfoCard, MetricRow } from '@iot/ui/atoms'
import type { HealthBarProps } from '@iot/ui/atoms'
import { StatusChips } from './StatusChips'
import { ToneBadge } from '../../ui/ToneBadge'
import { TONE_COLOR } from '../../ui/tones'
import type { MeshHealthVm, SystemHealthViewModel } from './system-health.vm'
import type { ServiceStatusVm } from './network-status.vm'

type HealthBarItem = HealthBarProps['items'][number]

export interface SystemHealthCardProps {
  readonly vm: SystemHealthViewModel
  /** The gateway's links (cloud, VPN, each radio), as chips at the card's foot. */
  readonly links?: readonly ServiceStatusVm[]
  readonly loading?: boolean
}

/**
 * Mesh Network card (poller/mesh health): per mesh, its badge + bar metrics +
 * context rows, then the gateway's links as status chips.
 */
export function SystemHealthCard({
  vm,
  links = [],
  loading,
}: SystemHealthCardProps): ReactElement {
  if (loading) {
    return (
      <InfoCard
        title="Mesh Network"
        icon={IconTopologyRing}
        iconAccent
        loading
      />
    )
  }

  // One mesh carries its badge in the card header, as the card always has;
  // with two, each section carries its own and the header carries none.
  const [only] = vm.meshes.length === 1 ? vm.meshes : []

  return (
    <InfoCard
      title="Mesh Network"
      icon={IconTopologyRing}
      iconAccent
      actions={
        only ? (
          <ToneBadge tone={only.overallTone} label={only.overallLabel} />
        ) : undefined
      }
    >
      {vm.hasData && vm.meshes.length > 0 ? (
        <Stack gap="lg">
          {vm.meshes.map(mesh => (
            <MeshHealth key={mesh.key} mesh={mesh} />
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          {vm.hasData ? 'No mesh is running' : 'System status unavailable'}
        </Text>
      )}
      <StatusChips items={links} />
    </InfoCard>
  )
}

function MeshHealth({ mesh }: { readonly mesh: MeshHealthVm }): ReactElement {
  const items: HealthBarItem[] = mesh.metrics.map(metric => ({
    label: metric.label,
    value: metric.value,
    color: TONE_COLOR[metric.tone] ?? 'gray',
  }))

  return (
    <Stack gap="md">
      {mesh.title && (
        <Group justify="space-between">
          <Text size="sm" fw={600}>
            {mesh.title}
          </Text>
          <ToneBadge tone={mesh.overallTone} label={mesh.overallLabel} />
        </Group>
      )}
      <HealthBar items={items} />
      <Stack gap="xs">
        {mesh.rows.map(row => (
          <MetricRow key={row.label} label={row.label}>
            <Text size="sm" fw={500}>
              {row.value}
            </Text>
          </MetricRow>
        ))}
      </Stack>
    </Stack>
  )
}
