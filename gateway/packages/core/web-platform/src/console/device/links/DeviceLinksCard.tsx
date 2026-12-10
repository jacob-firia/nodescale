// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Badge, Box, Group, Stack, Table, Text } from '@mantine/core'
import { IconPlugConnected } from '@tabler/icons-react'
import { InfoCard, MetricRow } from '@iot/ui/atoms'

import { cellValue, ValueText } from '../value-text'

import type { DeviceLinkRow } from './links.vm'

const TITLE = 'Links'

const COLUMNS = ['Mesh', 'Link MAC', 'Address', 'State', 'Last heard'] as const

/**
 * Which radio, on which mesh, the device is reached through: the active link,
 * and any it has moved off. One device keeps one record when it changes mesh,
 * so a move shows here rather than as a second device.
 *
 * A table from a desktop width; below it each link stacks as its own block of
 * label and value rows, so a phone never scrolls sideways to read an address.
 */
export function DeviceLinksCard({
  rows,
  loading,
  failed,
}: {
  readonly rows: ReadonlyArray<DeviceLinkRow>
  readonly loading: boolean
  readonly failed: boolean
}): ReactElement {
  return (
    <section aria-label={TITLE} style={{ minWidth: 0 }}>
      <InfoCard title={TITLE} icon={IconPlugConnected} loading={loading}>
        {failed ? (
          <Text size="sm" c="dimmed">
            The device&apos;s links could not be read.
          </Text>
        ) : rows.length === 0 ? (
          <Text size="sm" c="dimmed">
            The device has not registered with the gateway yet.
          </Text>
        ) : (
          <>
            <Box visibleFrom="md">
              <Table striped verticalSpacing={4} fz="sm">
                <Table.Thead>
                  <Table.Tr>
                    {COLUMNS.map(c => (
                      <Table.Th key={c}>{c}</Table.Th>
                    ))}
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {rows.map(row => (
                    <Table.Tr key={row.key}>
                      <Table.Td>{row.mesh}</Table.Td>
                      <Table.Td ff="monospace">
                        {cellValue(row.linkMac)}
                      </Table.Td>
                      <Table.Td ff="monospace">
                        {cellValue(row.address)}
                      </Table.Td>
                      <Table.Td>
                        <StateBadge row={row} />
                      </Table.Td>
                      <Table.Td style={{ fontVariantNumeric: 'tabular-nums' }}>
                        {cellValue(row.lastHeard)}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Box>
            <Stack gap="md" hiddenFrom="md">
              {rows.map(row => (
                <Stack key={row.key} gap="xs">
                  <Group justify="space-between" wrap="nowrap">
                    <Text size="sm" fw={600}>
                      {row.mesh}
                    </Text>
                    <StateBadge row={row} />
                  </Group>
                  <MetricRow label="Link MAC">
                    <ValueText mono value={row.linkMac} />
                  </MetricRow>
                  <MetricRow label="Address">
                    <ValueText mono value={row.address} />
                  </MetricRow>
                  <MetricRow label="Last heard">
                    <ValueText value={row.lastHeard} />
                  </MetricRow>
                </Stack>
              ))}
            </Stack>
          </>
        )}
      </InfoCard>
    </section>
  )
}

function StateBadge({ row }: { readonly row: DeviceLinkRow }): ReactElement {
  return (
    <Badge size="sm" variant="light" color={row.active ? 'green' : 'gray'}>
      {row.state}
    </Badge>
  )
}
