// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A success toast can carry a second line saying what happens next, and
 * leaves it out when there is none.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { success } = vi.hoisted(() => ({ success: vi.fn() }))

vi.mock('sonner', () => ({ toast: { success, error: vi.fn() } }))

const { showSuccessToast } = await import('./toast')

describe('showSuccessToast', () => {
  beforeEach(() => success.mockClear())

  it('shows the message alone', () => {
    showSuccessToast('Saved')
    expect(success).toHaveBeenCalledWith('Saved')
  })

  it('adds the description as a second line', () => {
    showSuccessToast(
      'Network size changed to Large',
      'Update device firmware to match.'
    )
    expect(success).toHaveBeenCalledWith('Network size changed to Large', {
      description: 'Update device firmware to match.',
    })
  })
})

describe('getErrorMessage', () => {
  it("shows a role refusal's detail, not just Forbidden", async () => {
    const { getErrorMessage } = await import('./toast')
    const { ApiError } = await import('./api-errors')
    const detail =
      'This needs the operator role or higher. You are signed in as viewer.'
    const refusal = new ApiError({
      type: 'urn:problem-type:forbidden',
      title: 'Forbidden',
      status: 403,
      detail,
      requestId: 'req-1',
      extensions: { role: 'viewer', required_role: 'operator' },
    } as ConstructorParameters<typeof ApiError>[0])
    expect(getErrorMessage(refusal)).toBe(detail)
  })

  it('keeps the title for any other problem', async () => {
    const { getErrorMessage } = await import('./toast')
    const { ApiError } = await import('./api-errors')
    const other = new ApiError({
      type: 'about:blank',
      title: 'Not Found',
      status: 404,
      detail: 'No node N-1',
      requestId: 'req-2',
    } as ConstructorParameters<typeof ApiError>[0])
    expect(getErrorMessage(other)).toBe('Not Found')
  })
})
