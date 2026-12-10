// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The claim form: the setup code issued on the gateway, the first owner's
 * username and password, and what the person is told when the gateway refuses.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import {
  cleanup,
  renderWithProviders,
  screen,
} from '../../../shared/test-utils/render'
import { ClaimGatewayForm } from './claim-gateway-form'

afterEach(cleanup)

async function fill(
  user: ReturnType<typeof userEvent.setup>,
  password = 'a-long-password',
  confirm = password
): Promise<void> {
  await user.type(screen.getByLabelText(/setup code/i), 'abcd efgh-jkmn')
  await user.type(screen.getByLabelText(/owner username/i), 'site-owner')
  await user.type(screen.getByLabelText(/^password/i), password)
  await user.type(screen.getByLabelText(/confirm password/i), confirm)
}

describe('ClaimGatewayForm', () => {
  it('sends the code as the gateway stores it, with the owner', async () => {
    const user = userEvent.setup()
    const onClaim = vi.fn().mockResolvedValue(undefined)
    renderWithProviders(<ClaimGatewayForm onClaim={onClaim} />)

    expect(screen.getByText(/has no owner yet/i)).toBeInTheDocument()
    await fill(user)
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(onClaim).toHaveBeenCalledWith({
      code: 'ABCDEFGHJKMN',
      username: 'site-owner',
      password: 'a-long-password',
    })
  })

  it('does not send a short password or two that differ', async () => {
    const user = userEvent.setup()
    const onClaim = vi.fn().mockResolvedValue(undefined)
    renderWithProviders(<ClaimGatewayForm onClaim={onClaim} />)

    await fill(user, 'short')
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))
    expect(screen.getByText(/use at least 8 characters/i)).toBeInTheDocument()

    await user.clear(screen.getByLabelText(/^password/i))
    await user.type(screen.getByLabelText(/^password/i), 'a-long-password')
    expect(screen.getByText(/the passwords differ/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(onClaim).not.toHaveBeenCalled()
  })

  it.each([
    [401, /setup code is not right/i],
    [409, /already has an owner/i],
    [429, /too many wrong setup codes/i],
    [500, /did not answer/i],
  ])('tells the person why a %s claim was refused', async (status, message) => {
    const user = userEvent.setup()
    const onClaim = vi.fn().mockRejectedValue({ status, detail: '' })
    renderWithProviders(<ClaimGatewayForm onClaim={onClaim} />)

    await fill(user)
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(await screen.findByText(message)).toBeInTheDocument()
  })

  it('points a wrong setup code at the code field until it changes', async () => {
    const user = userEvent.setup()
    const onClaim = vi.fn().mockRejectedValue({ status: 401, detail: '' })
    renderWithProviders(<ClaimGatewayForm onClaim={onClaim} />)

    await fill(user)
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))

    const alert = await screen.findByRole('alert', {
      name: 'That setup code is not right',
    })
    expect(alert).toHaveTextContent('Check the code and try again.')
    const code = screen.getByLabelText(/^setup code/i)
    expect(code).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Wrong setup code')).toBeInTheDocument()

    await user.type(code, 'x')
    expect(code).toHaveAttribute('aria-invalid', 'false')
  })

  it('shows the gateway’s own reason for an unusable owner', async () => {
    const user = userEvent.setup()
    const onClaim = vi.fn().mockRejectedValue({
      status: 422,
      detail: 'A username is 1 to 64 letters.',
    })
    renderWithProviders(<ClaimGatewayForm onClaim={onClaim} />)

    await fill(user)
    await user.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(
      await screen.findByText('A username is 1 to 64 letters.')
    ).toBeInTheDocument()
  })

  it('asks for a recovery code, and offers the way back to sign-in', async () => {
    const user = userEvent.setup()
    const onCancel = vi.fn()
    renderWithProviders(
      <ClaimGatewayForm onClaim={vi.fn()} recovery onCancel={onCancel} />
    )

    expect(screen.getByLabelText(/recovery code/i)).toBeInTheDocument()
    expect(screen.getByText(/every other session ends/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /sign in instead/i }))
    expect(onCancel).toHaveBeenCalled()
  })

  // The command for a code differs from host to host, and `gw-setup-code`
  // runs only inside the gateway-server container: the form names neither.
  it.each([false, true])('names no command (recovery: %s)', recovery => {
    renderWithProviders(
      <ClaimGatewayForm onClaim={vi.fn()} recovery={recovery} />
    )

    expect(document.body.textContent).not.toMatch(
      /gw-setup-code|nodescale-gateway/
    )
  })
})
