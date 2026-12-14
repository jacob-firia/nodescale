// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Zigbee page: the devices Zigbee2MQTT has paired, one device's detail,
 * the network, and the actions an operator takes on them.
 *
 * Generic on purpose: a device is what Zigbee2MQTT says of it, its state the
 * raw JSON it last published and its features Zigbee2MQTT's exposes, with no
 * screen for any one kind of device. An application built on Zigbee devices
 * reads them itself, over MQTT.
 *
 * Anyone signed in sees the page; permit join and the device actions are drawn
 * only for a role the gateway's route roles allow them (the API refuses them
 * too). The network key is never shown: the API never sends it.
 */

import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert,
  Badge,
  Button,
  Code,
  Drawer,
  Grid,
  Group,
  Loader,
  ScrollArea,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import {
  IconAlertTriangle,
  IconDevices,
  IconPlugConnected,
  IconTopologyStar3,
} from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { usePageTitle } from '@iot/web-platform/shared/hooks'
import { PageHeading } from '@iot/web-platform/shared/ui/page-heading'
import {
  roleMayDo,
  type Role,
  type RoleOperation,
} from '@iot/web-platform/shared/lib/roles'

import type { ZigbeeApi, ZigbeeDevice, ZigbeeNetwork } from './api'
import {
  useZigbeeDevice,
  useZigbeeDevices,
  useZigbeeNetwork,
  useZigbeeWrite,
} from './zigbee.queries'

export interface ZigbeePageProps {
  readonly api: ZigbeeApi
  /** The signed-in role, or null when unknown. */
  readonly userRole: Role | null
}

/**
 * Whether `role` may call `operation`, by the gateway's own route roles. An
 * unknown role may not: the page offers no write, and the gateway decides.
 */
function may(role: Role | null, operation: RoleOperation): boolean {
  return role !== null && roleMayDo(role, operation)
}

/** Seconds left until `endsAt`, ticking once a second; 0 once it has passed. */
export function useSecondsUntil(endsAt: string | null): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (endsAt === null) return undefined
    setNow(Date.now())
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [endsAt])
  if (endsAt === null) return 0
  return Math.max(0, Math.ceil((Date.parse(endsAt) - now) / 1000))
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'The gateway did not answer.'
}

function dash(value: string | number | null | undefined): string {
  return value === null || value === undefined || value === ''
    ? '-'
    : String(value)
}

function lastSeen(value: string | null): string {
  return value === null ? '-' : new Date(value).toLocaleString()
}

function AvailabilityBadge({
  availability,
}: {
  readonly availability: string | null
}): ReactElement {
  if (availability === null) return <Text size="sm">-</Text>
  return (
    <Badge
      variant="light"
      color={availability === 'online' ? 'green' : 'red'}
      size="sm"
    >
      {availability}
    </Badge>
  )
}

function PermitJoin({
  api,
  network,
}: {
  readonly api: ZigbeeApi
  readonly network: ZigbeeNetwork | undefined
}): ReactElement {
  const [endsAt, setEndsAt] = useState<string | null>(null)
  const write = useZigbeeWrite(() => api.permitJoin())
  const open = endsAt ?? network?.permitJoinEndsAt ?? null
  const left = useSecondsUntil(open)
  return (
    <Group gap="xs">
      {write.error && (
        <Text size="sm" c="red">
          {errorText(write.error)}
        </Text>
      )}
      <Button
        leftSection={<IconPlugConnected size={16} />}
        loading={write.isPending}
        disabled={left > 0}
        onClick={() =>
          write.mutate(undefined, { onSuccess: r => setEndsAt(r.endsAt) })
        }
      >
        {left > 0 ? `Joining open: ${left} s` : 'Permit join (120 s)'}
      </Button>
    </Group>
  )
}

