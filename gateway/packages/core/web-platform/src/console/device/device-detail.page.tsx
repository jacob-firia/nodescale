// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Suspense, useMemo, type ReactElement } from 'react'
import {
  Anchor,
  Button,
  Container,
  Group,
  SimpleGrid,
  Stack,
  Tabs,
  Text,
  Title,
} from '@mantine/core'
import {
  IconAdjustmentsHorizontal,
  IconArrowLeft,
  IconDevices,
  IconDevicesOff,
  IconLayoutList,
  IconList,
  IconListDetails,
  IconTerminal2,
} from '@tabler/icons-react'
import {
  Link,
  Outlet,
  useNavigate,
  useOutletContext,
  useParams,
} from 'react-router-dom'
import { InfoCard } from '@iot/ui/atoms'
import { DeviceLogCard } from '../../widgets/device-log'
import { PageHeading } from '../../shared/ui/page-heading'
import { usePageTitle } from '../../shared/hooks'
import { Can } from '../../shared/ui/can'
import { RoleRestrictionNotice } from '../../shared/ui/restriction-notice'
import { useHostNetwork } from '../../widgets/site-settings'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import {
  FreshnessProvider,
  useDeviceContactFreshness,
} from '../../shared/lib/freshness'
import { FreshnessDot } from '../../shared/ui/freshness-dot'

import {
  DEVICE_TAB_LABELS,
  deviceTabPath,
  toDeviceTab,
  visibleDeviceTabs,
  type DeviceTab,
} from './device-routes'
import { isDevBuild } from '../../shared/config'
import { activeDeviceKind } from '../../device-registry/active'
import { SetupStrip } from './setup-status'
import { SettingsLeft, useSettingsLeft } from './settings-tab/SettingsLeft'
import { useChecklist } from './settings-tab/settings-tab.queries'
import { SettingsTab } from './settings-tab/SettingsTab'
import { PropertiesContainer } from './properties/properties.container'
import { TerminalView } from './terminal/TerminalView'
import { DeviceLinksContainer } from './links/device-links.container'
import { MeshNeighborsContainer } from './neighbors/mesh-neighbors.container'
import { BACK_TO_DEVICES, DeviceHeader, DeviceSummaryCard } from './DeviceCards'
import {
  isNotFoundError,
  useDeviceViewModel,
  type ConsoleDevice,
} from './device-detail.queries'
import { toDeviceContact, toDeviceSummaryViewModel } from './device-detail.vm'
import classes from './device-detail.module.css'

const TAB_ICONS: Record<DeviceTab, typeof IconDevices> = {
  overview: IconLayoutList,
  settings: IconAdjustmentsHorizontal,
  properties: IconListDetails,
  terminal: IconTerminal2,
}

/**
 * The device page (`/devices/:id`, `/devices/:id/:tab`).
 *
 * Fetches the device's view model; the header (name, status, mesh-contact dot,
 * kind, node id) sits above four tabs, each its own route so it can be linked
 * and reloaded:
 *
 *   - Overview: while the node is not set up, a strip saying what is left,
 *     linking to Settings. Then the registry decides: a registered kind renders
 *     its own overview view, anything else the
 *     generic summary; both end with the device's links (which radio, on
 *     which mesh, it is reached through), the node's mesh neighbors and its
 *     log (the framework's device log card).
 *   - Settings: the one place a node's settings are changed (its name, where
 *     it is, its commissioning settings, its alarm thresholds, whether it is
 *     in service); its tab carries how many setup items are left.
 *   - Properties: every feature set's reported and target values, editable.
 *   - Terminal: the node's firmware command line, through the gateway.
 *
 * Properties and Terminal are developer surfaces, shown only in a dev build
 * (`visibleDeviceTabs`); a production build has Overview and Settings.
 *
 * The dot is the core web platform's freshness dot, speaking for this device
 * alone: it reports the device's mesh contact (the gateway's last poll, its
 * miss count, its next poll), never the age of the browser's copy. Loading, a
 * device that does not exist, and an unreachable gateway each get their own
 * state.
 */
