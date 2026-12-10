// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One rollout: an update sent node by node, or a broadcast being applied.
 *
 * The progress and the counts, then every node with its steps (a step per
 * kind sent: "Downloading", "Rejoining mesh…", "On trial run") and, where one
 * failed, why, in words. Pause, resume, retry the failed nodes and cancel are
 * the actions; a rollout created elsewhere with approval gates can be
 * approved here too.
 */

import { useState, type ReactElement } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert,
  Button,
  Card,
  Group,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Text,
} from '@mantine/core'
import { modals } from '@mantine/modals'

import { formatTargetsLabel } from '../../../entities/firmware'
import { useRoleMayDo } from '../../../shared/lib/roles'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import { errorWords } from '../api/firmware-api'
import {
  useRolloutAction,
  useStartRollout,
  type RolloutAction,
} from '../api/firmware-updates.mutations'
import {
  useRollout,
  useRolloutDevices,
  useServedTargets,
} from '../api/firmware-updates.queries'
import { toRolloutRequest } from '../model/update-plan'
import {
  failedIds,
  rolloutActions,
  rolloutCountsLabel,
  rolloutStatus,
  toDeviceRows,
  type DeviceRow,
} from '../model/rollout-view'
import {
  ErrorNote,
  ProgressLine,
  ScreenHeading,
  StatusBadge,
  firmwarePaths,
} from './firmware-parts'

function Count({
  label,
  value,
  color,
}: {
  readonly label: string
  readonly value: number
  readonly color?: string
}): ReactElement {
  return (
    <Card withBorder radius="sm" p="sm">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="xl" fw={600} {...(color ? { c: color } : {})}>
        {value}
      </Text>
    </Card>
  )
}

function DeviceSteps({ row }: { readonly row: DeviceRow }): ReactElement {
  return (
    <Stack gap={6}>
      {row.steps.map(step => (
        <Stack key={step.processor} gap={2}>
          <Group gap="xs" wrap="nowrap">
            <Text size="sm" fw={500} w={44}>
              {step.processorLabel}
            </Text>
            <Text size="sm" c="dimmed">
              {step.change}
            </Text>
            <StatusBadge status={step.status} />
            {step.attempt && (
              <Text size="xs" c="dimmed">
                {step.attempt}
              </Text>
            )}
          </Group>
          {step.error && (
            <Text size="sm" c="red" pl={52}>
              {step.error}
            </Text>
          )}
          {step.errorDetail && (
            <Text size="xs" c="dimmed" pl={52}>
              {step.errorDetail}
            </Text>
          )}
        </Stack>
      ))}
    </Stack>
  )
}

