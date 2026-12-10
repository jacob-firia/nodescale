// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Group, Skeleton, Stack, Text } from '@mantine/core'
import { MetricRow } from '@iot/ui/atoms'
import {
  useGatewaySettings,
  useSystemVersion,
} from '../../../entities/settings'
import { useGatewayStatus } from '../../../shared/lib'
import { ToneBadge } from '../../ui/ToneBadge'
import { TONE_COLOR } from '../../ui/tones'
import { toGatewayInfoViewModel } from './gateway-info.vm'
import { toSystemHealthViewModel, type MeshHealthVm } from './system-health.vm'

/**
 * The dashboard's Gateway and Mesh Network cards, condensed for the site map's
 * gateway panel: the same view models and queries (so the same cached
 * requests), as label/value rows under a section label instead of cards. The
 * panel shows the position itself, so the gateway's Location row is left out
 * here, as are the site notes and the mesh health bars.
 */
export function GatewayMapSummary(): ReactElement {
  const statusQuery = useGatewayStatus()
  const version = useSystemVersion().data
  const notes = useGatewaySettings().data?.siteNotes

  if (statusQuery.isPending) {
    return <Skeleton height={160} radius="sm" />
  }
  const status = statusQuery.data
  const gateway = toGatewayInfoViewModel(status, version, notes)
  const mesh = toSystemHealthViewModel(status)
  const gatewayRows = gateway.rows.filter(row => row.label !== 'Location')

  return (
    <Stack gap="md">
      {/* The panel's own title says Gateway; the site name heads it. */}
      <Stack gap={6}>
        <Text size="sm" fw={600}>
          {gateway.siteName}
        </Text>
        {gatewayRows.length === 0 ? (
          <Text size="sm" c="dimmed">
            Gateway status unavailable
          </Text>
        ) : (
          gatewayRows.map(row => (
            <MetricRow key={row.label} label={row.label}>
              <Text
                size="sm"
                fw={500}
                {...(row.mono ? { ff: 'monospace' } : {})}
              >
                {row.value}
              </Text>
            </MetricRow>
          ))
        )}
      </Stack>

      <Stack gap={6}>
        <SectionLabel>Mesh network</SectionLabel>
        {mesh.hasData && mesh.meshes.length > 0 ? (
          mesh.meshes.map(m => <MeshRows key={m.key} mesh={m} />)
        ) : (
          <Text size="sm" c="dimmed">
            {mesh.hasData ? 'No mesh is running' : 'System status unavailable'}
          </Text>
        )}
      </Stack>
    </Stack>
  )
}

function SectionLabel({ children }: { readonly children: string }) {
  return (
    <Text size="xs" c="dimmed" tt="uppercase">
      {children}
    </Text>
  )
}

/** One mesh: its link status, its two health figures, then its rows. */
function MeshRows({ mesh }: { readonly mesh: MeshHealthVm }): ReactElement {
  return (
    <Stack gap={6}>
      <Group justify="space-between" wrap="nowrap">
        <Text size="sm" fw={600}>
          {mesh.title ?? 'Link'}
        </Text>
        <ToneBadge tone={mesh.overallTone} label={mesh.overallLabel} />
      </Group>
      {mesh.metrics.map(metric => (
        <MetricRow key={metric.label} label={metric.label}>
          <Text
            size="sm"
            fw={500}
            c={metric.value === null ? 'dimmed' : TONE_COLOR[metric.tone]}
          >
            {metric.value === null ? '—' : `${metric.value}%`}
          </Text>
        </MetricRow>
      ))}
      {mesh.rows.map(row => (
        <MetricRow key={row.label} label={row.label}>
          <Text size="sm" fw={500}>
            {row.value}
          </Text>
        </MetricRow>
      ))}
    </Stack>
  )
}
