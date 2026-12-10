// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The environmental sensor's humidity alarm, as the environment pack
 * describes it: a cyan "Humidity" pill, a self-clearing recovery hint, and no
 * place in the alarm page's unscoped Type filter. Without the pack the
 * platform knows nothing of the type.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { composeWebPack } from '@iot/web-platform'
import { AlarmTypeBadge, alarmRecovery } from '@iot/web-platform/entities/alarm'
import { getAlarmFilterConfig } from '@iot/web-platform/features/filter-alarms'

import { environmentWebPack } from './device-registry'

function typeValues(): unknown[] {
  const filter = getAlarmFilterConfig().filters.find(f => f.key === 'type')
  return filter && 'options' in filter ? filter.options.map(o => o.value) : []
}

describe('environmentWebPack.alarmTypes', () => {
  afterEach(() => composeWebPack({ ...environmentWebPack, alarmTypes: {} }))

  it('leaves the humidity type unknown to the platform without the pack', () => {
    composeWebPack({ ...environmentWebPack, alarmTypes: {} })
    expect(alarmRecovery('humidity')).toBeNull()
  })

  it('draws the humidity pill and marks it self-clearing', () => {
    composeWebPack(environmentWebPack)
    render(
      <MantineProvider>
        <AlarmTypeBadge type="humidity" />
      </MantineProvider>
    )
    expect(
      screen.getByRole('status', { name: 'Alarm type: Humidity' })
    ).toHaveTextContent('Humidity')
    expect(alarmRecovery('humidity')).toBe('self-clearing')
  })

  it('keeps humidity out of the unscoped Type filter', () => {
    composeWebPack(environmentWebPack)
    expect(typeValues()).not.toContain('humidity')
  })
})
