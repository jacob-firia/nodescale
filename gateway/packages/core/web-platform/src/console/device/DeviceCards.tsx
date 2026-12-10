// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ComponentType, ReactElement, ReactNode } from 'react'
import { Badge, Group, Text } from '@mantine/core'
import { IconDeviceUnknown } from '@tabler/icons-react'
import { useMediaQuery } from '@mantine/hooks'
import { MeshBadge } from '../../entities/mesh'
import { PageHeading } from '../../shared/ui/page-heading'

import { ToneBadge } from '../ui/ToneBadge'
import { DetailSection, LabeledRows } from './DetailSection'
import type { DeviceSummaryViewModel } from './device-detail.vm'

/** The way back to the roster, shown above every state of the page. */
/** The way back from a device page. */
export const BACK_TO_DEVICES = { label: 'All devices', to: '/devices' } as const

export interface DeviceKindBadge {
  readonly label: string
  readonly color?: string
  readonly icon: ComponentType<{ size?: number }>
}

/**
 * Page title: the device name and its status in the page's heading, its mesh
 * contact (the `contact` slot, the header freshness dot) at the heading's far
 * end in place of the gateway's; its kind and node id on the line below it.
 */
export function DeviceHeader({
  vm,
  kind,
  contact,
}: {
  readonly vm: DeviceSummaryViewModel
  readonly kind: DeviceKindBadge | null
  readonly contact?: ReactNode
}): ReactElement {
  const KindIcon = kind?.icon ?? IconDeviceUnknown
  // A phone shows a person's name for the node whole, wrapping it with its status under it;
  // wider screens keep the one-line heading.
  const isPhone = useMediaQuery('(max-width: 35.99em)') ?? false
  return (
    <>
      <PageHeading
        title={vm.name}
        back={BACK_TO_DEVICES}
        wrapTitle={isPhone}
        adornment={
          <>
            <ToneBadge tone={vm.statusTone} label={vm.statusLabel} />
            {/* Read-only: whether a node is detached is set in a developer build. */}
            {vm.isDetached && (
              <Badge variant="light" color="gray" radius="sm">
                Detached
              </Badge>
            )}
          </>
        }
        status={contact}
      />
      <Group gap="xs" wrap="wrap">
        {kind && (
          <Badge
            variant="light"
            radius="sm"
            color={kind.color ?? 'gray'}
            leftSection={<KindIcon size={12} />}
          >
            {kind.label}
          </Badge>
        )}
        <MeshBadge mesh={vm.mesh} />
        <Text size="sm" c="dimmed" ff="monospace">
          {vm.deviceId}
        </Text>
      </Group>
    </>
  )
}

/** Connection, signal, battery and last-seen: what every device can show. */
export function DeviceSummaryCard({
  vm,
}: {
  readonly vm: DeviceSummaryViewModel
}): ReactElement {
  return (
    <DetailSection title="Device" icon={IconDeviceUnknown}>
      <LabeledRows rows={vm.rows} />
    </DetailSection>
  )
}
