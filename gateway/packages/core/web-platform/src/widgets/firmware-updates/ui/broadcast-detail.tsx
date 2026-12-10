// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A multicast update: each kind it carries sent to the network and installed,
 * one after the other.
 *
 * The steps say where it is. While a step sends: how much of the image the
 * nodes hold, how many have all of it, and anything that needs the operator
 * (a pause and why, polls suffering). Sending ends by itself once every node
 * has the image, or once a pass goes by in which none gained; Apply now ends it
 * sooner. Then the nodes that have the image install it, and only those: a node
 * that did not receive it, or failed to install it, is not updated, with the
 * reason. Once the update is over, those nodes are sent again from here, by
 * multicast or TFTP, when whatever stopped them is fixed.
 */

import { useState, type ReactElement } from 'react'
import {
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Group,
  Modal,
  Progress,
  Skeleton,
  Stack,
  Table,
  Text,
  Tooltip,
} from '@mantine/core'
import { IconAlertTriangle, IconPlayerPause } from '@tabler/icons-react'
import { Link, useNavigate } from 'react-router-dom'

import type { ServedTargets } from '../../../entities/firmware'
import type {
  MulticastCampaignView,
  MulticastUpdateNode,
  MulticastUpdateView,
} from '../../../shared/api/generated/types.gen'
import { useRoleMayDo } from '../../../shared/lib/roles'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import { errorWords } from '../api/firmware-api'
import { useUpdateAction, type UpdateAction } from '../api/firmware-updates.mutations'
import {
  useBroadcast,
  useMulticastUpdate,
  useMulticastUpdateNodes,
  useServedTargets,
} from '../api/firmware-updates.queries'
import { toBroadcastSummary, toBucketSegments } from '../model/broadcast-view'
import {
  notUpdatedIds,
  toStepRows,
  toUpdateNodeRows,
  toUpdateSummary,
  type SendAgain,
} from '../model/update-view'
import {
  ErrorNote,
  ProgressLine,
  ScreenHeading,
  StatusBadge,
  firmwarePaths,
} from './firmware-parts'
import { useCan } from '../../../shared/hooks/use-can'

function BucketBar({
  campaign,
}: {
  readonly campaign: MulticastCampaignView
}): ReactElement | null {
  const segments = toBucketSegments(campaign.buckets)
  const total = segments.reduce((sum, s) => sum + s.count, 0)
  // One node's progress is the node table's row; a bar of one says it twice.
  if (total < 2) return null
  return (
    <Stack gap={6}>
      <Progress.Root size="lg" radius="sm">
        {segments.map(s => (
          <Tooltip key={s.key} label={`${s.label}: ${s.count}`}>
            <Progress.Section value={(s.count / total) * 100} color={s.color} />
          </Tooltip>
        ))}
      </Progress.Root>
      <Group gap="md">
        {segments.map(s => (
          <Group key={s.key} gap={6}>
            <Box
              w={10}
              h={10}
              style={{
                borderRadius: 2,
                background: `var(--mantine-color-${s.color}-6)`,
              }}
            />
            <Text size="xs">
              {s.label} ({s.count})
            </Text>
          </Group>
        ))}
      </Group>
    </Stack>
  )
}

/** The step that is sending: its campaign's progress. */
function Sending({
  campaign,
  served,
}: {
  readonly campaign: MulticastCampaignView
  readonly served: ServedTargets
}): ReactElement {
  const s = toBroadcastSummary(campaign, served)
  return (
    <Stack gap="sm">
      {s.guardrailWarning && (
        <Alert
          color="orange"
          variant="light"
          icon={<IconAlertTriangle size={16} aria-hidden="true" />}
        >
          {s.guardrailWarning}
        </Alert>
      )}
      <Group justify="space-between" align="baseline">
        <Text size="sm" fw={500}>
          {s.stagedLabel}
        </Text>
        <Text size="sm">
          {s.heldPercent}% of the {s.noun} held
        </Text>
      </Group>
      <ProgressLine
        value={s.heldPercent}
        color="indigo"
        label={`Image held across the nodes: ${s.heldPercent}%`}
      />
      <BucketBar campaign={campaign} />
      {s.sendingLabel && (
        <Text size="xs" c="dimmed">
          {s.sendingLabel}
        </Text>
      )}
      <Text size="xs" c="dimmed">
        {s.gatewaySummary}
      </Text>
    </Stack>
  )
}

