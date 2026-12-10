// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmConditionBox — whose sentence the box shows.
 *
 * A record with only the data model's label gets a sentence built from its
 * fields. A device kind that words the alarm itself has already named the
 * reading and the threshold, so its sentence stands as it is, even once the
 * kind has also filled in the record's threshold.
 */

import { describe, it, expect, afterEach } from 'vitest'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '@iot/web-platform/shared/test-utils'
import type { KindWordedAlarm } from '../model/alarm.rules'
import { AlarmConditionBox } from './alarm-condition-box'

afterEach(cleanup)

const record = {
  message: 'Temperature above temp_high threshold',
  causality: 'threshold',
  hasSensorError: false,
  sensorErrors: [],
  threshold: 8,
  tripValue: null,
  sensorName: 'Air temperature',
} as unknown as KindWordedAlarm

describe('AlarmConditionBox', () => {
  it('builds a sentence from a record that has only its label', () => {
    renderWithProviders(<AlarmConditionBox alarm={record} />)
    expect(screen.getByText(/reached threshold/)).toBeInTheDocument()
  })

  it("shows the kind's own sentence as it is", () => {
    renderWithProviders(
      <AlarmConditionBox
        alarm={{
          ...record,
          message: 'Air temperature above the 8.0°C threshold',
          messageFromKind: true,
        }}
      />
    )
    expect(
      screen.getByText('Air temperature above the 8.0°C threshold')
    ).toBeInTheDocument()
  })

  it("wraps by the console's token, plain wrapping by default", () => {
    renderWithProviders(<AlarmConditionBox alarm={record} />)
    expect(
      screen.getByText(/reached threshold/).getAttribute('style') ?? ''
    ).toContain('text-wrap: var(--ct-alarm-condition-text-wrap, wrap)')
  })
})