export function DeviceDetailPage(): ReactElement {
  const { id = '', tab: segment } = useParams()
  const query = useDeviceViewModel(id)
  const tab = toDeviceTab(segment)
  // The device's name once it loads; until then, or when it cannot, the page's own.
  usePageTitle(query.data?.name ?? 'Device')

  return (
    <FreshnessProvider>
      <Stack gap="lg">
        {matchQueryStatus(query, {
          pending: () => (
            <>
              <PageHeading title="Device" back={BACK_TO_DEVICES} />
              <InfoCard title="Device" icon={IconDevices} loading />
            </>
          ),
          error: error =>
            isNotFoundError(error) ? (
              <>
                <PageHeading title="Device" />
                <DeviceNotFound id={id} />
              </>
            ) : (
              <>
                <PageHeading title="Device" back={BACK_TO_DEVICES} />
                <DeviceUnavailable />
              </>
            ),
          success: device => <DeviceDetail device={device} tab={tab} />,
        })}
      </Stack>
    </FreshnessProvider>
  )
}

/** Feeds the header dot this device's mesh contact; renders nothing. */
function DeviceContactRegistration({
  device,
}: {
  readonly device: ConsoleDevice
}): null {
  const contact = useMemo(() => toDeviceContact(device), [device])
  useDeviceContactFreshness(contact, device.id)
  return null
}

function DeviceDetail({
  device,
  tab,
}: {
  readonly device: ConsoleDevice
  readonly tab: DeviceTab | null
}): ReactElement {
  const navigate = useNavigate()
  const tabs = visibleDeviceTabs()
  const definition = activeDeviceKind(device.kind)
  const summary = toDeviceSummaryViewModel(device, definition?.label ?? null)
  // Mantine draws a tab's right section, margin included, for any element it
  // is given, even one that renders nothing; so the badge is passed only while
  // something is left, or a finished node's later tabs sit 8 px to the right.
  const settingsLeft = useSettingsLeft(device.id)

  return (
    <Stack gap="lg">
      <DeviceContactRegistration device={device} />
      <DeviceHeader
        vm={summary}
        kind={
          definition
            ? {
                label: definition.label,
                icon: definition.icon,
                ...(definition.color ? { color: definition.color } : {}),
              }
            : null
        }
        contact={<FreshnessDot deviceOnly label />}
      />
      {tab === null ? (
        <TabNotFound id={device.id} />
      ) : (
        <Tabs
          value={tab}
          onChange={next => {
            const target = tabs.find(t => t === next)
            if (target) navigate(deviceTabPath(device.id, target))
          }}
          keepMounted={false}
        >
          <Tabs.List className={classes.tabList}>
            {tabs.map(t => {
              const Icon = TAB_ICONS[t]
              return (
                <Tabs.Tab
                  key={t}
                  value={t}
                  leftSection={<Icon size={16} />}
                  rightSection={
                    t === 'settings' && settingsLeft > 0 ? (
                      <SettingsLeft deviceId={device.id} />
                    ) : undefined
                  }
                >
                  {DEVICE_TAB_LABELS[t]}
                </Tabs.Tab>
              )
            })}
          </Tabs.List>
          <Tabs.Panel value={tab} pt="lg">
            <Outlet context={{ device } satisfies DeviceOutletContext} />
          </Tabs.Panel>
        </Tabs>
      )}
    </Stack>
  )
}

/**
 * What the device page hands the tab it shows, through the router's outlet:
 * the device. A pack's propless contribution inside a tab (an identity fact)
 * reads it with `useOutletContext`.
 */
export interface DeviceOutletContext {
  readonly device: ConsoleDevice
}

/**
 * The tab the address names, the device page's child route (the bare page is
 * the overview). The page shows "no such tab" itself, so this draws only a
 * tab the build offers.
 */
export function DeviceTabContent(): ReactElement | null {
  const { device } = useOutletContext<DeviceOutletContext>()
  switch (toDeviceTab(useParams().tab)) {
    case 'overview':
      return <OverviewTab device={device} />
    case 'settings':
      return <SettingsTab device={device} />
    // The developer tabs, left out of a production build entirely.
    case 'properties':
      return isDevBuild ? <PropertiesContainer deviceId={device.id} /> : null
    case 'terminal':
      return isDevBuild ? (
        <>
          <RoleRestrictionNotice operation={TERMINAL_OPERATION}>
            The device terminal sends commands straight to a node.
          </RoleRestrictionNotice>
          <Can do={TERMINAL_OPERATION}>
            <TerminalTab device={device} />
          </Can>
        </>
      ) : null
    default:
      return null
  }
}

