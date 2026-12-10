// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Update tab: the image, the transport, the target nodes, and start.
 *
 * Each choice narrows the next. Pick a version of any kind the gateway serves
 * (each chip's image, an application), in any mix, each named and described
 * as the gateway's target list has it. The
 * transport follows: multicast by default, each kind sent once to a whole mesh
 * and installed on the nodes that received it, one kind after another; TFTP,
 * node by node, when the operator chooses it. The targets follow the transport:
 * for multicast the gateway's own judgement of who can take these on the chosen
 * mesh, for TFTP every node, an application offered only to nodes that run
 * one. Nodes that need the update are ticked; nodes already on it are not.
 * The table filters by mesh, online state and device type, and only the nodes
 * it shows are sent the update. The pace and retries are the gateway's
 * firmware settings (the Config tab); the Start step says what they are.
 *
 * The draft lives with the page (`useUpdateDraft`), so it survives a visit to
 * another tab. A send-again from a finished multicast update opens it with
 * that update's targets, mesh and nodes (`draftFor`).
 */

import { useMemo, useState, type ReactElement, type ReactNode } from 'react'
import {
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Card,
  Checkbox,
  Group,
  Pagination,
  Radio,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'
import { Link, useNavigate } from 'react-router-dom'

import {
  APP_PROCESSOR,
  compareVersions,
  formatVersionLabel,
  type ServedTargets,
} from '../../../entities/firmware'
import type { FirmwareInfo } from '../../../shared/api/generated/types.gen'
import type { RoleOperation } from '../../../shared/lib/roles'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import { errorWords, useKindLabel } from '../api/firmware-api'
import {
  useStartBroadcast,
  useStartRollout,
} from '../api/firmware-updates.mutations'
import {
  useBroadcast,
  useBroadcastCandidatesByMesh,
  useFirmwareLibrary,
  useFirmwareNodes,
  useFirmwareSettings,
  useMulticastUpdate,
} from '../api/firmware-updates.queries'
import { broadcastMeshLabel, isLiveBroadcast } from '../model/broadcast-view'
import { isLiveUpdate, type SendAgain } from '../model/update-view'
import {
  NO_FILTER,
  bestBroadcastMesh,
  broadcastAvailability,
  defaultMethod,
  describeSteps,
  describeTargets,
  distinctOf,
  filterRows,
  hasTargets,
  pageOf,
  preselectedIds,
  selectedOffered,
  toBroadcastNodeRows,
  toBroadcastRequest,
  toDirectNodeRows,
  toFirmwareTargets,
  toRolloutRequest,
  toUpdateTargets,
  type PlanNodeRow,
  type SendMethod,
  type TargetFilter,
  type UpdateTargets,
} from '../model/update-plan'
import type { FirmwareSettings } from '../model/settings-form'
import { ErrorNote, firmwarePaths } from './firmware-parts'

const PAGE_SIZE = 25

/** The selection, kept against the rows it was made on: new rows start from their own ticks. */
type Selection = { readonly key: string; readonly ids: ReadonlySet<string> }

/** Everything the operator has chosen on the Update tab so far. */
export interface UpdateDraft {
  readonly targets: UpdateTargets
  readonly method: SendMethod | null
  readonly filter: TargetFilter
  readonly selection: Selection | null
  /** A send-again's nodes: ticked instead of the plan's own choice. */
  readonly only: ReadonlySet<string> | null
}

export const EMPTY_DRAFT: UpdateDraft = {
  targets: {},
  method: null,
  filter: NO_FILTER,
  selection: null,
  only: null,
}

/** The draft a send-again opens with: the update's targets and mesh, and its nodes. */
export function draftFor(again: SendAgain): UpdateDraft {
  return {
    ...EMPTY_DRAFT,
    targets: toUpdateTargets(again.targets),
    filter: { ...NO_FILTER, mesh: again.mesh },
    only: new Set(again.ids),
  }
}

export type DraftState = readonly [
  UpdateDraft,
  (change: (draft: UpdateDraft) => UpdateDraft) => void,
]

/** The draft, held by whoever outlives the tab (the firmware page). */
export function useUpdateDraft(initial: UpdateDraft = EMPTY_DRAFT): DraftState {
  const [draft, setDraft] = useState<UpdateDraft>(initial)
  return [draft, setDraft]
}

function Section({
  n,
  title,
  children,
}: {
  readonly n: number
  readonly title: string
  readonly children: ReactNode
}): ReactElement {
  return (
    <Card withBorder radius="sm" p="md">
      <Stack gap="sm">
        <Group gap="xs">
          <Badge circle size="lg" variant="light">
            {n}
          </Badge>
          <Title order={3} fz="lg">
            {title}
          </Title>
        </Group>
        {children}
      </Stack>
    </Card>
  )
}

function versionOptions(
  library: readonly FirmwareInfo[],
  processor: string
): { value: string; label: string }[] {
  return library
    .filter(f => f.processor === processor)
    .sort((a, b) => compareVersions(b.version, a.version))
    .map(f => ({
      value: f.version,
      label: formatVersionLabel(processor, f.version),
    }))
}

/** A kind's field title: "<label> firmware" for a chip, "Application" for the bundles. */
function kindTitle(target: ServedTargets[number]): string {
  return target.kind === 'bundle' ? 'Application' : `${target.label} firmware`
}

function ImageSection({
  library,
  served,
  targets,
  onChange,
}: {
  readonly library: readonly FirmwareInfo[]
  readonly served: ServedTargets
  readonly targets: UpdateTargets
  readonly onChange: (targets: UpdateTargets) => void
}): ReactElement {
  if (library.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        The library is empty.{' '}
        <Link to={firmwarePaths.library}>Add an image or a bundle</Link> first.
      </Text>
    )
  }
  return (
    <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
      {served.map(target => {
        const processor = target.id
        const options = versionOptions(library, processor)
        return (
          <Select
            key={processor}
            label={kindTitle(target)}
            description={target.description || undefined}
            placeholder={options.length > 0 ? 'Leave as it is' : 'None in the library'}
            data={options}
            value={targets[processor] ?? null}
            onChange={value => onChange({ ...targets, [processor]: value })}
            disabled={options.length === 0}
            clearable
            allowDeselect
          />
        )
      })}
    </SimpleGrid>
  )
}

function TransportSection({
  targets,
  served,
  method,
  broadcastBusy,
  onChange,
}: {
  readonly targets: UpdateTargets
  readonly served: ServedTargets
  readonly method: SendMethod
  readonly broadcastBusy: boolean
  readonly onChange: (method: SendMethod) => void
}): ReactElement {
  const availability = broadcastAvailability(targets, served)
  const broadcastReason = !availability.available
    ? availability.reason
    : broadcastBusy
      ? 'A multicast update is already on the network. Let it finish, or cancel it, before starting another.'
      : null
  return (
    <Radio.Group value={method} onChange={value => onChange(value as SendMethod)}>
      <Stack gap="sm">
        <Radio
          value="broadcast"
          disabled={broadcastReason !== null}
          label="Multicast (MCAST)"
          description={
            broadcastReason ??
            'Each image or application goes out once, to every chosen node on one mesh at the same time, and is installed on the nodes that received it before the next goes out. A node that does not receive it is not updated, and is sent again later. The quickest way to update more than a node or two.'
          }
        />
        <Radio
          value="direct"
          label="TFTP, node by node"
          description="Each node fetches what it needs over TFTP in turn and installs it. For a node or two, or for nodes a multicast could not reach."
        />
      </Stack>
    </Radio.Group>
  )
}

function FilterBar({
  method,
  filter,
  meshes,
  kinds,
  onChange,
}: {
  readonly method: SendMethod
  readonly filter: TargetFilter
  /** The meshes to choose from; a multicast goes out on exactly one. */
  readonly meshes: readonly string[]
  readonly kinds: readonly string[]
  readonly onChange: (filter: TargetFilter) => void
}): ReactElement {
  const kindLabel = useKindLabel()
  const meshChoices = [
    ...(method === 'direct' ? [{ value: '', label: 'All meshes' }] : []),
    ...meshes.map(m => ({ value: m, label: broadcastMeshLabel(m) })),
  ]
  return (
    <Group gap="md" wrap="wrap" align="flex-end">
      {meshChoices.length > 1 && (
        <Stack gap={2}>
          <Text size="xs" c="dimmed">
            Mesh
          </Text>
          <SegmentedControl
            size="xs"
            aria-label="Mesh"
            value={filter.mesh ?? ''}
            onChange={value => onChange({ ...filter, mesh: value === '' ? null : value })}
            data={meshChoices}
          />
        </Stack>
      )}
      <Stack gap={2}>
        <Text size="xs" c="dimmed">
          Status
        </Text>
        <SegmentedControl
          size="xs"
          aria-label="Status"
          value={filter.online}
          onChange={value =>
            onChange({ ...filter, online: value as TargetFilter['online'] })
          }
          data={[
            { value: 'all', label: 'All' },
            { value: 'online', label: 'Online' },
            { value: 'offline', label: 'Offline' },
          ]}
        />
      </Stack>
      <Select
        size="xs"
        w={200}
        label="Device type"
        value={filter.kind ?? ''}
        onChange={value => onChange({ ...filter, kind: value ? value : null })}
        data={[
          { value: '', label: 'All types' },
          ...kinds.map(k => ({ value: k, label: kindLabel(k) })),
        ]}
        allowDeselect={false}
      />
    </Group>
  )
}

function OnlineDot({ online }: { readonly online: boolean }): ReactElement {
  return (
    <Box
      w={8}
      h={8}
      style={{
        borderRadius: '50%',
        flexShrink: 0,
        background: online
          ? 'var(--mantine-color-green-6)'
          : 'var(--mantine-color-gray-5)',
      }}
      aria-label={online ? 'Online' : 'Offline'}
    />
  )
}

function NodeTable({
  rows,
  hidden,
  selected,
  onToggle,
  onSetAll,
}: {
  /** The rows the filter shows. */
  readonly rows: readonly PlanNodeRow[]
  /** How many the filter hides. */
  readonly hidden: number
  readonly selected: ReadonlySet<string>
  readonly onToggle: (id: string) => void
  readonly onSetAll: (ids: readonly string[], on: boolean) => void
}): ReactElement {
  const kindLabel = useKindLabel()
  const [page, setPage] = useState(1)
  const offered = rows.filter(r => r.selectable)
  const ticked = offered.filter(r => selected.has(r.id)).length
  const shown = pageOf(rows, page, PAGE_SIZE)
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          {ticked} of {offered.length} chosen
          {hidden > 0 ? ` · ${hidden} hidden by the filters` : ''}
        </Text>
        <Group gap="xs">
          <Button
            variant="subtle"
            size="compact-sm"
            onClick={() => onSetAll(offered.map(r => r.id), true)}
          >
            All shown
          </Button>
          <Button
            variant="subtle"
            size="compact-sm"
            onClick={() => onSetAll(offered.map(r => r.id), false)}
          >
            None
          </Button>
        </Group>
      </Group>
      {rows.length === 0 ? (
        <Text size="sm" c="dimmed">
          {hidden > 0
            ? 'No node matches the filters.'
            : 'No nodes have registered with this gateway yet.'}
        </Text>
      ) : (
        <Table.ScrollContainer minWidth={640}>
          <Table
            verticalSpacing={4}
            horizontalSpacing="sm"
            highlightOnHover
            style={{ whiteSpace: 'nowrap' }}
          >
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={36} aria-label="Chosen" />
                <Table.Th>Node</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th>Mesh</Table.Th>
                <Table.Th>Runs now</Table.Th>
                <Table.Th>Note</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {shown.items.map(row => (
                <Table.Tr
                  key={row.id}
                  style={{ opacity: row.selectable ? 1 : 0.55 }}
                >
                  <Table.Td>
                    <Checkbox
                      size="xs"
                      aria-label={`Choose ${row.name}`}
                      checked={row.selectable && selected.has(row.id)}
                      disabled={!row.selectable}
                      onChange={() => onToggle(row.id)}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Group gap={6} wrap="nowrap">
                      <OnlineDot online={row.online} />
                      <Text size="sm">{row.name}</Text>
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{kindLabel(row.kind)}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">
                      {row.mesh ? broadcastMeshLabel(row.mesh) : '—'}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm" ff="monospace">
                      {row.versionsLabel}
                    </Text>
                  </Table.Td>
                  <Table.Td style={{ whiteSpace: 'normal' }}>
                    <Text size="xs" c="dimmed">
                      {row.note ?? ''}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {rows.length > 0 && (
        <Group justify="space-between">
          <Text size="xs" c="dimmed">
            {shown.rangeLabel}
          </Text>
          {shown.totalPages > 1 && (
            <Pagination
              size="sm"
              value={shown.page}
              onChange={setPage}
              total={shown.totalPages}
            />
          )}
        </Group>
      )}
    </Stack>
  )
}

function seconds(s: number): string {
  return s % 60 === 0 ? `${s / 60} min` : `${s} s`
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

/** A multicast's pace on its mesh, as the gateway's settings give it. */
function multicastWords(fw: FirmwareSettings, technology: string | null): string[] {
  const thread = technology === 'thread'
  const rate = thread ? fw.threadRatePps : fw.wisunRatePps
  const frag = thread ? fw.threadFragSize : fw.wisunFragSize
  return [`${rate} packets/s`, `${frag}-byte fragments`, 'parity after each pass']
}

/** A TFTP update's pace and retries, as the gateway's settings give them. */
function tftpWords(fw: FirmwareSettings): string[] {
  return [
    `${plural(fw.maxConcurrent, 'node', 'nodes')} at a time`,
    `${plural(fw.maxRetries, 'retry', 'retries')} per node`,
    fw.autoRetryEnabled
      ? `failed nodes retried after ${seconds(fw.autoRetryDelaySec)}`
      : 'no automatic retry',
  ]
}

const START_ROLLOUT: RoleOperation = 'POST /api/v1/firmware/rollouts'
const START_BROADCAST: RoleOperation = 'POST /api/v1/firmware/multicast/update/start'

export function UpdateTab({
  draft: [draft, change],
  served,
}: {
  readonly draft: DraftState
  /** The gateway's target list: the kinds offered, their words and order. */
  readonly served: ServedTargets
}): ReactElement {
  const navigate = useNavigate()
  const library = useFirmwareLibrary()
  const nodes = useFirmwareNodes()
  const broadcast = useBroadcast()
  const update = useMulticastUpdate()
  const settings = useFirmwareSettings()
  const startRollout = useStartRollout()
  const startBroadcast = useStartBroadcast()
  const [error, setError] = useState<string | null>(null)

  const { targets, filter } = draft
  const availability = broadcastAvailability(targets, served)
  const broadcastBusy =
    (broadcast.data ? isLiveBroadcast(broadcast.data) : false) ||
    (update.data ? isLiveUpdate(update.data) : false)
  const canBroadcast = availability.available && !broadcastBusy
  // The operator's choice holds while it stays possible; otherwise the default.
  const method: SendMethod =
    draft.method === 'broadcast' && !canBroadcast
      ? 'direct'
      : (draft.method ?? (canBroadcast ? defaultMethod(targets) : 'direct'))

  const candidates = useBroadcastCandidatesByMesh({
    targets: toFirmwareTargets(targets),
    enabled: method === 'broadcast' && availability.available,
  })
  const meshes = candidates.meshes
  // A multicast goes out on one mesh: the operator's pick when it is one the
  // gateway runs, else the mesh where the eligible nodes are.
  const meshId =
    method === 'broadcast'
      ? filter.mesh !== null && meshes.some(m => m.id === filter.mesh)
        ? filter.mesh
        : bestBroadcastMesh(candidates.byMesh, candidates.gatewayDefault)
      : filter.mesh
  const meshAnswer = meshId === null ? undefined : candidates.byMesh.get(meshId)

  const rows: PlanNodeRow[] = useMemo(() => {
    if (!hasTargets(targets)) return []
    const kinds = new Map((nodes.data ?? []).map(n => [n.id, n.kind]))
    if (method === 'broadcast') {
      if (!availability.available || !meshAnswer) return []
      // The gateway's answer names the kind; an older one does not, so the
      // node list fills it in.
      return toBroadcastNodeRows(
        meshAnswer.items,
        availability.processors,
        meshAnswer.meshId,
        broadcastMeshLabel,
        served
      ).map(r => ({ ...r, kind: r.kind ?? kinds.get(r.id) ?? null }))
    }
    return toDirectNodeRows(nodes.data ?? [], targets, served)
  }, [targets, method, availability, meshAnswer, nodes.data, served])

  const effectiveFilter: TargetFilter = { ...filter, mesh: meshId }
  const shownRows = filterRows(rows, effectiveFilter)

  // A multicast's rows are the gateway's answer for one mesh, so its ticks
  // belong to that mesh; a TFTP update's rows stay put as the filters change.
  const planKey = `${method}|${method === 'broadcast' ? (meshId ?? '') : ''}|${JSON.stringify(toFirmwareTargets(targets))}`
  const only = draft.only
  const selected: ReadonlySet<string> =
    draft.selection && draft.selection.key === planKey
      ? draft.selection.ids
      : only !== null
        ? new Set(rows.filter(r => only.has(r.id)).map(r => r.id))
        : preselectedIds(rows)
  // Only the nodes the table shows are sent the update.
  const chosenIds = selectedOffered(shownRows, selected)

  const meshOption = meshes.find(m => m.id === meshId) ?? null
  const fw = settings.data?.settings ?? null

  const pending = startRollout.isPending || startBroadcast.isPending
  const ready =
    hasTargets(targets) &&
    chosenIds.length > 0 &&
    (method === 'direct' || meshId !== null)

  const setSelection = (ids: ReadonlySet<string>): void =>
    change(d => ({ ...d, selection: { key: planKey, ids } }))

  const toggle = (id: string): void => {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setSelection(next)
  }

  const setAll = (ids: readonly string[], on: boolean): void => {
    const next = new Set(selected)
    for (const id of ids) {
      if (on) next.add(id)
      else next.delete(id)
    }
    setSelection(next)
  }

  const start = (): void => {
    setError(null)
    if (method === 'broadcast' && availability.available) {
      startBroadcast.mutate(
        toBroadcastRequest(targets, chosenIds, meshId),
        {
          onSuccess: () => {
            change(() => EMPTY_DRAFT)
            navigate(firmwarePaths.broadcast)
          },
          onError: e => setError(errorWords(e)),
        }
      )
      return
    }
    startRollout.mutate(
      toRolloutRequest(toFirmwareTargets(targets), chosenIds),
      {
        onSuccess: id => {
          change(() => EMPTY_DRAFT)
          navigate(firmwarePaths.rollout(id))
        },
        onError: e => setError(errorWords(e)),
      }
    )
  }

  const nodesLoading =
    method === 'broadcast' ? candidates.isPending : nodes.isPending
  const nodesError = method === 'broadcast' ? candidates.error : nodes.error
  const n = chosenIds.length
  const nodesWord = `${n} node${n === 1 ? '' : 's'}`
  const kinds = availability.available ? availability.processors.length : 0
  const summary =
    method === 'broadcast' && availability.available
      ? `Multicast ${describeSteps(targets, served)} to ${nodesWord}${meshId ? ` on ${broadcastMeshLabel(meshId)}` : ''}. ` +
        (kinds > 1
          ? 'Each is sent and installed in turn, on the nodes that received it.'
          : 'It is installed on the nodes that received it.')
      : `Send ${describeTargets(targets, served)} over TFTP to ${nodesWord}.`

  const tuningWords = fw === null ? [] : method === 'broadcast'
    ? multicastWords(fw, meshOption?.technology ?? null)
    : tftpWords(fw)

  return (
    <Stack gap="md">
      <RestrictionNotice operation={START_ROLLOUT} />
      <Section n={1} title="Image">
        {library.error ? (
          <ErrorNote title="The gateway could not list its library">
            {errorWords(library.error)}
          </ErrorNote>
        ) : library.isPending ? (
          <Skeleton h={60} />
        ) : (
          <ImageSection
            library={library.data}
            served={served}
            targets={targets}
            onChange={t => {
              change(d => ({ ...d, targets: t }))
              setError(null)
            }}
          />
        )}
      </Section>

      {hasTargets(targets) && (
        <Section n={2} title="Transport">
          <TransportSection
            targets={targets}
            served={served}
            method={method}
            broadcastBusy={broadcastBusy}
            onChange={m => change(d => ({ ...d, method: m }))}
          />
        </Section>
      )}

      {hasTargets(targets) && (
        <Section n={3} title="Target">
          <FilterBar
            method={method}
            filter={effectiveFilter}
            meshes={
              method === 'broadcast' ? meshes.map(m => m.id) : distinctOf(rows, 'mesh')
            }
            kinds={distinctOf(rows, 'kind')}
            onChange={f => change(d => ({ ...d, filter: f }))}
          />
          {nodesError ? (
            <ErrorNote title="The gateway could not list the nodes">
              {errorWords(nodesError)}
            </ErrorNote>
          ) : nodesLoading ? (
            <Skeleton h={120} />
          ) : (
            <NodeTable
              rows={shownRows}
              hidden={rows.length - shownRows.length}
              selected={selected}
              onToggle={toggle}
              onSetAll={setAll}
            />
          )}
        </Section>
      )}

      {hasTargets(targets) && (
        <Section n={4} title="Start">
          <Text size="sm">{summary}</Text>
          <Text size="xs" c="dimmed">
            {tuningWords.length > 0 && `${tuningWords.join(' · ')}. `}
            <Anchor component={Link} to={firmwarePaths.config} size="xs">
              Change in Config
            </Anchor>
          </Text>
          {(targets[APP_PROCESSOR] ?? null) !== null && (
            <Alert
              color="blue"
              variant="light"
              icon={<IconInfoCircle size={16} aria-hidden="true" />}
            >
              A node tries the application for a while before it keeps it. If
              the application fails its trial, the node goes back to the one it
              had and the update says why.
            </Alert>
          )}
          {error && <ErrorNote title="Not started">{error}</ErrorNote>}
          <Group justify="flex-end">
            <Button
              variant="default"
              onClick={() => {
                setError(null)
                change(() => EMPTY_DRAFT)
              }}
            >
              Clear
            </Button>
            <DisabledReason
              operation={method === 'broadcast' ? START_BROADCAST : START_ROLLOUT}
            >
              {refused => (
                <Button onClick={start} disabled={refused || !ready} loading={pending}>
                  {method === 'broadcast' ? 'Start multicast' : 'Start update'}
                </Button>
              )}
            </DisabledReason>
          </Group>
        </Section>
      )}
    </Stack>
  )
}