export function RolloutDetail({
  rolloutId,
}: {
  readonly rolloutId: string
}): ReactElement {
  const rollout = useRollout(rolloutId)
  const devices = useRolloutDevices(rolloutId)
  const servedQuery = useServedTargets()
  // Without the list (the gateway could not give it), kinds read by their ids.
  const served = servedQuery.data ?? []
  const act = useRolloutAction(rolloutId)
  const again = useStartRollout()
  const navigate = useNavigate()
  const [actionError, setActionError] = useState<string | null>(null)
  const mayPause = useRoleMayDo('POST /api/v1/firmware/rollouts/{rollout_id}/pause')
  const mayResume = useRoleMayDo('POST /api/v1/firmware/rollouts/{rollout_id}/resume')
  const mayRetry = useRoleMayDo('POST /api/v1/firmware/rollouts/{rollout_id}/retry-failed')
  const mayApprove = useRoleMayDo(
    'POST /api/v1/firmware/rollouts/{rollout_id}/approve-next-stage'
  )
  const mayCancel = useRoleMayDo('POST /api/v1/firmware/rollouts/{rollout_id}/cancel')
  const mayStart = useRoleMayDo('POST /api/v1/firmware/rollouts')

  if (rollout.error) {
    return (
      <Stack gap="md">
        <ScreenHeading title="Update" />
        <ErrorNote title="The gateway could not show this update">
          {errorWords(rollout.error)}
        </ErrorNote>
      </Stack>
    )
  }
  if (rollout.isPending || servedQuery.isPending) {
    return (
      <Stack gap="md">
        <ScreenHeading title="Update" />
        <Skeleton h={200} radius="sm" />
      </Stack>
    )
  }

  const r = rollout.data
  const status = rolloutStatus(r)
  const actions = rolloutActions(r)
  const rows = devices.data ? toDeviceRows(devices.data, r, served) : []
  const progress = Math.max(0, Math.min(100, Math.round(r.overallProgress)))

  const run = (action: RolloutAction): void => {
    setActionError(null)
    act.mutate(action, { onError: e => setActionError(errorWords(e)) })
  }
  const confirmCancel = (): void => {
    modals.openConfirmModal({
      title: 'Cancel this update?',
      children: (
        <Text size="sm">
          Nodes not yet started are left as they are. A node already
          installing finishes what it is doing.
        </Text>
      ),
      labels: { confirm: 'Cancel update', cancel: 'Keep going' },
      confirmProps: { color: 'red' },
      onConfirm: () => run('cancel'),
    })
  }

  return (
    <Stack gap="md">
      <ScreenHeading
        title={formatTargetsLabel(r.firmwareTargets, ', ', served)}
        actions={<StatusBadge status={status} />}
      />
      <Text size="sm" c="dimmed">
        Started {r.createdAt.relative()} by {r.createdBy}
      </Text>
      <RestrictionNotice operation="POST /api/v1/firmware/rollouts/{rollout_id}/cancel" />

      {actions.canApprove && (
        <Alert color="yellow" title="Waiting for your approval">
          <Stack gap="xs">
            <Text size="sm">
              Stage {r.currentStage + 1} of {r.stagePercentages.length} is done.
              The next stage starts when you approve it.
            </Text>
            {mayApprove && (
              <Group>
                <Button
                  size="xs"
                  onClick={() => run('approve-next-stage')}
                  loading={act.isPending}
                >
                  Approve the next stage
                </Button>
              </Group>
            )}
          </Stack>
        </Alert>
      )}

      <Card withBorder radius="sm" p="md">
        <Stack gap="sm">
          <Group justify="space-between">
            <Text size="sm">
              {rolloutCountsLabel({
                devicesCompleted: r.devicesCompleted,
                devicesFailed: r.devicesFailed,
                totalDevices: r.nodeIds.length,
              })}
            </Text>
            <Text size="sm" fw={500}>
              {progress}%
            </Text>
          </Group>
          <ProgressLine
            value={progress}
            color={status.color}
            label={`Update progress ${progress}%`}
          />
          <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="sm">
            <Count label="Done" value={r.devicesCompleted} color="green" />
            <Count label="Working" value={r.devicesInProgress} />
            <Count
              label="Failed"
              value={r.devicesFailed}
              {...(r.devicesFailed > 0 ? { color: 'red' } : {})}
            />
            <Count label="Nodes" value={r.nodeIds.length} />
          </SimpleGrid>
          <Group gap="xs">
            {actions.canPause && mayPause && (
              <Button variant="default" size="xs" onClick={() => run('pause')} loading={act.isPending}>
                Pause
              </Button>
            )}
            {actions.canResume && mayResume && (
              <Button size="xs" onClick={() => run('resume')} loading={act.isPending}>
                Resume
              </Button>
            )}
            {actions.canRetryFailed && mayRetry && (
              <Button
                variant="default"
                size="xs"
                onClick={() => run('retry-failed')}
                loading={act.isPending}
              >
                Retry the {r.devicesFailed} failed
              </Button>
            )}
            {actions.canSendAgain && mayStart && failedIds(rows).length > 0 && (
              <Button
                variant="default"
                size="xs"
                loading={again.isPending}
                onClick={() => {
                  setActionError(null)
                  again.mutate(
                    toRolloutRequest(r.firmwareTargets, failedIds(rows)),
                    {
                      onSuccess: id => navigate(firmwarePaths.rollout(id)),
                      onError: e => setActionError(errorWords(e)),
                    }
                  )
                }}
              >
                Send again to the {failedIds(rows).length} that failed
              </Button>
            )}
            {actions.canCancel && mayCancel && (
              <Button variant="subtle" color="red" size="xs" onClick={confirmCancel}>
                Cancel
              </Button>
            )}
          </Group>
          {actionError && <ErrorNote title="Not done">{actionError}</ErrorNote>}
        </Stack>
      </Card>

      <Card withBorder radius="sm" p="md">
        <Stack gap="sm">
          <Text fw={500}>Nodes</Text>
          {devices.error ? (
            <ErrorNote title="The gateway could not list the nodes">
              {errorWords(devices.error)}
            </ErrorNote>
          ) : devices.isPending ? (
            <Skeleton h={80} />
          ) : (
            <Table.ScrollContainer minWidth={520}>
              <Table verticalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Node</Table.Th>
                    <Table.Th>Progress</Table.Th>
                    <Table.Th>Steps</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {rows.map(row => (
                    <Table.Tr
                      key={row.id}
                      {...(row.failed
                        ? { bg: 'var(--mantine-color-red-light)' }
                        : {})}
                    >
                      <Table.Td miw={130}>
                        <Stack gap={4} align="flex-start">
                          <Text size="sm" fw={500}>
                            {row.name}
                          </Text>
                          <StatusBadge status={row.status} />
                        </Stack>
                      </Table.Td>
                      <Table.Td w={140}>
                        <Stack gap={2}>
                          <ProgressLine
                            value={row.progress}
                            color={row.failed ? 'red' : row.status.color}
                            label={`${row.name}: ${row.progress}%`}
                          />
                          <Text size="xs" c="dimmed">
                            {row.progress}%
                          </Text>
                        </Stack>
                      </Table.Td>
                      <Table.Td>
                        <DeviceSteps row={row} />
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Card>
    </Stack>
  )
}
