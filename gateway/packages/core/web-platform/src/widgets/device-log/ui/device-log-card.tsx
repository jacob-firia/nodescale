// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceLogCard: a node's own log, the WARNING-and-above records the gateway
 * reads from the node's ring.
 *
 * Shown on every device page. A node whose firmware keeps a tokenized log has
 * it read by the gateway as it polls; a node that keeps none never has a
 * record, so the card says so rather than vanishing: the gateway's
 * answer is the same empty list either way, and there is no per-device flag that
 * tells the two apart.
 *
 * While it is on screen the card rereads the log every 10 s, which also keeps
 * the gateway checking the node's log on every poll; "Read" polls the node at
 * once. Records show newest first: level, source, the node's time (or its
 * uptime, for a boot the gateway did not see), and the line in monospace, or
 * the token and raw arguments when the gateway's dictionary has no format for
 * it. Hovering the time shows when the gateway received it.
 */

import type { ReactElement } from 'react'
import {
  Badge,
  Button,
  ScrollArea,
  Stack,
  Table,
  Text,
  Tooltip,
} from '@mantine/core'
import { IconFileText, IconRefresh } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { useCan } from '../../../shared/hooks/use-can'
import { minimumRole, useRoleMayDo } from '../../../shared/lib/roles'

import {
  isDeviceLogUnavailable,
  useDeviceLog,
  useReadDeviceLogNow,
} from '../api/device-log.queries'
import {
  toDeviceLogViewModel,
  type DeviceLogRecordRow,
} from '../model/device-log.view'

const TITLE = 'Device Log'

const DEVICE_LOG_ROUTE = 'GET /api/v1/nodes/{node_id}/log'

/** The line a role below the log's own role sees in place of the log. */
export function deviceLogNeedsRole(): string {
  return `Reading this node's log needs the ${minimumRole(DEVICE_LOG_ROUTE)} role.`
}

// True of every node it can appear on: the gateway cannot tell a node with a
// quiet log from a node that keeps none, so the line names both.
export const DEVICE_LOG_EMPTY =
  'No log records from this node. A node that keeps a log sends its warnings here; a node that keeps none never shows a record.'

export const DEVICE_LOG_UNAVAILABLE = 'This gateway does not read node logs.'

function errorWords(error: unknown): string {
  if (typeof error === 'object' && error !== null) {
    const detail = (error as { readonly detail?: unknown }).detail
    if (typeof detail === 'string' && detail !== '') return detail
  }
  if (error instanceof Error && error.message !== '') return error.message
  return 'The gateway did not answer.'
}

function Message({ row }: { readonly row: DeviceLogRecordRow }): ReactElement {
  const line =
    row.text !== null ? (
      <Text size="xs" ff="monospace" style={{ overflowWrap: 'anywhere' }}>
        {row.text}
        {row.truncated && (
          <Text span size="xs" c="dimmed" inherit>
            {' '}
            (truncated)
          </Text>
        )}
      </Text>
    ) : (
      <Text
        size="xs"
        ff="monospace"
        c="dimmed"
        style={{ overflowWrap: 'anywhere' }}
      >
        <Text span size="xs" fs="italic" inherit>
          undecoded{' '}
        </Text>
        {row.raw}
      </Text>
    )
  if (row.alternatives.length === 0) return line
  return (
    <Tooltip
      multiline
      maw={420}
      label={`Token shared by other formats: ${row.alternatives.join(' | ')}`}
    >
      <div>{line}</div>
    </Tooltip>
  )
}

function RecordRow({
  row,
}: {
  readonly row: DeviceLogRecordRow
}): ReactElement {
  return (
    <Table.Tr>
      <Table.Td>
        <Badge
          size="xs"
          variant="light"
          color={row.levelColor}
          radius="sm"
          miw={76}
        >
          {row.level}
        </Badge>
      </Table.Td>
      <Table.Td>
        <Text size="xs" c="dimmed">
          {row.source}
        </Text>
      </Table.Td>
      <Table.Td style={{ whiteSpace: 'nowrap' }}>
        <Tooltip label={row.receivedTitle}>
          <Text size="xs" style={{ fontVariantNumeric: 'tabular-nums' }}>
            {row.when}
          </Text>
        </Tooltip>
      </Table.Td>
      <Table.Td>
        <Message row={row} />
      </Table.Td>
    </Table.Tr>
  )
}

export function DeviceLogCard({
  nodeId,
}: {
  readonly nodeId: string
}): ReactElement {
  const query = useDeviceLog(nodeId)
  const readNow = useReadDeviceLogNow(nodeId)
  const unavailable = isDeviceLogUnavailable(query.error)
  const canRead = useCan('POST /api/v1/nodes/{node_id}/log/read')
  const mayReadLog = useRoleMayDo(DEVICE_LOG_ROUTE)

  // A viewer is not offered Read at all: a button they can never press only
  // adds noise, and the card's empty line already says what Read would do.
  const action = canRead ? (
    <Button
      size="xs"
      variant="light"
      leftSection={<IconRefresh size={14} aria-hidden="true" />}
      loading={readNow.isPending}
      disabled={unavailable}
      aria-label="Read the device log"
      onClick={() => readNow.mutate()}
    >
      Read
    </Button>
  ) : undefined

  // A role the gateway refuses the log is never sent to fetch it, so the query
  // never runs: say who may read it rather than load forever.
  if (!mayReadLog) {
    return (
      <InfoCard title={TITLE} icon={IconFileText}>
        <Text size="sm" c="dimmed">
          {deviceLogNeedsRole()}
        </Text>
      </InfoCard>
    )
  }

  if (query.isPending && !query.isError) {
    return <InfoCard title={TITLE} icon={IconFileText} loading />
  }

  if (!query.data) {
    return (
      <InfoCard title={TITLE} icon={IconFileText} actions={action}>
        <Text size="sm" c="dimmed">
          {unavailable
            ? DEVICE_LOG_UNAVAILABLE
            : `The log could not be read: ${errorWords(query.error)}`}
        </Text>
      </InfoCard>
    )
  }

  const vm = toDeviceLogViewModel(query.data)

  return (
    <InfoCard
      title={TITLE}
      icon={IconFileText}
      actions={action}
      footer={
        <Text size="xs" c="dimmed" title={vm.footer.detail}>
          {vm.footer.line}
        </Text>
      }
    >
      <Stack gap="xs">
        {readNow.isError && (
          <Text size="xs" c="red">
            Read failed: {errorWords(readNow.error)}
          </Text>
        )}
        {vm.isEmpty ? (
          <Text size="sm" c="dimmed">
            {DEVICE_LOG_EMPTY}
          </Text>
        ) : (
          <ScrollArea.Autosize mah={360} type="auto">
            <Table
              verticalSpacing={2}
              horizontalSpacing="xs"
              fz="xs"
              aria-label="Log records"
            >
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Level</Table.Th>
                  <Table.Th>Source</Table.Th>
                  <Table.Th>Time</Table.Th>
                  <Table.Th>Message</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {vm.rows.map(row =>
                  row.kind === 'record' ? (
                    <RecordRow key={row.key} row={row} />
                  ) : (
                    <Table.Tr key={row.key}>
                      <Table.Td colSpan={4}>
                        <Text size="xs" c="dimmed" ta="center" fs="italic">
                          {row.label}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  )
                )}
              </Table.Tbody>
            </Table>
          </ScrollArea.Autosize>
        )}
      </Stack>
    </InfoCard>
  )
}
