// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { zAlarmListItem } from './alarm.queries'

// A site alarm row as the gateway serves it: a type only a pack declares,
// under the node `site`, with no MAC or device type.
const siteAlarm = {
  id: '51e727d1-9273-4f4d-8aa8-8bfd577be352',
  alarmId: 0,
  nodeId: 'site',
  nodeName: 'site',
  macAddress: '',
  type: 'acme_hold',
  message: 'Site held: acme',
  timestamp: '2026-11-10T11:27:01.754602Z',
  acknowledged: false,
  sensorId: null,
  sensorValue: null,
  threshold: null,
  location: { building: null, floor: null, room: null, zone: null },
  duration: 50,
  active: true,
  severity: 'warning',
  deviceType: null,
  rtnAt: null,
  acknowledgedAt: null,
  acknowledgedBy: null,
  sensorName: null,
  description: null,
  thresholdRtn: null,
  thresholdUnit: null,
  causality: 'binary',
  hasSensorError: false,
  sensorErrors: [],
  tripValue: null,
  tripAt: '2026-11-10T11:27:01.754602Z',
  occurrenceCount: 1,
  previousRtnAt: null,
}

describe('zAlarmListItem', () => {
  it('reads an alarm whose type a pack adds', () => {
    const parsed = zAlarmListItem.safeParse(siteAlarm)
    expect(parsed.success).toBe(true)
    expect(parsed.data?.type).toBe('acme_hold')
  })

  it('still reads a core alarm type', () => {
    expect(
      zAlarmListItem.parse({ ...siteAlarm, type: 'low_battery' }).type
    ).toBe('low_battery')
  })
})
