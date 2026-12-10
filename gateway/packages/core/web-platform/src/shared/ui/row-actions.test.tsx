// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import { cleanup, renderWithProviders, screen } from '../test-utils/render'
import { RowActions } from './row-actions'

afterEach(() => cleanup())

describe('RowActions', () => {
  it('names its button for the row and runs the chosen action', async () => {
    const reset = vi.fn()
    const remove = vi.fn()
    renderWithProviders(
      <RowActions
        name="Alex Morgan"
        actions={[
          { label: 'Reset password', onClick: reset },
          { label: 'Remove', onClick: remove, danger: true },
        ]}
      />,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Actions for Alex Morgan' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Reset password' }))
    expect(reset).toHaveBeenCalledOnce()
    expect(remove).not.toHaveBeenCalled()
  })

  it('does not run a disabled action', async () => {
    const remove = vi.fn()
    renderWithProviders(<RowActions name="Sam Lee" actions={[{ label: 'Remove', onClick: remove, disabled: true }]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Actions for Sam Lee' }))
    const item = await screen.findByRole('menuitem', { name: 'Remove' })
    await userEvent.click(item, { pointerEventsCheck: 0 })
    expect(remove).not.toHaveBeenCalled()
  })
})
