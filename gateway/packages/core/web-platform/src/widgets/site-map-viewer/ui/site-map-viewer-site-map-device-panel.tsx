// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DevicePanelContent Component
 *
 * Displays node details content. Used inside the aside panel.
 *
 * Follows the Color + Icon + Label pattern for accessibility.
 */

import { Suspense } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Alert,
  Badge,
  Button,
  Center,
  Divider,
  Group,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import {
  IconAlertCircle,
  IconCurrentLocation,
  IconExternalLink,
  IconMapPin,
  IconCircleCheck,
  IconCircleX,
  IconQuestionMark,
} from '@tabler/icons-react'

import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import {
  NODE_STATUS_CONFIG,
  type NodeStatusKey,
} from '../../../entities/node/ui/node-status-config'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import { useAsideStore } from '../../../app/stores/aside-store'
import { useRoleRestriction } from '../../../shared/lib/roles'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import {
  buildNavContext,
  withListState,
} from '../../../shared/lib/navigation-context'
import { useFleetSync } from '../../../shared/hooks/use-fleet-sync'
import type { SyncProperty } from '../../../shared/hooks/use-sync-status'
import {
  DEVICE_VIEW_MODEL_POLLING_INTERVAL,
  deviceViewModelsQueryOptions,
  selectDeviceById,
} from '../../../entities/device'
import { DimmedDash } from '../../../shared/ui/primary-value-cell'
import { useSiteMapStore } from '../api/site-map.store'
import { formatLatLon } from '../model/position-sync.rules'
import { usePlaceAtMyLocation } from './site-map-viewer-site-map-use-place-at-my-location'
import { HealthSection } from './site-map-viewer-site-map-device-panel-health-section'
import {
  resolveDeviceBadge,
  resolveDeviceKindDefinition,
} from '@iot/web-platform'
import { devicePath } from '../../../shared/lib/device-path'
import { NODE_SET } from '../../../shared/config'

/**
 * The device's own kind section, if its kind contributes one. Rendered without
 * Suspense because a summary section is presentational by construction — it can
 * only read fields the popover already holds — so kinds keep theirs eager.
 */
function KindSummarySection({
  node,
}: {
  readonly node: NodeSummary
}) {
  const Section = resolveDeviceKindDefinition(node)?.summarySection
  return Section ? <Section node={node} /> : null
}

/**
 * A dragged or "place at my location" write touches these two. Read through
 * the fleet endpoint so this panel shares the one cached request the map
 * already makes for the same fields, rather than opening a second poll.
 */
const POSITION_NV_PROPS: readonly SyncProperty[] = [
  { featureSet: NODE_SET, property: 'lat' },
  { featureSet: NODE_SET, property: 'lon' },
]

/** Where "Go to Device" leads, and the page it comes back to. */
export interface SiteMapDeviceLink {
  readonly path: (nodeId: string) => string
  readonly from: { readonly label: string; readonly to: string }
}

/** The default: the asset device page, back to the Site Map. */
export const DEFAULT_SITE_MAP_DEVICE_LINK: SiteMapDeviceLink = {
  path: id => devicePath(id),
  from: { label: 'Site Map', to: '/site-map' },
}

interface DevicePanelContentProps {
  readonly node: NodeSummary | undefined
  readonly deviceLink?: SiteMapDeviceLink
}

