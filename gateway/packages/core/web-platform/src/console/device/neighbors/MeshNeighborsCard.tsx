// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Button, Code, Stack, Table, Text } from '@mantine/core'
import { IconAffiliate, IconRefresh } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'

import {
  toNeighborRows,
  toThreadNeighborRows,
  type NeighborReport,
} from './neighbors.vm'

/** What the card has to show: nothing read yet, a read in flight, or a result. */
export type MeshNeighborsState =
  | { readonly status: 'idle' }
  | { readonly status: 'reading' }
  | { readonly status: 'failed'; readonly errorLine: string }
  | {
      readonly status: 'read'
      readonly report: NeighborReport
      /** "Read 12:04:31 · 840 ms". */
      readonly caption: string
    }

const TITLE = 'Mesh Neighbors'

const COLUMNS = [
  'Type',
  'MAC',
  'RPL rank',
  'ETX',
  'RSL in (dBm)',
  'RSL out (dBm)',
  'RSSI last (dBm)',
  'Lifetime (s)',
] as const

function NeighborTable({
  report,
}: {
  readonly report: Extract<NeighborReport, { kind: 'neighbors' }>
}): ReactElement {
  if (report.neighbors.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        The node has no Wi-SUN neighbors.
      </Text>
    )
  }
  return (
    <Table.ScrollContainer minWidth={720}>
      <Table striped verticalSpacing={4} fz="sm">
        <Table.Thead>
          <Table.Tr>
            {COLUMNS.map(c => (
              <Table.Th
                key={c}
                ta={c === 'Type' || c === 'MAC' ? 'left' : 'right'}
              >
                {c}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {toNeighborRows(report.neighbors).map(row => (
            <Table.Tr key={row.key}>
              <Table.Td>{row.type}</Table.Td>
              <Table.Td ff="monospace">{row.mac}</Table.Td>
              {[
                row.rank,
                row.etx,
                row.rslIn,
                row.rslOut,
                row.rssi,
                row.lifetime,
              ].map((value, i) => (
                <Table.Td
                  key={i}
                  ta="right"
                  style={{ fontVariantNumeric: 'tabular-nums' }}
                >
                  {value}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

const THREAD_COLUMNS = [
  'Role',
  'RLOC16',
  'Extended address',
  'Avg RSSI (dBm)',
  'Last RSSI (dBm)',
  'LQ in',
  'Last heard (s)',
] as const

function ThreadNeighborTable({
  report,
}: {
  readonly report: Extract<NeighborReport, { kind: 'thread-neighbors' }>
}): ReactElement {
  if (report.neighbors.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        The node has no Thread neighbors.
      </Text>
    )
  }
  const left = new Set<string>(['Role', 'RLOC16', 'Extended address'])
  return (
    <Table.ScrollContainer minWidth={640}>
      <Table striped verticalSpacing={4} fz="sm">
        <Table.Thead>
          <Table.Tr>
            {THREAD_COLUMNS.map(c => (
              <Table.Th key={c} ta={left.has(c) ? 'left' : 'right'}>
                {c}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {toThreadNeighborRows(report.neighbors).map(row => (
            <Table.Tr key={row.key}>
              <Table.Td>{row.role}</Table.Td>
              <Table.Td ff="monospace">{row.rloc16}</Table.Td>
              <Table.Td ff="monospace">{row.extAddr}</Table.Td>
              {[row.avgRssi, row.lastRssi, row.lqIn, row.age].map(
                (value, i) => (
                  <Table.Td
                    key={i}
                    ta="right"
                    style={{ fontVariantNumeric: 'tabular-nums' }}
                  >
                    {value}
                  </Table.Td>
                )
              )}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

function Result({ report }: { readonly report: NeighborReport }): ReactElement {
  switch (report.kind) {
    case 'neighbors':
      return <NeighborTable report={report} />
    case 'thread-neighbors':
      return <ThreadNeighborTable report={report} />
    case 'no-network':
      return (
        <Text size="sm" c="dimmed">
          The node is not on a mesh network.
        </Text>
      )
    case 'unparsed':
      return (
        <Code block style={{ whiteSpace: 'pre-wrap' }}>
          {report.raw || '(no response from device)'}
        </Code>
      )
  }
}

/**
 * The node's mesh neighbors. On Wi-SUN: its parent, alternate parents and
 * children, with the link quality each way. On Thread: the routers and
 * children it hears, with their signal and how long ago. Read on demand (it is
 * a command, not a reported property), so the card waits for the Read button.
 */
export function MeshNeighborsCard({
  state,
  isOnline,
  canRead = true,
  onRead,
}: {
  readonly state: MeshNeighborsState
  readonly isOnline: boolean
  /** False for a role the gateway would refuse the read. */
  readonly canRead?: boolean
  readonly onRead: () => void
}): ReactElement {
  const reading = state.status === 'reading'
  return (
    <section aria-label={TITLE} style={{ minWidth: 0 }}>
      <InfoCard
        title={TITLE}
        icon={IconAffiliate}
        {...(state.status === 'read' ? { subtitle: state.caption } : {})}
        // A viewer is not offered Read: the idle line says no table has been read.
        actions={
          canRead && (
            <Button
              size="xs"
              variant="light"
              leftSection={<IconRefresh size={14} />}
              onClick={onRead}
              loading={reading}
              disabled={!isOnline}
            >
              Read
            </Button>
          )
        }
      >
        <Stack gap="xs">
          {state.status === 'idle' && (
            <Text size="sm" c="dimmed">
              {!canRead
                ? 'No neighbor table has been read from this node.'
                : isOnline
                  ? 'Read asks the node for its neighbor table over the mesh.'
                  : 'The device is offline; its neighbors can be read once it is back.'}
            </Text>
          )}
          {reading && (
            <Text size="sm" c="dimmed">
              Asking the node…
            </Text>
          )}
          {state.status === 'failed' && (
            <Text size="sm" c="red" ff="monospace">
              {state.errorLine}
            </Text>
          )}
          {state.status === 'read' && <Result report={state.report} />}
        </Stack>
      </InfoCard>
    </section>
  )
}
