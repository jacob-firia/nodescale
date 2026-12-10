// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { EmptyState } from './EmptyState'

function renderWithProvider(ui: React.ReactElement) {
  return render(<MantineProvider env="test">{ui}</MantineProvider>)
}

afterEach(cleanup)

describe('EmptyState', () => {
  it('says what is empty, with its icon hidden from a screen reader', () => {
    const { container } = renderWithProvider(
      <EmptyState message="Nothing is being sent right now." />
    )
    expect(
      screen.getByText('Nothing is being sent right now.')
    ).toBeInTheDocument()
    const icon = container.querySelector('svg')
    expect(icon).toHaveAttribute('aria-hidden', 'true')
  })

  it('puts what the person can do under the sentence', () => {
    renderWithProvider(
      <EmptyState message="No updates.">
        <button type="button">Start an update</button>
      </EmptyState>
    )
    const sentence = screen.getByText('No updates.')
    const action = screen.getByRole('button', { name: 'Start an update' })
    expect(
      sentence.compareDocumentPosition(action) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('lets the sentence wrap under its icon rather than squeeze beside it', () => {
    renderWithProvider(<EmptyState message="No updates." />)
    const sentence = screen.getByText('No updates.')
    expect(sentence).toHaveStyle({ flexShrink: '0' })
    expect(sentence.parentElement).toHaveStyle({ flexWrap: 'wrap' })
  })
})
