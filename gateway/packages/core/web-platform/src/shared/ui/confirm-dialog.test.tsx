// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { screen } from '@testing-library/react'
import { renderWithProviders, cleanup } from '../test-utils/render'
import { ConfirmDialog } from './confirm-dialog'

afterEach(() => {
  cleanup()
})

describe('ConfirmDialog', () => {
  it('names its close button, so a screen reader can find it', async () => {
    const onClose = vi.fn()
    renderWithProviders(
      <ConfirmDialog
        opened
        onClose={onClose}
        onConfirm={vi.fn()}
        title="Start the mesh radio?"
      >
        Devices reconnect.
      </ConfirmDialog>
    )

    await userEvent.click(await screen.findByRole('button', { name: 'Close' }))

    expect(onClose).toHaveBeenCalledOnce()
  })

  describe('typedConfirmation', () => {
    function renderTyped(onConfirm = vi.fn(), opened = true) {
      return renderWithProviders(
        <ConfirmDialog
          opened={opened}
          onClose={vi.fn()}
          onConfirm={onConfirm}
          title="Switch the gateway to Lab-Net-4?"
          confirmLabel="Switch network"
          variant="danger"
          typedConfirmation="Lab-Net-4"
        >
          Every device logs in again.
        </ConfirmDialog>
      )
    }

    it('enables the button only once the text is typed exactly', async () => {
      const onConfirm = vi.fn()
      renderTyped(onConfirm)
      const field = await screen.findByRole('textbox', {
        name: 'Type Lab-Net-4 to confirm',
      })
      const button = screen.getByRole('button', { name: 'Switch network' })
      expect(button).toBeDisabled()

      await userEvent.type(field, 'Lab-Net-')
      expect(button).toBeDisabled()
      await userEvent.type(field, '4')
      expect(button).toBeEnabled()

      await userEvent.click(button)
      expect(onConfirm).toHaveBeenCalledOnce()
    })

    it('matches case and every character, with no trimming', async () => {
      renderTyped()
      const field = await screen.findByRole('textbox', {
        name: 'Type Lab-Net-4 to confirm',
      })
      const button = screen.getByRole('button', { name: 'Switch network' })

      await userEvent.type(field, 'lab-net-4')
      expect(button).toBeDisabled()
      await userEvent.clear(field)
      await userEvent.type(field, 'Lab-Net-4 ')
      expect(button).toBeDisabled()
    })

    it('starts empty each time it opens', async () => {
      const { rerender } = renderTyped()
      await userEvent.type(
        await screen.findByRole('textbox', {
          name: 'Type Lab-Net-4 to confirm',
        }),
        'Lab-Net-4'
      )
      const dialog = (opened: boolean) => (
        <ConfirmDialog
          opened={opened}
          onClose={vi.fn()}
          onConfirm={vi.fn()}
          title="Switch the gateway to Lab-Net-4?"
          confirmLabel="Switch network"
          typedConfirmation="Lab-Net-4"
        >
          Every device logs in again.
        </ConfirmDialog>
      )
      rerender(dialog(false))
      rerender(dialog(true))

      expect(
        await screen.findByRole('textbox', { name: 'Type Lab-Net-4 to confirm' })
      ).toHaveValue('')
      expect(
        screen.getByRole('button', { name: 'Switch network' })
      ).toBeDisabled()
    })
  })
})