function NetworkPanel({
  network,
  error,
}: {
  readonly network: ZigbeeNetwork | undefined
  readonly error: unknown
}): ReactElement {
  const rows: [string, string][] = network
    ? [
        ['Zigbee2MQTT', network.online ? 'Online' : 'Offline'],
        ['Version', dash(network.version)],
        ['Channel', dash(network.channel)],
        [
          'PAN ID',
          network.panId === null
            ? '-'
            : `0x${network.panId.toString(16).padStart(4, '0')}`,
        ],
        ['Extended PAN ID', dash(network.extendedPanId)],
        ['Coordinator', dash(network.coordinatorType)],
        ['Coordinator firmware', dash(network.coordinatorFirmware)],
        ['Coordinator address', dash(network.coordinatorIeeeAddress)],
      ]
    : []
  return (
    <InfoCard title="Network" icon={IconTopologyStar3} component="section">
      {error ? (
        <Text size="sm" c="dimmed">
          {errorText(error)}
        </Text>
      ) : !network ? (
        <Loader size="sm" />
      ) : (
        <Table>
          <Table.Tbody>
            {rows.map(([label, value]) => (
              <Table.Tr key={label}>
                <Table.Th scope="row">{label}</Table.Th>
                <Table.Td>{value}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </InfoCard>
  )
}

function DeviceTable({
  devices,
  onOpen,
}: {
  readonly devices: readonly ZigbeeDevice[]
  readonly onOpen: (ieee: string) => void
}): ReactElement {
  if (devices.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        No devices are paired. Permit join, then put the device in pairing mode.
      </Text>
    )
  }
  return (
    <ScrollArea>
      <Table highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Name</Table.Th>
            <Table.Th>IEEE address</Table.Th>
            <Table.Th>Model</Table.Th>
            <Table.Th>Power</Table.Th>
            <Table.Th>Link quality</Table.Th>
            <Table.Th>Last seen</Table.Th>
            <Table.Th>Availability</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {devices.map(d => (
            <Table.Tr key={d.ieeeAddress}>
              <Table.Td>
                <Button
                  variant="subtle"
                  size="compact-sm"
                  onClick={() => onOpen(d.ieeeAddress)}
                >
                  {d.friendlyName}
                </Button>
              </Table.Td>
              <Table.Td>
                <Code>{d.ieeeAddress}</Code>
              </Table.Td>
              <Table.Td>
                {dash(d.model)}
                {d.vendor && (
                  <Text span size="xs" c="dimmed">
                    {' '}
                    {d.vendor}
                  </Text>
                )}
              </Table.Td>
              <Table.Td>
                {dash(d.powerSource)}
                {d.battery !== null && ` (${Math.round(d.battery)}%)`}
              </Table.Td>
              <Table.Td>{dash(d.linkQuality)}</Table.Td>
              <Table.Td>{lastSeen(d.lastSeen)}</Table.Td>
              <Table.Td>
                <AvailabilityBadge availability={d.availability} />
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </ScrollArea>
  )
}

function DeviceActions({
  api,
  device,
  canRename,
  canRemove,
  onRemoved,
}: {
  readonly api: ZigbeeApi
  readonly device: ZigbeeDevice
  /** Whether the role may rename, and remove, by the gateway's route roles. */
  readonly canRename: boolean
  readonly canRemove: boolean
  readonly onRemoved: () => void
}): ReactElement {
  const [name, setName] = useState(device.friendlyName)
  const [confirm, setConfirm] = useState<'remove' | 'force' | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const ieee = device.ieeeAddress
  const rename = useZigbeeWrite((to: string) => api.rename(ieee, to))
  const remove = useZigbeeWrite((force: boolean) => api.remove(ieee, force))
  const interview = useZigbeeWrite(() => api.interview(ieee))
  const reconfigure = useZigbeeWrite(() => api.reconfigure(ieee))
  const error =
    rename.error ?? remove.error ?? interview.error ?? reconfigure.error
  const report = { onSuccess: (r: { message: string }) => setDone(r.message) }

  return (
    <Stack gap="sm">
      {canRename && (
        <Group align="flex-end" gap="xs">
          <TextInput
            label="Name"
            value={name}
            onChange={e => setName(e.currentTarget.value)}
            style={{ flex: 1 }}
          />
          <Button
            loading={rename.isPending}
            disabled={name.trim() === '' || name === device.friendlyName}
            onClick={() => rename.mutate(name.trim(), report)}
          >
            Rename
          </Button>
        </Group>
      )}
      <Group gap="xs">
        <Button
          variant="default"
          loading={interview.isPending}
          onClick={() => interview.mutate(undefined, report)}
        >
          Re-interview
        </Button>
        <Button
          variant="default"
          loading={reconfigure.isPending}
          onClick={() => reconfigure.mutate(undefined, report)}
        >
          Reconfigure
        </Button>
        {canRemove && (
          <>
            <Button
              color="red"
              variant="light"
              onClick={() => setConfirm('remove')}
            >
              Remove
            </Button>
            <Button
              color="red"
              variant="subtle"
              onClick={() => setConfirm('force')}
            >
              Force remove
            </Button>
          </>
        )}
      </Group>
      {confirm && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          <Stack gap="xs">
            <Text size="sm">
              {confirm === 'force'
                ? 'Force remove drops the device from Zigbee2MQTT without asking it to leave: for a device that is dead or gone. It stays joined until it is reset.'
                : 'Remove asks the device to leave the network. A sleeping device may need waking first.'}
            </Text>
            <Group gap="xs">
              <Button
                color="red"
                size="xs"
                loading={remove.isPending}
                onClick={() =>
                  remove.mutate(confirm === 'force', {
                    onSuccess: () => {
                      setConfirm(null)
                      onRemoved()
                    },
                  })
                }
              >
                {confirm === 'force' ? 'Force remove' : 'Remove'}{' '}
                {device.friendlyName}
              </Button>
              <Button
                size="xs"
                variant="default"
                onClick={() => setConfirm(null)}
              >
                Cancel
              </Button>
            </Group>
          </Stack>
        </Alert>
      )}
      {error && (
        <Text size="sm" c="red">
          {errorText(error)}
        </Text>
      )}
      {done && !error && (
        <Text size="sm" c="dimmed">
          {done}
        </Text>
      )}
    </Stack>
  )
}

function DeviceDetail({
  api,
  ieee,
  userRole,
  onClose,
}: {
  readonly api: ZigbeeApi
  readonly ieee: string
  readonly userRole: Role | null
  readonly onClose: () => void
}): ReactElement {
  const detail = useZigbeeDevice(api, ieee)
  const device = detail.data
  return (
    <Stack gap="md">
      {detail.error && (
        <Text size="sm" c="red">
          {errorText(detail.error)}
        </Text>
      )}
      {!device ? (
        !detail.error && <Loader size="sm" />
      ) : (
        <>
          <Text size="sm" c="dimmed">
            {[device.vendor, device.model, device.description]
              .filter(Boolean)
              .join(' · ') || 'Not recognised by Zigbee2MQTT'}
          </Text>
          {may(userRole, 'POST /api/v1/zigbee/devices/{ieee}/interview') && (
            <DeviceActions
              key={device.friendlyName}
              api={api}
              device={device}
              canRename={may(
                userRole,
                'POST /api/v1/zigbee/devices/{ieee}/rename'
              )}
              canRemove={may(
                userRole,
                'POST /api/v1/zigbee/devices/{ieee}/remove'
              )}
              onRemoved={onClose}
            />
          )}
          <Stack gap={4}>
            <Title order={5}>State</Title>
            {device.state ? (
              <Code block>{JSON.stringify(device.state, null, 2)}</Code>
            ) : (
              <Text size="sm" c="dimmed">
                No report since the gateway started listening. A sleeping device
                reports when it next wakes.
              </Text>
            )}
          </Stack>
          <Stack gap={4}>
            <Title order={5}>Exposes</Title>
            <Code block>{JSON.stringify(device.exposes, null, 2)}</Code>
          </Stack>
        </>
      )}
    </Stack>
  )
}

export function ZigbeePage({ api, userRole }: ZigbeePageProps): ReactElement {
  const devices = useZigbeeDevices(api)
  const network = useZigbeeNetwork(api)
  const [open, setOpen] = useState<string | null>(null)
  usePageTitle('Zigbee')
  const openName = devices.data?.find(d => d.ieeeAddress === open)?.friendlyName

  return (
    <Stack gap="md">
      <PageHeading
        title="Zigbee"
        actions={
          may(userRole, 'POST /api/v1/zigbee/permit-join') &&
          devices.isSuccess ? (
            <PermitJoin api={api} network={network.data} />
          ) : undefined
        }
      />
      {devices.error && (
        <Alert
          color="yellow"
          icon={<IconAlertTriangle size={16} />}
          title="Zigbee is unavailable"
        >
          {errorText(devices.error)}
        </Alert>
      )}
      <Grid>
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <InfoCard title="Devices" icon={IconDevices} component="section">
            {devices.data ? (
              <DeviceTable devices={devices.data} onOpen={setOpen} />
            ) : (
              !devices.error && <Loader size="sm" />
            )}
          </InfoCard>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <NetworkPanel network={network.data} error={network.error} />
        </Grid.Col>
      </Grid>
      <Drawer
        opened={open !== null}
        onClose={() => setOpen(null)}
        position="right"
        size="lg"
        title={openName ?? open}
      >
        {open !== null && (
          <DeviceDetail
            api={api}
            ieee={open}
            userRole={userRole}
            onClose={() => setOpen(null)}
          />
        )}
      </Drawer>
    </Stack>
  )
}
