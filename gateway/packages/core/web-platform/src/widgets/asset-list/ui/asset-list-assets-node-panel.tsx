// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * NodeDetailPanel Component
 *
 * Side sheet for sidebar/bottom sheet display: a shared frame — header, type
 * badge, footer link — around whatever section the device's own kind
 * contributes through its `listDetailPanel` registry slot. This file names no
 * kind; a device no kind claims gets the app's generic fallback panel.
 *
 * Used by:
 * - AssetsPage row click
 * - a kind's own data grid row click
 */

import { Suspense } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import {
  Badge,
  Button,
  Center,
  Divider,
  Group,
  Skeleton,
  Stack,
  Text,
} from '@mantine/core'
// A media query, not responsive props: Button size prop does not accept responsive objects; touch targets require JS-driven sizing
import { useMediaQuery } from '@mantine/hooks'
import { IconExternalLink, IconMap2 } from '@tabler/icons-react'
import { fetchResource } from '../../../shared/lib/api-client'
import {
  NODE_STATUS_CONFIG,
  type NodeStatusKey,
} from '../../../entities/node'
import { zServedNodeDetail } from '../../../shared/api/served-schemas'
import type { NodeDetail } from '../../../shared/api'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { useAsideStore } from '../../../app/stores/aside-store'
import {
  DEFAULT_CONTEXT,
  withListState,
  type NavigationContext,
} from '../../../shared/lib/navigation-context'
import { DETAIL_POLLING_INTERVAL } from '../domain/assets-constants'
import {
  resolveDeviceKindDefinition,
  resolveDeviceTypeLabel,
} from '@iot/web-platform'
import { devicePath } from '../../../shared/lib/device-path'

interface NodeDetailPanelProps {
  /** Node ID to display */
  nodeId: string
  /** Optional callback when navigating to node detail */
  onNavigate?: () => void
  /** Optional navigation context for breadcrumb trails */
  navContext?: NavigationContext
}

/**
 * Loading skeleton for the panel
 */
function PanelSkeleton() {
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Stack gap="xs">
          <Skeleton height={24} width={160} />
          <Skeleton height={16} width={100} />
        </Stack>
        <Skeleton height={24} width={80} />
      </Group>
      <Divider />
      <Skeleton height={28} width={120} />
      <Skeleton height={100} />
      <Divider />
      <Skeleton height={60} />
      <Skeleton height={40} />
    </Stack>
  )
}

/**
 * The device's own kind section. Every panel is a lazy slot payload — a list
 * has no reason to carry any of them until a row is opened — so the skeleton
 * covers the chunk fetch, which is the same thing the sheet shows while the
 * device detail itself is loading.
 */
function KindDetailPanel({ device }: { readonly device: NodeDetail }) {
  const Panel = resolveDeviceKindDefinition(device)?.listDetailPanel
  if (!Panel) return null
  return (
    <Suspense fallback={<PanelSkeleton />}>
      <Panel device={device} />
    </Suspense>
  )
}

/**
 * Quick-view panel for node details.
 *
 * Device-specific content comes from the resolved kind's `listDetailPanel`
 * slot, so this component branches on no role of its own.
 */
export function NodeDetailPanel({
  nodeId,
  onNavigate,
  navContext,
}: NodeDetailPanelProps): React.ReactElement {
  const navigate = useNavigate()
  // The list's filter/sort/search/page state lives in the URL — stamp it onto
  // the deepest breadcrumb so Back restores the list as-left.
  const { search } = useLocation()
  const { closeAside } = useAsideStore()

  const isMobile = useMediaQuery('(max-width: 48em)')
  const buttonSize = isMobile ? 'md' : 'sm'

  const detailQuery = useQuery({
    queryKey: nodeKeys.detail(nodeId),
    queryFn: () =>
      fetchResource(`/nodes/${nodeId}`, zServedNodeDetail),
    enabled: !!nodeId,
    refetchInterval: DETAIL_POLLING_INTERVAL,
    staleTime: DETAIL_POLLING_INTERVAL - 500,
  })

  const handleGoToNode = () => {
    onNavigate?.()
    closeAside()
    navigate(devicePath(nodeId), {
      state: withListState(navContext ?? DEFAULT_CONTEXT, search),
    })
  }

  const handleShowOnSiteMap = () => {
    onNavigate?.()
    closeAside()
    // The site map handles ?node=: centers, highlights, opens the panel.
    navigate(`/site-map?node=${nodeId}`)
  }

  return matchQueryStatus(detailQuery, {
    pending: () => <PanelSkeleton />,
    error: () => (
      <Center py="xl">
        <Text c="dimmed">Failed to load device details</Text>
      </Center>
    ),
    empty: () => (
      <Center py="xl">
        <Text c="dimmed">Device not found</Text>
      </Center>
    ),
    success: device => {
      const deviceType = resolveDeviceTypeLabel(device)

      const statusCfg =
        NODE_STATUS_CONFIG[device.nodeStatus as NodeStatusKey] ??
        NODE_STATUS_CONFIG.normal
      const StatusIcon = statusCfg.icon

      return (
        <Stack gap="md">
          {/* ── Shared Header (name is in the aside title bar) ── */}
          <Group justify="space-between" align="center">
            <Text size="sm" c="dimmed">
              {deviceType}
            </Text>
            <Badge
              size="sm"
              color={statusCfg.color}
              leftSection={<StatusIcon size={10} aria-hidden="true" />}
              role="status"
              aria-label={`Status: ${statusCfg.shortLabel}`}
            >
              {statusCfg.shortLabel}
            </Badge>
          </Group>

          {/* Zone (if available) */}
          {device.location?.zone && (
            <Text size="sm" c="dimmed">
              Zone:{' '}
              <Text span fw={500}>
                {device.location.zone}
              </Text>
            </Text>
          )}

          <Divider />

          {/* ── Kind-contributed content ── */}
          <KindDetailPanel device={device} />

          {/* ── Shared Footer ── */}
          {/* A media query, not responsive props: Button size prop does not accept responsive objects; touch targets require JS-driven sizing */}
          <Button
            fullWidth
            size={buttonSize}
            variant="adaptive"
            leftSection={<IconExternalLink size={16} />}
            onClick={handleGoToNode}
          >
            Go To Device
          </Button>

          <Button
            fullWidth
            size={buttonSize}
            variant="light"
            leftSection={<IconMap2 size={16} />}
            onClick={handleShowOnSiteMap}
          >
            Show on Site Map
          </Button>
        </Stack>
      )
    },
  })
}
