// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceCard — the Assets list's mobile card.
 *
 * Built on the shared DeviceListCard scaffold. Kind-aware without naming a
 * kind: the state pill and the headline value both come from whichever kind
 * claims the device, through its registry slots, and a device no kind claims
 * falls back to the canonical status indicator. Prominent type-defining value +
 * battery; a quiet mesh + freshness meta line; alarms and the conditions a
 * pack calls out for the device (`WebPack.deviceCardFlags`) only when present.
 *
 * Carries the Identify control in the scaffold's `actions` slot. The desktop
 * table puts Identify in its own column, which is `showInCard: false` — so for
 * a while the card had no Identify at all, and commissioning is done from a
 * phone because a laptop in the dust and sun is not practical.
 */

import { Badge, Group, Text } from '@mantine/core'
import { MeshBadge, meshOfViewModel } from '../../../entities/mesh'
import { IconAlertOctagon } from '@tabler/icons-react'
import { DeviceListCard } from '@iot/ui/widgets/data-table'
import { IdentifyToggleButton } from '../../../features/identify-node'
import type { NodeSummary } from '../../../shared/api'
import { getEffectiveBatterySoc } from '../../../entities/device/model/device.rules'
import {
  resolveDeviceKindDefinition,
  resolveDeviceTypeLabel,
} from '@iot/web-platform'
import { BatteryIndicator } from '../../../shared/ui/battery-indicator'
import { SignalBars } from '../../../shared/ui/signal-bars'
import { RelativeTime } from '../../../shared/ui/relative-time'
import { StatusIndicator } from './asset-list-assets-status-indicator'
import { PrimaryValueDisplay } from './asset-list-assets-primary-value-display'
import {
  toDeviceCardVm,
  deviceCardPrimaryLabel,
} from './asset-list-assets-device-card.presenter'
import { useRoleMayDo } from '../../../shared/lib/roles'

export interface DeviceCardProps {
  device: NodeSummary
  /**
   * The row's kind view model, when the list has loaded one. `unknown` because
   * this is the exact payload `DeviceKindPrimaryValueCellProps.vm` declares:
   * the shape belongs to whichever kind renders the cell, and it is that kind's
   * `primaryValueCell` — not this generic surface — that narrows it.
   */
  kindViewModel?: unknown
  /**
   * Opens this device's detail. Required alongside the Identify control: a card
   * carrying a control can't sit inside a `role="button"` row, so the name is
   * the keyboard route in (see `DeviceListCard.onNameActivate`).
   */
  onOpen?: () => void
  /**
   * Draw the battery. False where the list leaves out its Battery column
   * because no device shown reports one: a dash on every card says nothing,
   * and without it the Identify control sits beside the primary value.
   */
  showBattery?: boolean
}

export function DeviceCard({
  device,
  kindViewModel,
  onOpen,
  showBattery = true,
}: DeviceCardProps) {
  const vm = toDeviceCardVm(device)
  const canIdentify = useRoleMayDo(
    'POST /api/v1/nodes/{node_id}/identify'
  )
  const kindVm = kindViewModel ?? null

  // The row's state pill comes from whichever kind claims this device, through
  // its `listStateBadge` slot — the card names no kind and asks for no kind by
  // key. A kind that declares no badge, and a device no kind claims, both fall
  // through to the canonical status chip, which is also what a row shows before
  // its view model arrives.
  const KindStateBadge = resolveDeviceKindDefinition(device)?.listStateBadge
  const state =
    kindVm && KindStateBadge ? (
      <KindStateBadge vm={kindVm} />
    ) : (
      <StatusIndicator
        device={{
          nodeStatus: device.nodeStatus,
          hasUnacknowledged: device.hasUnacknowledged,
        }}
        size="sm"
      />
    )

  const meta = (
    <Group gap={6} wrap="nowrap" align="center">
      <SignalBars
        strength={device.signalStrength}
        size="sm"
        showLabel
        dimmed={!device.online}
      />
      <Text span c="dimmed">
        ·
      </Text>
      <Text span c={vm.freshnessTone === 'stale' ? 'red' : 'dimmed'}>
        {device.lastSeen ? <RelativeTime ts={device.lastSeen} /> : 'Never seen'}
      </Text>
    </Group>
  )

  const f = vm.footer
  const footer = f.show ? (
    <>
      {f.alarmCount > 0 ? (
        <Badge
          color="red"
          variant="filled"
          leftSection={<IconAlertOctagon size={11} aria-hidden="true" />}
          role="status"
          aria-label={`${f.alarmCount} active alarms`}
        >
          {f.alarmCount} alarm{f.alarmCount !== 1 ? 's' : ''}
          {f.unacked ? ' · unacked' : ''}
        </Badge>
      ) : null}
      {f.flags.map(({ label, icon: FlagIcon }) => (
        <Group key={label} gap={4} wrap="nowrap">
          <FlagIcon
            size={13}
            color="var(--mantine-color-red-6)"
            aria-hidden="true"
          />
          <Text size="xs" fw={600} c="red">
            {label}
          </Text>
        </Group>
      ))}
    </>
  ) : undefined

  return (
    <DeviceListCard
      name={device.name}
      monoName
      typeLabel={
        <>
          {resolveDeviceTypeLabel(device)}{' '}
          <MeshBadge mesh={meshOfViewModel(kindVm)} />
        </>
      }
      state={state}
      primary={
        <PrimaryValueDisplay device={device} size="md" kindViewModel={kindVm} />
      }
      primaryLabel={deviceCardPrimaryLabel(device)}
      {...(showBattery
        ? {
            secondary: (
              <BatteryIndicator
                soc={getEffectiveBatterySoc(
                  device.batterySoc,
                  device.batteryLevel
                )}
                size="sm"
                showLabel
                dimmed={!device.online}
              />
            ),
          }
        : {})}
      {...(canIdentify && {
        actions: (
          <IdentifyToggleButton
            nodeId={device.id}
            doId={device.doId}
            isOnline={device.online}
          />
        ),
      })}
      {...(onOpen ? { onNameActivate: onOpen } : {})}
      meta={meta}
      {...(footer ? { footer } : {})}
    />
  )
}
