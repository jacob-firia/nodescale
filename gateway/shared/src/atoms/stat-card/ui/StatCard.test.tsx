// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'

import { StatCard } from './StatCard'

afterEach(cleanup)

function renderCard(ui: React.ReactElement) {
  return render(
    <MantineProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </MantineProvider>
  )
}

describe('StatCard description', () => {
  it('draws a string description as one dimmed line under the label', () => {
    const { container } = renderCard(
      <StatCard
        value="10 / 10"
        label="Devices Online"
        description="0 offline"
      />
    )
    const line = screen.getByText('0 offline')
    expect(line.tagName).toBe('P')
    expect(line).toHaveAttribute('data-size', 'xs')
    expect(line.previousElementSibling).toHaveTextContent('Devices Online')
    expect(container.querySelector('a')).toBeNull()
  })

  it('draws no description line without one', () => {
    renderCard(<StatCard value="3" label="Active Alarms" />)
    expect(screen.getByText('Active Alarms').nextElementSibling).toBeNull()
  })

  it('draws a description an app passes as an element', () => {
    renderCard(
      <StatCard
        value="10 / 10"
        label="Devices Online"
        description={<a href="/devices?status=pending">2 in setup</a>}
      />
    )
    expect(screen.getByRole('link', { name: '2 in setup' })).toHaveAttribute(
      'href',
      '/devices?status=pending'
    )
  })
})
