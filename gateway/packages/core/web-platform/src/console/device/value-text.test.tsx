// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, screen } from '@testing-library/react'

import { renderWithApp } from '../test-utils/render'
import { cellValue, NOT_REPORTED, ValueText } from './value-text'

afterEach(cleanup)

describe('ValueText', () => {
  it('draws a value the device has not reported as the dimmed dash, named for a screen reader', () => {
    renderWithApp(<ValueText value={NOT_REPORTED} mono />)
    const dash = screen.getByRole('img', { name: 'Not reported' })
    expect(dash).toHaveTextContent('—')
    // The console's dimmed text colour, faded further, as on the Properties tab.
    expect(dash.getAttribute('style')).toContain(
      'color: var(--mantine-color-dimmed)'
    )
    expect(dash.getAttribute('style')).toContain('opacity: 0.6')
  })

  it('draws a reported value as itself, in the row text', () => {
    renderWithApp(<ValueText value="fd00::21" mono />)
    expect(screen.getByText('fd00::21')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Not reported' })).toBeNull()
  })

  it('gives a table cell the same dash', () => {
    renderWithApp(<div>{cellValue(NOT_REPORTED)}</div>)
    expect(
      screen.getByRole('img', { name: 'Not reported' })
    ).toBeInTheDocument()
  })
})
