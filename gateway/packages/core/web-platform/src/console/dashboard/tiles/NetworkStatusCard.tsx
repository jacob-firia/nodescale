// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Stack, Text } from '@mantine/core'
import { IconNetwork } from '@tabler/icons-react'
import { InfoCard, MetricRow } from '@iot/ui/atoms'
import type { LanRowVm } from './network-status.vm'

export interface NetworkStatusCardProps {
  /** The gateway host's LAN; empty says it is unavailable. */
  readonly lan: readonly LanRowVm[]
  readonly loading?: boolean
}

/**
 * Network card: the gateway host's LAN (its name, the link that carries its
 * default route, that link's address, the router). The gateway's links to the
 * cloud, the VPN and each radio are chips on the Mesh Network card.
 */
export function NetworkStatusCard({
  lan,
  loading,
}: NetworkStatusCardProps): ReactElement {
  if (loading) {
    return <InfoCard title="Network" icon={IconNetwork} iconAccent loading />
  }
  return (
    <InfoCard title="Network" icon={IconNetwork} iconAccent>
      {lan.length > 0 ? (
        <Stack gap="xs">
          {lan.map(row => (
            <MetricRow key={row.label} label={row.label}>
              <Text
                size="sm"
                fw={500}
                {...(row.mono ? { ff: 'monospace' } : {})}
              >
                {row.value}
              </Text>
            </MetricRow>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          Network details unavailable
        </Text>
      )}
    </InfoCard>
  )
}