const TERMINAL_OPERATION = 'POST /api/v1/nodes/{node_id}/cmd'

/** The terminal, told which gateway it reaches the node through. */
function TerminalTab({
  device,
}: {
  readonly device: ConsoleDevice
}): ReactElement {
  const hostname = useHostNetwork().data?.hostname?.trim() || null
  return (
    <TerminalView
      deviceId={device.id}
      deviceName={device.name}
      macAddress={device.macAddress}
      isOnline={device.isOnline}
      gateway={hostname}
    />
  )
}

/**
 * The Overview shows a node's state and changes nothing: an unfinished node
 * gets the setup strip, pointing at the Settings tab where the work is done.
 * The cards below use the page's full width, their own grids deciding the
 * columns.
 */
function OverviewTab({
  device,
}: {
  readonly device: ConsoleDevice
}): ReactElement {
  const definition = activeDeviceKind(device.kind)
  const Overview = definition?.overviewView

  // The kind's own view loads lazily. The cards below it wait inside the same
  // boundary: shown first, they would be pushed down the page when the view
  // arrives, a layout shift across the whole tab.
  return (
    <Stack gap="lg">
      <OverviewSetupStrip deviceId={device.id} />
      <Suspense fallback={<InfoCard loading />}>
        <Stack gap="lg">
          {Overview ? (
            <Overview />
          ) : (
            <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
              <DeviceSummaryCard
                vm={toDeviceSummaryViewModel(device, definition?.label ?? null)}
              />
            </SimpleGrid>
          )}
          <DeviceLinksContainer
            nodeId={device.id}
            deviceId={device.macAddress}
          />
          <MeshNeighborsContainer
            deviceId={device.id}
            isOnline={device.isOnline}
          />
          <DeviceLogCard nodeId={device.id} />
        </Stack>
      </Suspense>
    </Stack>
  )
}

/**
 * What the checklist still wants, while it wants anything. It follows the
 * checklist alone, so a node that is offline still shows what is left.
 */
function OverviewSetupStrip({
  deviceId,
}: {
  readonly deviceId: string
}): ReactElement | null {
  const items = useChecklist(deviceId).data?.items
  if (!items) return null
  return <SetupStrip items={items} to={deviceTabPath(deviceId, 'settings')} />
}

function TabNotFound({ id }: { readonly id: string }): ReactElement {
  return (
    <InfoCard title="Not found" icon={IconDevices}>
      <Stack gap="xs">
        <Text size="sm" c="dimmed">
          The device page has no such tab.
        </Text>
        <Anchor component={Link} to={deviceTabPath(id, 'overview')} size="sm">
          Back to the overview
        </Anchor>
      </Stack>
    </InfoCard>
  )
}

/**
 * An id the gateway does not know: the console's not-found pattern (a large
 * icon, a title, the id in a sentence, and the ways out), centred on the page.
 */
function DeviceNotFound({ id }: { readonly id: string }): ReactElement {
  const navigate = useNavigate()
  return (
    <Container size="sm" py="xl" w="100%">
      <Stack align="center" gap="lg" ta="center">
        <IconDevicesOff
          size={80}
          stroke={1.5}
          color="var(--mantine-color-dimmed)"
          aria-hidden="true"
        />
        <div>
          <Title order={1} mb="xs">
            Device not found
          </Title>
          <Text size="lg" c="dimmed" style={{ textWrap: 'balance' }}>
            No device with the id{' '}
            <Text span ff="monospace" inherit>
              {id}
            </Text>{' '}
            is registered with this gateway.
          </Text>
        </div>
        <Group justify="center" gap="md">
          <Button
            variant="outline"
            leftSection={<IconArrowLeft size={18} aria-hidden="true" />}
            onClick={() => navigate(-1)}
          >
            Go back
          </Button>
          <Button
            component={Link}
            to={BACK_TO_DEVICES.to}
            leftSection={<IconList size={18} aria-hidden="true" />}
          >
            Site List
          </Button>
        </Group>
      </Stack>
    </Container>
  )
}

function DeviceUnavailable(): ReactElement {
  return (
    <InfoCard title="Device" icon={IconDevices}>
      <Text size="sm" c="dimmed">
        Device unavailable — the gateway API could not be reached.
      </Text>
    </InfoCard>
  )
}
