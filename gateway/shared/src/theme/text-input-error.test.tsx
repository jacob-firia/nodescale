// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { MantineProvider, TextInput } from '@mantine/core'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { createIotTheme } from './create-iot-theme'

function field(props: { error?: string; disabled?: boolean }) {
  render(
    <MantineProvider theme={createIotTheme()}>
      <TextInput label="Setup code" {...props} />
    </MantineProvider>
  )
  return screen.getByLabelText('Setup code')
}

// The theme's colours are Mantine's input variables, never inline colours,
// so Mantine's :disabled and [data-error] rules still apply over them.
describe('TextInput colours', () => {
  afterEach(cleanup)

  it('sets the input tokens as variables on a plain field', () => {
    const input = field({})
    expect(input.style.getPropertyValue('--input-bg')).toBe(
      'var(--ct-color-surface-input)'
    )
    expect(input.style.getPropertyValue('--input-bd')).toBe(
      'var(--ct-color-border-input)'
    )
    expect(input.style.backgroundColor).toBe('')
    expect(input.style.borderColor).toBe('')
  })

  it('leaves the border to Mantine when the field has an error', () => {
    const input = field({ error: 'Wrong setup code' })
    expect(input.style.getPropertyValue('--input-bd')).toBe('')
    expect(input.getAttribute('data-error')).toBe('true')
  })

  it('sets no inline background on a disabled field', () => {
    const input = field({ disabled: true })
    expect(input.style.backgroundColor).toBe('')
  })
})
