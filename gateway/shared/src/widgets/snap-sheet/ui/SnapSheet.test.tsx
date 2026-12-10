// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'

import { SnapSheet } from './SnapSheet'

function renderSheet(ui: React.ReactElement) {
  return render(<MantineProvider env="test">{ui}</MantineProvider>)
}

afterEach(cleanup)

describe('SnapSheet', () => {
  it('is a modal dialog named by its title, so a screen reader hears which panel opened', async () => {
    renderSheet(
      <SnapSheet open onClose={() => {}} title="Alarm Details">
        <p>Panel body</p>
      </SnapSheet>
    )

    const sheet = await screen.findByRole('dialog', { name: 'Alarm Details' })
    expect(sheet).toHaveAttribute('aria-modal', 'true')
  })

  it('takes its name from the title when a custom header is drawn instead', async () => {
    renderSheet(
      <SnapSheet
        open
        onClose={() => {}}
        title="Alarm Details"
        header={<h3>Custom header</h3>}
      >
        <p>Panel body</p>
      </SnapSheet>
    )

    expect(
      await screen.findByRole('dialog', { name: 'Alarm Details' })
    ).toBeInTheDocument()
    expect(screen.getByText('Custom header')).toBeInTheDocument()
  })

  it('has no dialog role without a title', async () => {
    renderSheet(
      <SnapSheet open onClose={() => {}}>
        <p>Panel body</p>
      </SnapSheet>
    )

    await screen.findByText('Panel body')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('closes on Escape, as a modal dialog does', async () => {
    const onClose = vi.fn()
    renderSheet(
      <SnapSheet open onClose={onClose} title="Sort & Filters">
        <p>Panel body</p>
      </SnapSheet>
    )

    await screen.findByRole('dialog', { name: 'Sort & Filters' })
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('names the backdrop that closes it, so no button is left unnamed', async () => {
    renderSheet(
      <SnapSheet open onClose={() => {}} title="Alarm Details">
        <p>Panel body</p>
      </SnapSheet>
    )

    const backdrop = await screen.findByRole('button', { name: 'Close' })
    expect(backdrop).toHaveClass('react-modal-sheet-backdrop')
  })

  it('leaves Escape alone while closed', () => {
    const onClose = vi.fn()
    renderSheet(
      <SnapSheet open={false} onClose={onClose} title="Sort & Filters">
        <p>Panel body</p>
      </SnapSheet>
    )

    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
  })
})
