// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { DataField, DataList, InfoCard } from '@iot/ui/atoms'
import type { NodeDetail } from '../../../shared/api'
import { formatRssiWithPercent } from '..'
import { formatUptime } from '../../../shared/lib/format-uptime'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import { resolveDeviceTypeLabel } from '@iot/web-platform'
import { toFirmwareVersionRows } from '../../firmware'
import { useFirmwareTargets } from '../../firmware/api'

export interface DeviceInfoCardProps {
  readonly device: NodeDetail
}

export function DeviceInfoCard({ device }: DeviceInfoCardProps) {
  const { display: displayTemperature } = useTemperatureFormatter()
  // A row per image target the gateway serves; until the list arrives, a row
  // per version the node reports, by its id.
  const targets = useFirmwareTargets()
  const firmware = toFirmwareVersionRows(device.firmwareVersions, targets.data ?? [])
  const deviceType = resolveDeviceTypeLabel(device)
  const uptime = device.status?.uptime
    ? formatUptime(device.status.uptime)
    : '—'

  const lat =
    device.lat !== null && device.lat !== undefined
      ? device.lat.toFixed(6)
      : '—'
  const lng =
    device.lng !== null && device.lng !== undefined
      ? device.lng.toFixed(6)
      : '—'

  const pcbTemp = device.status?.pcbTemperature ?? null
  const meshRssi = device.status?.meshRssi ?? null

  return (
    <InfoCard title="Device Info">
      <DataList>
        <DataField label="Type" value={deviceType} />
        <DataField label="Uptime" value={uptime} mono />
        <DataField label="Latitude" value={lat} mono />
        <DataField label="Longitude" value={lng} mono />
        <DataField label="MAC Address" value={device.macAddress} mono />
        <DataField label="IP Address" value={device.ipAddress || '—'} mono />
        {firmware.map(row => (
          <DataField key={row.id} label={row.label} value={row.version ?? '—'} mono />
        ))}
        <DataField
          label="PCB Temp"
          value={pcbTemp !== null ? displayTemperature(pcbTemp) : '—'}
          mono
        />
        <DataField label="RSSI" value={formatRssiWithPercent(meshRssi)} mono />
      </DataList>
    </InfoCard>
  )
}
