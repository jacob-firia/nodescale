// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A pack's alarm types, as the console draws them once the pack is composed:
 * the pill, the recovery hint and the unscoped Type filter. Made-up types
 * throughout; the framework names no pack's.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { composeWebPack } from '../../app/compose-web-pack'
import { AlarmTypeBadge } from '../../entities/alarm/ui/alarm-type-badge'
import { alarmRecovery } from '../../entities/alarm/model/alarm.rules'
import { getAlarmFilterConfig } from '../../features/filter-alarms/model/alarm-filter.types'
import type { WebPack } from '../../device-registry/contract'
import { clearAlarmTypes, registeredAlarmType } from './alarm-type-slots'

const probePack: WebPack = {
  id: 'probe',
  alarmTypes: {
    pump_stall: {
      label: 'Stalled Pump',
      filterLabel: 'Pump Stalled',
      color: 'orange',
      recovery: 'service',
      filterOrder: 15,
    },
    // Listed only where a kind names it: no filterOrder.
    valve_drift: { label: 'Valve Drift', color: 'violet' },
    // The framework draws this type itself.
    offline: { label: 'Gone', color: 'red', filterOrder: 1 },
  },
}

function badgeName(type: string): string | null {
  render(
    <MantineProvider>
      <AlarmTypeBadge type={type} />
    </MantineProvider>
  )
  return screen.getByRole('status').getAttribute('aria-label')
}

function typeOptions(): unknown[] {
  const filter = getAlarmFilterConfig().filters.find(f => f.key === 'type')
  return filter && 'options' in filter ? filter.options.map(o => o.value) : []
}

afterEach(() => {
  cleanup()
  clearAlarmTypes()
})

describe('alarm types a pack registers', () => {
  it('draws the pack’s pill for its type', () => {
    composeWebPack(probePack)
    expect(badgeName('pump_stall')).toBe('Alarm type: Stalled Pump')
  })

  it('keeps the framework’s own look for a type it draws', () => {
    composeWebPack(probePack)
    expect(badgeName('offline')).toBe('Alarm type: Offline')
  })

  it('reads an undescribed type as its own words', () => {
    expect(badgeName('pump_stall')).toBe('Alarm type: Pump Stall')
  })

  it('takes the recovery hint from the pack', () => {
    expect(alarmRecovery('pump_stall')).toBeNull()
    composeWebPack(probePack)
    expect(alarmRecovery('pump_stall')).toBe('service')
    expect(alarmRecovery('valve_drift')).toBeNull()
  })

  it('lists a type with a filterOrder in the unscoped Type filter, in place', () => {
    const before = typeOptions()
    composeWebPack(probePack)
    const after = typeOptions()
    // '' (All Types), then the framework's first option at 10, then ours at 15.
    expect(after.slice(0, 3)).toEqual(['', before[1], 'pump_stall'])
    expect(after).not.toContain('valve_drift')
    expect(after.filter(v => v === 'offline')).toHaveLength(1)
    expect(after).toHaveLength(before.length + 1)
  })

  it('labels the filter option with the pack’s filter label', () => {
    composeWebPack(probePack)
    const filter = getAlarmFilterConfig().filters.find(f => f.key === 'type')
    const option =
      filter && 'options' in filter
        ? filter.options.find(o => o.value === 'pump_stall')
        : undefined
    expect(option?.label).toBe('Pump Stalled')
  })

  it('composing the pack twice replaces its types', () => {
    composeWebPack(probePack)
    composeWebPack({ id: 'probe', alarmTypes: {} })
    expect(registeredAlarmType('pump_stall')).toBeUndefined()
  })
})
