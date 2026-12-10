// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { DeviceListCard } from './DeviceListCard'

afterEach(cleanup)

function card(secondary?: string) {
  render(
    <MantineProvider env="test">
      <DeviceListCard
        name="Maintenance Bay"
        primary="27.4°C"
        primaryLabel="Temperature"
        {...(secondary ? { secondary } : {})}
        actions={<button type="button">Identify device</button>}
      />
    </MantineProvider>
  )
  return within(screen.getByTestId('device-card-vitals'))
}

describe('DeviceListCard', () => {
  it('gives the row action its own line beside a primary value and battery', () => {
    const vitals = card('84%')
    expect(vitals.getByText('84%')).toBeTruthy()
    expect(vitals.queryByRole('button', { name: 'Identify device' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Identify device' })).toBeTruthy()
  })

  it('puts the row action beside the primary value when there is no battery', () => {
    const vitals = card()
    expect(vitals.getByText('27.4°C')).toBeTruthy()
    expect(vitals.getByRole('button', { name: 'Identify device' })).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Identify device' })).toHaveLength(1)
  })
})
