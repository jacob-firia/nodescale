// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState, type ReactElement } from 'react'
import { Divider, Modal, Stack, Text, UnstyledButton } from '@mantine/core'
import { IconServer } from '@tabler/icons-react'
import { InfoCard, MetricRow } from '@iot/ui/atoms'
import type { GatewayInfoViewModel } from './gateway-info.vm'

export interface GatewayInfoCardProps {
  readonly vm: GatewayInfoViewModel
  readonly loading?: boolean
}

/**
 * Tier-2 identity card: site name, version / uptime / location, and the site
 * notes at the foot, cut to a few lines; clicking them opens them in full.
 */
export function GatewayInfoCard({
  vm,
  loading,
}: GatewayInfoCardProps): ReactElement {
  if (loading) {
    return <InfoCard title="Gateway" icon={IconServer} iconAccent loading />
  }
  return (
    <InfoCard
      title="Gateway"
      subtitle={vm.siteName}
      icon={IconServer}
      iconAccent
    >
      {vm.rows.length === 0 ? (
        <Text size="sm" c="dimmed">
          Gateway status unavailable
        </Text>
      ) : (
        <Stack gap="xs">
          {vm.rows.map(row => (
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
      )}
      {vm.notes && <SiteNotes notes={vm.notes} siteName={vm.siteName} />}
    </InfoCard>
  )
}

function SiteNotes({
  notes,
  siteName,
}: {
  readonly notes: string
  readonly siteName: string
}): ReactElement {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Divider my="sm" />
      <Text size="xs" c="dimmed" tt="uppercase" fw={600} mb={4}>
        Site notes
      </Text>
      <UnstyledButton
        onClick={() => setOpen(true)}
        aria-label="Show the site notes in full"
        w="100%"
      >
        <Text size="sm" lineClamp={3} style={{ whiteSpace: 'pre-wrap' }}>
          {notes}
        </Text>
      </UnstyledButton>
      <Modal
        opened={open}
        onClose={() => setOpen(false)}
        title={`Site notes: ${siteName}`}
        centered
        size="lg"
      >
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {notes}
        </Text>
      </Modal>
    </>
  )
}
