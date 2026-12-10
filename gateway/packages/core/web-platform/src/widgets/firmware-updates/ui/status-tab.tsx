// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Status tab: what is being updated now, and the last ten that were.
 *
 * What is updating sits in the "Updates in Progress" card. With nothing
 * updating, the card says so and offers Start an update; a role that can't
 * start one reads why instead, and that the Update and Config tabs still open
 * to look at.
 *
 * Two compact tables, one row per update whichever way it was sent: a
 * multicast (MCAST, on one mesh) or a TFTP rollout. A row opens the update's
 * own screen.
 */

import type { ReactElement } from 'react'
import {
  Anchor,
  Box,
  Button,
  Group,
  Progress,
  Skeleton,
  Stack,
  Table,
  Text,
  Title,
  Tooltip,
} from '@mantine/core'
import { IconActivity, IconUpload } from '@tabler/icons-react'
import { Link, useNavigate } from 'react-router-dom'
import { InfoCard } from '@iot/ui/atoms'
import { EmptyState } from '@iot/ui/widgets/query-card'

import type { ServedTargets } from '../../../entities/firmware'
import { useCan } from '../../../shared/hooks/use-can'
import { DisabledReason } from '../../../shared/ui/disabled-reason'

import { errorWords } from '../api/firmware-api'
import {
  useMulticastUpdate,
  useRollouts,
} from '../api/firmware-updates.queries'
import {
  RECENT_LIMIT,
  toStatusTables,
  type StatusRow,
} from '../model/status-view'
import { ErrorNote, StatusBadge, firmwarePaths } from './firmware-parts'

/** Every update starts from the Update tab, as a TFTP rollout or a multicast; both need an operator. */
const START_OPERATION = 'POST /api/v1/firmware/rollouts'

function rowPath(row: StatusRow): string {
  return row.kind === 'broadcast'
    ? firmwarePaths.broadcast
    : firmwarePaths.rollout(row.id)
}

function UpdateTable({
  rows,
  withProgress,
  label,
}: {
  readonly rows: readonly StatusRow[]
  readonly withProgress: boolean
  readonly label: string
}): ReactElement {
  const navigate = useNavigate()
  return (
    <Table.ScrollContainer minWidth={720}>
      <Table
        aria-label={label}
        verticalSpacing={4}
        horizontalSpacing="sm"
        highlightOnHover
        style={{ whiteSpace: 'nowrap' }}
      >
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Image</Table.Th>
            <Table.Th>Transport</Table.Th>
            <Table.Th>Status</Table.Th>
            {withProgress && <Table.Th>Progress</Table.Th>}
            <Table.Th>Nodes</Table.Th>
            <Table.Th>Started</Table.Th>
            <Table.Th>ID</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map(row => (
            <Table.Tr
              key={row.key}
              style={{ cursor: 'pointer' }}
              onClick={() => navigate(rowPath(row))}
            >
              <Table.Td>
                <Anchor
                  component={Link}
                  to={rowPath(row)}
                  size="sm"
                  fw={500}
                  onClick={e => e.stopPropagation()}
                >
                  {row.image}
                </Anchor>
              </Table.Td>
              <Table.Td>
                <Text size="sm">
                  {row.transport}
                  {row.mesh && (
                    <Text span size="sm" c="dimmed">
                      {' '}
                      · {row.mesh}
                    </Text>
                  )}
                </Text>
              </Table.Td>
              <Table.Td>
                <StatusBadge status={row.status} />
              </Table.Td>
              {withProgress && (
                <Table.Td>
                  <Tooltip
                    label={row.detail}
                    disabled={row.detail === null}
                    withArrow
                  >
                    <Group gap="xs" wrap="nowrap">
                      <Progress
                        value={row.progress}
                        color={
                          row.kind === 'broadcast' ? 'indigo' : row.status.color
                        }
                        size="sm"
                        radius="sm"
                        w={100}
                        aria-label={`${row.image}: ${row.progress}%`}
                      />
                      <Text
                        size="xs"
                        style={{ fontVariantNumeric: 'tabular-nums' }}
                      >
                        {row.progress}%
                      </Text>
                    </Group>
                  </Tooltip>
                </Table.Td>
              )}
              <Table.Td>
                <Text size="sm">{row.nodes}</Text>
              </Table.Td>
              <Table.Td>
                <Tooltip label={row.createdAt.format('datetime')} withArrow>
                  <Text size="sm" c="dimmed">
                    {row.createdAt.relative()}
                  </Text>
                </Tooltip>
              </Table.Td>
              <Table.Td>
                <Text size="xs" c="dimmed" ff="monospace">
                  {row.id.slice(0, 8)}
                </Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

export function StatusTab({
  served,
}: {
  readonly served: ServedTargets
}): ReactElement {
  const rollouts = useRollouts()
  const broadcast = useMulticastUpdate()
  const tables = toStatusTables(rollouts.data ?? [], broadcast.data ?? null, served)
  const loading = rollouts.isPending || broadcast.isPending
  const idle = !loading && tables.inProgress.length === 0
  const canStart = useCan(START_OPERATION)

  return (
    <Stack gap="lg" pt="md">
      {(rollouts.error || broadcast.error) && (
        <ErrorNote title="The gateway could not list its updates">
          {errorWords(rollouts.error ?? broadcast.error)}
        </ErrorNote>
      )}

      {/* Empty, the card keeps to a reading width; with updates it takes the
          room their table needs. */}
      <Box maw={idle ? 720 : undefined}>
        <InfoCard
          title="Updates in Progress"
          icon={IconActivity}
          iconAccent
          p="lg"
        >
          {loading ? (
            <Skeleton h={60} radius="sm" />
          ) : idle ? (
            <EmptyState message="No firmware or application is being sent to your devices right now.">
              {canStart ? (
                <Button
                  component={Link}
                  to={firmwarePaths.newUpdate}
                  leftSection={<IconUpload size={16} aria-hidden="true" />}
                >
                  Start an update
                </Button>
              ) : (
                <Box maw={520}>
                  <DisabledReason
                    operation={START_OPERATION}
                    action="start an update"
                    followedBy="The Update and Config tabs open read-only."
                  />
                </Box>
              )}
            </EmptyState>
          ) : (
            <UpdateTable
              rows={tables.inProgress}
              withProgress
              label="In progress"
            />
          )}
        </InfoCard>
      </Box>

      {!loading && tables.recent.length > 0 && (
        <Stack gap="xs">
          <Group justify="space-between" align="baseline">
            <Title order={3} fz="lg">
              Recent
            </Title>
            <Text size="xs" c="dimmed">
              The last {RECENT_LIMIT}
            </Text>
          </Group>
          <UpdateTable
            rows={tables.recent}
            withProgress={false}
            label="Recent"
          />
        </Stack>
      )}
    </Stack>
  )
}
