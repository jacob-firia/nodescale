// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'

import { InlineEditActions } from './InlineEditActions'

function renderWithProvider(ui: React.ReactElement) {
  return render(<MantineProvider>{ui}</MantineProvider>)
}

afterEach(cleanup)

describe('InlineEditActions', () => {
  const baseProps = {
    editing: false,
    isSaving: false,
    canEdit: true,
    entityName: 'Alarm Threshold',
    onStart: vi.fn(),
    onSave: vi.fn(),
    onCancel: vi.fn(),
  }

  it('renders a pencil when not editing', () => {
    renderWithProvider(<InlineEditActions {...baseProps} />)
    expect(
      screen.getByRole('button', { name: 'Edit Alarm Threshold' })
    ).toBeVisible()
  })

  it('calls onStart when pencil clicked', async () => {
    const onStart = vi.fn()
    renderWithProvider(<InlineEditActions {...baseProps} onStart={onStart} />)
    await userEvent.click(
      screen.getByRole('button', { name: 'Edit Alarm Threshold' })
    )
    expect(onStart).toHaveBeenCalledTimes(1)
  })

  it('renders Save + Cancel icons when editing', () => {
    renderWithProvider(<InlineEditActions {...baseProps} editing />)
    expect(
      screen.getByRole('button', { name: 'Save Alarm Threshold' })
    ).toBeVisible()
    expect(
      screen.getByRole('button', { name: 'Cancel Alarm Threshold edit' })
    ).toBeVisible()
  })

  it('disables pencil when canEdit=false', () => {
    renderWithProvider(<InlineEditActions {...baseProps} canEdit={false} />)
    expect(
      screen.getByRole('button', { name: 'Edit Alarm Threshold' })
    ).toBeDisabled()
  })

  it('calls onSave when save icon clicked', async () => {
    const onSave = vi.fn()
    renderWithProvider(
      <InlineEditActions {...baseProps} editing onSave={onSave} />
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Save Alarm Threshold' })
    )
    expect(onSave).toHaveBeenCalledTimes(1)
  })

  it('calls onCancel when cancel icon clicked', async () => {
    const onCancel = vi.fn()
    renderWithProvider(
      <InlineEditActions {...baseProps} editing onCancel={onCancel} />
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Cancel Alarm Threshold edit' })
    )
    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('uses enabledReason as the read-mode tooltip when canEdit=true', async () => {
    renderWithProvider(
      <InlineEditActions
        {...baseProps}
        enabledReason="Device offline — change will apply on reconnect"
      />
    )
    const pencil = screen.getByRole('button', { name: 'Edit Alarm Threshold' })
    expect(pencil).not.toBeDisabled()
    await userEvent.hover(pencil)
    // Tooltip is rendered in the DOM once hovered — presence is enough.
    // jsdom never finishes the opacity transition so toBeVisible() stays
    // false even though the text is there; assert findByText instead.
    expect(
      await screen.findByText('Device offline — change will apply on reconnect')
    ).toBeInTheDocument()
  })
})
