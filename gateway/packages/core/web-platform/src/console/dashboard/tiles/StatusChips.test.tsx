// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { StatusChips } from './StatusChips'

afterEach(cleanup)

describe('StatusChips', () => {
  it('names each link with its state, and dots it by tone', () => {
    render(
      <MantineProvider env="test">
        <StatusChips
          items={[
            { label: 'Cloud', statusLabel: 'Unavailable', tone: 'neutral' },
            { label: 'Wi-SUN', statusLabel: 'Up', tone: 'normal' },
          ]}
        />
      </MantineProvider>
    )
    const list = screen.getByRole('list', { name: 'Connections' })
    const cloud = screen.getByRole('listitem', { name: 'Cloud: Unavailable' })
    const wisun = screen.getByRole('listitem', { name: 'Wi-SUN: Up' })
    expect(list).toContainElement(cloud)
    expect(cloud.querySelector('[data-tone]')).toHaveAttribute(
      'data-tone',
      'neutral'
    )
    expect(wisun.querySelector('[data-tone]')).toHaveAttribute(
      'data-tone',
      'normal'
    )
  })

  it('draws nothing without links', () => {
    const { container } = render(
      <MantineProvider env="test">
        <StatusChips items={[]} />
      </MantineProvider>
    )
    expect(container.querySelector('ul')).toBeNull()
  })
})