function Steps({
  update,
  campaign,
  served,
}: {
  readonly update: MulticastUpdateView
  readonly campaign: MulticastCampaignView | null
  readonly served: ServedTargets
}): ReactElement {
  const steps = toStepRows(update, served)
  return (
    <Stack gap="sm">
      {steps.map((step, i) => (
        <Stack key={step.key} gap="xs">
          <Group justify="space-between" wrap="nowrap">
            <Group gap="xs" wrap="nowrap">
              <Badge circle variant={step.current ? 'filled' : 'light'}>
                {i + 1}
              </Badge>
              <Text size="sm" fw={500}>
                {step.label}
              </Text>
              <Text size="sm" c="dimmed">
                {step.words}
              </Text>
            </Group>
            <StatusBadge status={step.status} />
          </Group>
          {step.current && step.phase === 'sending' && campaign && (
            <Box pl="xl">
              <Sending campaign={campaign} served={served} />
            </Box>
          )}
        </Stack>
      ))}
    </Stack>
  )
}

function NodeTable({
  nodes,
  served,
}: {
  readonly nodes: readonly MulticastUpdateNode[]
  readonly served: ServedTargets
}): ReactElement {
  const rows = toUpdateNodeRows(nodes, served)
  return (
    <Table.ScrollContainer minWidth={480}>
      <Table verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Node</Table.Th>
            <Table.Th>Step</Table.Th>
            <Table.Th>Where it stands</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map(row => (
            <Table.Tr key={row.id}>
              <Table.Td>
                <Group gap={6} wrap="nowrap">
                  <Box
                    w={8}
                    h={8}
                    style={{
                      borderRadius: '50%',
                      flexShrink: 0,
                      background: row.online
                        ? 'var(--mantine-color-green-6)'
                        : 'var(--mantine-color-gray-5)',
                    }}
                    aria-label={row.online ? 'Online' : 'Offline'}
                  />
                  <Text size="sm">{row.name}</Text>
                </Group>
              </Table.Td>
              <Table.Td w={80}>
                <Text size="sm">{row.step}</Text>
              </Table.Td>
              <Table.Td>
                <Group gap="xs" wrap="nowrap">
                  {row.state === 'sending' && row.pct !== null && (
                    <Box w={80}>
                      <ProgressLine
                        value={row.pct}
                        color="cyan"
                        label={`${row.name}: ${row.pct}%`}
                      />
                    </Box>
                  )}
                  <Text size="sm" c={row.state === 'not_updated' ? 'red' : undefined}>
                    {row.label}
                  </Text>
                </Group>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

function CancelModal({
  opened,
  onClose,
}: {
  readonly opened: boolean
  readonly onClose: () => void
}): ReactElement {
  const act = useUpdateAction()
  const [error, setError] = useState<string | null>(null)
  return (
    <Modal opened={opened} onClose={onClose} title="Cancel the update?">
      <Stack gap="sm">
        <Text size="sm">
          Nothing more is sent or installed. A node already installing finishes;
          every other node it has not finished with is not updated, and can be
          sent again.
        </Text>
        {error && <ErrorNote title="Not cancelled">{error}</ErrorNote>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Keep going
          </Button>
          <Button
            color="red"
            loading={act.isPending}
            onClick={() =>
              act.mutate('cancel', {
                onSuccess: onClose,
                onError: e => setError(errorWords(e)),
              })
            }
          >
            Cancel the update
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}

export function BroadcastDetail(): ReactElement {
  const navigate = useNavigate()
  const updateQuery = useMulticastUpdate()
  const update = updateQuery.data ?? null
  const nodes = useMulticastUpdateNodes({ enabled: update !== null })
  const broadcast = useBroadcast()
  const servedQuery = useServedTargets()
  // Without the list (the gateway could not give it), kinds read by their ids.
  const served = servedQuery.data ?? []
  const act = useUpdateAction()
  const canAct = useCan('POST /api/v1/firmware/multicast/update/pause')
  const [cancelOpen, setCancelOpen] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const mayApplyNow = useRoleMayDo('POST /api/v1/firmware/multicast/update/apply-now')
  const mayPause = useRoleMayDo('POST /api/v1/firmware/multicast/update/pause')
  const mayResume = useRoleMayDo('POST /api/v1/firmware/multicast/update/resume')
  const mayCancel = useRoleMayDo('POST /api/v1/firmware/multicast/update/cancel')
  // Sending again starts a new update, by multicast or TFTP.
  const mayMulticast = useRoleMayDo('POST /api/v1/firmware/multicast/update/start')
  const mayRollout = useRoleMayDo('POST /api/v1/firmware/rollouts')
  const maySendAgain = mayMulticast || mayRollout

  if (updateQuery.error) {
    return (
      <Stack gap="md">
        <ScreenHeading title="Multicast update" />
        <ErrorNote title="The gateway could not show its update">
          {errorWords(updateQuery.error)}
        </ErrorNote>
      </Stack>
    )
  }
  if (updateQuery.isPending || servedQuery.isPending) {
    return (
      <Stack gap="md">
        <ScreenHeading title="Multicast update" />
        <Skeleton h={200} radius="sm" />
      </Stack>
    )
  }
  if (!update) {
    return (
      <Stack gap="md">
        <ScreenHeading title="Multicast update" />
        <Text size="sm" c="dimmed">
          Nothing has been sent by multicast yet.{' '}
          <Link to={firmwarePaths.newUpdate}>Start a new update</Link> to send
          firmware or an application to the network.
        </Text>
      </Stack>
    )
  }

  const s = toUpdateSummary(update, served)
  const campaign =
    s.sendingStep !== null && broadcast.data?.campaignId === s.sendingStep.campaignId
      ? broadcast.data
      : null
  const left = notUpdatedIds(nodes.data ?? [])

  const run = (action: UpdateAction): void => {
    setActionError(null)
    act.mutate(action, { onError: e => setActionError(errorWords(e)) })
  }

  const sendAgain = (): void => {
    const state: { sendAgain: SendAgain } = {
      sendAgain: { targets: update.targets, mesh: update.meshId, ids: left },
    }
    navigate(firmwarePaths.newUpdate, { state })
  }

  return (
    <Stack gap="md">
      <ScreenHeading
        title="Multicast update"
        actions={<StatusBadge status={s.status} />}
      />
      <Text size="sm" c="dimmed">
        {s.title} · started {update.createdAt.relative()} by {update.createdBy}
      </Text>
      <RestrictionNotice operation="POST /api/v1/firmware/multicast/update/cancel" />

      {s.pauseWords && (
        <Alert
          color="yellow"
          variant="light"
          icon={<IconPlayerPause size={16} aria-hidden="true" />}
        >
          {s.pauseWords}
        </Alert>
      )}

      <Card withBorder radius="sm" p="md">
        <Stack gap="sm">
          <Group justify="space-between" align="baseline">
            <Text size="sm" fw={500}>
              {s.countsLabel}
            </Text>
            <Text size="xs" c="dimmed">
              {s.gatewaySummary}
            </Text>
          </Group>
          <Steps update={update} campaign={campaign} served={served} />
          {s.live && canAct && (
            <Group gap="xs">
              {s.sendingStep !== null && update.status === 'running' && mayApplyNow && (
                <Tooltip label="Stop sending this step; the nodes that have the whole image install it now, the rest are not updated.">
                  <Button
                    size="xs"
                    onClick={() => run('apply-now')}
                    loading={act.isPending}
                  >
                    Apply now
                  </Button>
                </Tooltip>
              )}
              {update.status === 'running' && mayPause && (
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => run('pause')}
                  loading={act.isPending}
                >
                  Pause
                </Button>
              )}
              {update.status === 'paused' && mayResume && (
                <Button
                  variant="default"
                  size="xs"
                  onClick={() => run('resume')}
                  loading={act.isPending}
                >
                  Resume
                </Button>
              )}
              {mayCancel && (
                <Button
                  variant="subtle"
                  color="red"
                  size="xs"
                  onClick={() => setCancelOpen(true)}
                >
                  Cancel
                </Button>
              )}
            </Group>
          )}
          {actionError && <ErrorNote title="Not done">{actionError}</ErrorNote>}
        </Stack>
      </Card>

      {!s.live && left.length > 0 && (
        <Alert
          color="orange"
          variant="light"
          title={`${left.length} not updated`}
          icon={<IconAlertTriangle size={16} aria-hidden="true" />}
        >
          <Stack gap="xs" align="flex-start">
            <Text size="sm">
              Each one says why below. Once whatever stopped them is fixed (a
              node offline, a weak link), send the update to them again, by
              multicast or TFTP.
            </Text>
            {maySendAgain && (
              <Button size="xs" onClick={sendAgain}>
                Send again to the {left.length} not updated
              </Button>
            )}
          </Stack>
        </Alert>
      )}

      <Card withBorder radius="sm" p="md">
        <Stack gap="sm">
          <Text fw={500}>Nodes</Text>
          {nodes.error ? (
            <ErrorNote title="The gateway could not list the nodes">
              {errorWords(nodes.error)}
            </ErrorNote>
          ) : nodes.isPending ? (
            <Skeleton h={80} />
          ) : (
            <NodeTable nodes={nodes.data} served={served} />
          )}
        </Stack>
      </Card>

      <CancelModal opened={cancelOpen} onClose={() => setCancelOpen(false)} />
    </Stack>
  )
}
