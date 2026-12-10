// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider, createTheme } from '@mantine/core'

import { useAccentColor } from './accent-color'

function Probe() {
  return <span data-testid="accent">{useAccentColor()}</span>
}

afterEach(cleanup)

describe('useAccentColor', () => {
  it("is Mantine's blue when the theme names no accent", () => {
    render(
      <MantineProvider env="test">
        <Probe />
      </MantineProvider>
    )
    expect(screen.getByTestId('accent').textContent).toBe('blue')
  })

  it('is the colour the theme names', () => {
    const theme = createTheme({ other: { accentColor: 'grape' } })
    render(
      <MantineProvider env="test" theme={theme}>
        <Probe />
      </MantineProvider>
    )
    expect(screen.getByTestId('accent').textContent).toBe('grape')
  })
})
