// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import type { z } from 'zod'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import type { zEnvSensorViewModel } from '@iot/web-platform/shared/api/generated/zod.gen'
import { EnvTrendCard } from './EnvTrendCard'
import {
  periodHoursOf,
  pickEnvSensor,
  toEnvReadings,
  toEnvThresholds,
} from './env-trend.build'
import { useUnitsStore } from '@iot/web-platform/app/stores'
import { toEnvTrendViewModel } from './env-trend.vm'
import { useDemoDevices, useDeviceEnvironmentTrends } from './env-trend.queries'

const EMPTY_VM = toEnvTrendViewModel({ readings: [] })

interface DeviceEnvProps {
  readonly deviceId: string
  readonly deviceName: string
  readonly sensor: z.output<typeof zEnvSensorViewModel>
}

/** Inner container: fetch one sensor's samples → VM → card. */
function DeviceEnv({
  deviceId,
  deviceName,
  sensor,
}: DeviceEnvProps): ReactElement {
  const trendsQuery = useDeviceEnvironmentTrends(deviceId)
  const temperatureUnit = useUnitsStore(s => s.temperatureUnit)
  const thresholds = toEnvThresholds(sensor)

  const render = (trends?: Parameters<typeof toEnvReadings>[0]) => {
    const readings = toEnvReadings(trends, sensor, Date.now())
    const periodHours = periodHoursOf(readings)
    const vm = toEnvTrendViewModel({
      readings,
      thresholds,
      temperatureUnit,
      ...(periodHours !== undefined ? { periodHours } : {}),
    })
    return <EnvTrendCard vm={vm} subtitle={deviceName} />
  }

  return matchQueryStatus(trendsQuery, {
    pending: () => <EnvTrendCard vm={EMPTY_VM} subtitle={deviceName} loading />,
    // Without its history the card still has the live reading.
    error: () => render(),
    success: trends => render(trends),
  })
}

/**
 * Environmental-trend tile for the demo dashboard: the first environmental
 * sensor in the roster, its temperature and humidity against its alarm
 * thresholds. A roster with no sensor renders the empty state.
 */
export function EnvTrendCardContainer(): ReactElement {
  const devicesQuery = useDemoDevices()

  return matchQueryStatus(devicesQuery, {
    pending: () => <EnvTrendCard vm={EMPTY_VM} loading />,
    error: () => <EnvTrendCard vm={EMPTY_VM} />,
    success: page => {
      const device = pickEnvSensor(page.items)
      if (device?.kind !== 'env_sensor') return <EnvTrendCard vm={EMPTY_VM} />
      return (
        <DeviceEnv
          deviceId={device.id}
          deviceName={device.name}
          sensor={device.envSensor}
        />
      )
    },
  })
}