export function DevicePanelContent({
  node,
  deviceLink = DEFAULT_SITE_MAP_DEVICE_LINK,
}: DevicePanelContentProps): React.ReactElement {
  const startRepositioning = useSiteMapStore(s => s.startRepositioning)
  // Both position controls end in a write of the node's node.lat/lon.
  const positionRestriction = useRoleRestriction(
    'PUT /api/v1/nodes/{node_id}/properties'
  )
  const { placeAtMyLocation, isLocating, isSupported } = usePlaceAtMyLocation(
    node?.id
  )
  const { display } = useTemperatureFormatter()
  const positionSync = useFleetSync({ properties: POSITION_NV_PROPS })
  const navigate = useNavigate()
  const { search } = useLocation()
  const { closeAside } = useAsideStore()
  // The site list's "Primary Value" column, rendered by the same kind cell.
  // Not when the device has a Primary Temperature: that block below already
  // shows its hottest reading, which is the headline a temperature kind's cell
  // would repeat.
  const PrimaryValue =
    node && node.primaryTemp === null
      ? resolveDeviceKindDefinition(node)?.primaryValueCell
      : undefined
  // A kind's cell may read the device's view model (e.g. a pump's flow rate).
  // It comes from the same device view-model cache the site list reads — no
  // new request and no new poll clock — so the value moves with the device. A
  // device with no cell keeps the fetch off.
  const { data: kindViewModel } = useQuery({
    ...deviceViewModelsQueryOptions(DEVICE_VIEW_MODEL_POLLING_INTERVAL),
    enabled: PrimaryValue !== undefined,
    select: list => selectDeviceById(list, node?.id) ?? null,
  })

  if (!node) {
    return (
      <Center py="xl">
        <Text c="dimmed">Select a device to view details</Text>
      </Center>
    )
  }

  // Reported vs target position for an outstanding write. Shown only when a
  // target exists: a device sitting where the gateway last asked it to has no
  // divergence to report, and the marker's own place on the map already says
  // where that is.
  const latPair = positionSync.getPair<number>(node.id, NODE_SET, 'lat')
  const lonPair = positionSync.getPair<number>(node.id, NODE_SET, 'lon')
  const hasTargetPosition =
    latPair.target !== undefined || lonPair.target !== undefined

  const handleEditPosition = () => {
    if (node.lat === null || node.lng === null) return
    startRepositioning(node.id, { lat: node.lat, lng: node.lng })
  }

  const handleGoToDevice = () => {
    closeAside()
    navigate(deviceLink.path(node.id), {
      // withListState: Back restores the page's URL state as-left
      state: withListState(
        buildNavContext(deviceLink.from.to, [deviceLink.from]),
        search
      ),
    })
  }

  const config =
    NODE_STATUS_CONFIG[node.nodeStatus as NodeStatusKey]
  const StatusIcon = config.icon
  const OnlineIcon = node.online ? IconCircleCheck : IconCircleX

  // Colour + icon + label for the device's type, all three from the registry.
  // Each kind carries its own, and `resolveDeviceBadge` layers an active
  // capability's overrides on top, so a device whose capability has its own
  // badge shows that badge rather than its underlying wire kind's.
  //
  // The no-registry fallback is `Unknown`: an app that registers no pack
  // resolves nothing and should read as absent information.
  const definition = resolveDeviceKindDefinition(node)
  const badge = definition
    ? resolveDeviceBadge(definition, node)
    : { label: 'Unknown', color: 'gray', icon: IconQuestionMark }
  const DeviceTypeIcon = badge.icon
  const deviceTypeLabel = badge.label

  return (
    <Stack gap="md">
      {/* Status badges */}
      <Group gap="xs">
        <Badge
          color={config.color}
          leftSection={<StatusIcon size={12} aria-hidden="true" />}
          role="status"
          aria-label={`Device status: ${config.label}`}
        >
          {config.label}
        </Badge>
        <Badge
          color={node.online ? 'green' : 'gray'}
          leftSection={<OnlineIcon size={12} aria-hidden="true" />}
          role="status"
          aria-label={node.online ? 'Device online' : 'Device offline'}
        >
          {node.online ? 'Online' : 'Offline'}
        </Badge>
        <Badge
          color={badge.color}
          leftSection={<DeviceTypeIcon size={12} aria-hidden="true" />}
          role="status"
          aria-label={`Device type: ${deviceTypeLabel}`}
        >
          {deviceTypeLabel}
        </Badge>
      </Group>

      {/* Primary value — the site list's "Primary Value" column, rendered by
          the device kind's own cell. A device with a Primary Temperature
          shows that below instead. */}
      {PrimaryValue && (
        <Stack gap="xs">
          <Text size="xs" c="dimmed" tt="uppercase">
            Primary Value
          </Text>
          <Suspense fallback={<DimmedDash size="md" />}>
            <PrimaryValue
              device={node}
              vm={kindViewModel ?? null}
              size="md"
            />
          </Suspense>
        </Stack>
      )}

      {/* Temperature */}
      {node.primaryTemp !== null && (
        <Stack gap="xs">
          <Text size="xs" c="dimmed" tt="uppercase">
            Primary Temperature
          </Text>
          <Title order={3}>{display(node.primaryTemp)}</Title>
        </Stack>
      )}

      {/* Alarm alerts */}
      {node.activeAlarmCount > 0 && (
        <Alert color="red" icon={<IconAlertCircle size={16} />}>
          {node.activeAlarmCount} active alarm(s)
          {node.hasUnacknowledged ? ' — unacknowledged' : ''}
        </Alert>
      )}
      {node.hasUnacknowledged && node.activeAlarmCount === 0 && (
        <Alert color="yellow" icon={<IconAlertCircle size={16} />}>
          Unacknowledged alarm (RTN)
        </Alert>
      )}

      {/* Health metrics */}
      <HealthSection
        signalStrength={node.signalStrength}
        lastSeen={node.lastSeen}
        batterySoc={node.batterySoc}
        lampStatus={node.lampStatus ?? null}
      />

      {/* Kind-contributed status, if the device's kind offers one */}
      <KindSummarySection node={node} />

      {/* MAC Address */}
      <Stack gap="xs">
        <Text size="xs" c="dimmed" tt="uppercase">
          MAC Address
        </Text>
        <Text ff="'JetBrains Mono', monospace" size="sm">
          {node.macAddress}
        </Text>
      </Stack>

      {/* Position sync — reported vs target while a move is outstanding */}
      {hasTargetPosition && (
        <Stack gap="xs">
          <Text size="xs" c="dimmed" tt="uppercase">
            Position
          </Text>
          <Group justify="space-between" gap="xs">
            <Text size="xs" c="dimmed">
              Reported
            </Text>
            <Text size="xs" ff="'JetBrains Mono', monospace">
              {formatLatLon(latPair.reported, lonPair.reported)}
            </Text>
          </Group>
          <Group justify="space-between" gap="xs">
            <Text size="xs" c="dimmed">
              Target
            </Text>
            <Text size="xs" ff="'JetBrains Mono', monospace">
              {formatLatLon(latPair.target, lonPair.target)}
            </Text>
          </Group>
        </Stack>
      )}

      <Divider />
      <Button
        type="button"
        variant="adaptive"
        size="sm"
        fullWidth
        onClick={handleGoToDevice}
        rightSection={<IconExternalLink size={16} aria-hidden="true" />}
      >
        Go to Device
      </Button>
      <DisabledReason reason={positionRestriction}>
        <Button
          type="button"
          variant="outline"
          size="sm"
          fullWidth
          onClick={handleEditPosition}
          disabled={
            positionRestriction !== null ||
            node.lat === null ||
            node.lng === null
          }
          leftSection={<IconMapPin size={16} aria-hidden="true" />}
        >
          Edit Position
        </Button>
      </DisabledReason>
      {/* Deliberately NOT disabled for a null-position node: the GPS fix
          supplies the position, so a never-placed device is exactly where
          the button helps most. */}
      <DisabledReason reason={positionRestriction}>
        <Button
          type="button"
          variant="outline"
          size="sm"
          fullWidth
          onClick={placeAtMyLocation}
          loading={isLocating}
          disabled={positionRestriction !== null || !isSupported}
          leftSection={<IconCurrentLocation size={16} aria-hidden="true" />}
        >
          Place at My Location
        </Button>
      </DisabledReason>
      {positionRestriction === null && !isSupported && (
        <Text size="xs" c="dimmed">
          Your location needs a secure (HTTPS) connection — drag the marker with
          Edit Position instead.
        </Text>
      )}
    </Stack>
  )
}
